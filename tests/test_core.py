import json, time, os
from pathlib import Path
import pytest
import httpx
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from docx import Document
from app import create_app
from core import Store, now, j
from engine import Engine
from weflow import WeFlow, loopback
from worktools import digest, scoped

def setup(tmp_path):
    s=Store(tmp_path)
    s.settings({"watch":{"group@chatroom":["teacher"]}})
    return s
def msg(i,text="请写通知",sender="teacher"):
    return {"serverId":str(i),"localId":i,"senderUsername":sender,"createTime":now(),"isSend":0,"parsedContent":text,"localType":1}
def decision(**kwargs):
    return {"category":"new","assigned":True,"title":"活动通知","requirements":"通知已确认的事项","due":"2026-12-04T15:00:00+08:00","priority":1,"tool":"docx","missing":[],"plan":["编写","检查"],"draft":"周五下午三点开会。",**kwargs}
class ScriptedModel:
    """Synthetic model decisions for testing state machinery, not an actual LLM."""
    def __init__(self,*responses): self.responses=iter(responses)
    def classify(self,*args): return next(self.responses)
def analyze(s,*decisions):
    e=Engine(s)
    for d in decisions: assert e.analyze_one(ScriptedModel(d))
    return e
def run(s,id):
    with s.db() as c: c.execute("UPDATE tasks SET updated=? WHERE id=?",(now()-10,id))
    assert Engine(s).run_one()
def test_allowlist_and_dedup(tmp_path):
    s=setup(tmp_path)
    assert s.ingest("private",[msg(1)],now())==0
    assert s.ingest("group@chatroom",[msg(1)],now())==1
    assert s.ingest("group@chatroom",[msg(1)],now())==0
    assert len(s.rows("SELECT * FROM messages"))==1
def test_context_updates_and_deadline(tmp_path):
    s=setup(tmp_path)
    s.ingest("group@chatroom",[msg(1)],now())
    analyze(s,decision())
    t=s.rows("SELECT * FROM tasks")[0]
    assert t["priority"]==1 and t["due"].endswith("+08:00")
    s.ingest("group@chatroom",[msg(2,"补充会议地点")],now())
    analyze(s,decision(category="update",task_id=t["id"],requirements="通知时间和地点",draft="周五三点，在会议室"))
    t=s.task(t["id"])
    assert t["revision"]==2 and t["requirements"]=="通知时间和地点"
    assert len(s.rows("SELECT * FROM tasks"))==1
    assert len(s.rows("SELECT * FROM messages WHERE task_id=?",t["id"]))==2
def test_unapproved_sender_cannot_assign(tmp_path):
    s=setup(tmp_path)
    s.ingest("group@chatroom",[msg(1,sender="student")],now())
    analyze(s,decision())
    assert not s.rows("SELECT * FROM tasks")
    assert s.rows("SELECT category FROM messages")[0]["category"]=="notice"
def test_docx_and_review(tmp_path):
    s=setup(tmp_path)
    s.ingest("group@chatroom",[msg(1)],now())
    analyze(s,decision())
    t=s.rows("SELECT * FROM tasks")[0]
    assert t["status"]=="prepare"
    assert not Engine(s).run_one()
    s.transition(t["id"],"run");run(s,t["id"])
    assert s.task(t["id"])["status"]=="review"
    f=s.rows("SELECT * FROM files")[0]
    assert "周五下午三点开会。" in [p.text for p in Document(s.root/f["path"]).paragraphs]
    with pytest.raises(ValueError): s.transition(t["id"],"deliver")
    s.transition(t["id"],"approve");s.transition(t["id"],"deliver")
    assert s.task(t["id"])["status"]=="done"
def test_xlsx_actual_counts(tmp_path):
    s=setup(tmp_path)
    s.ingest("group@chatroom",[msg(1,"统计名单")],now())
    analyze(s,decision(title="名单",tool="xlsx"))
    t=s.rows("SELECT * FROM tasks")[0]
    assert t["status"]=="waiting"
    with pytest.raises(ValueError):s.transition(t["id"],"run")
    p=s.root/"inbox"/"source.csv"
    p.write_text("姓名,班级\n甲,一班\n甲,一班\n乙,\n",encoding="utf-8")
    with s.db() as c:
        c.execute("INSERT INTO files VALUES(?,?,?,?,?,?,?,?)",("f",t["id"],1,"input","source.csv","inbox/source.csv",digest(p),now()))
        c.execute("UPDATE tasks SET missing='[]',status='prepare' WHERE id=?",(t["id"],))
    s.transition(t["id"],"run");run(s,t["id"])
    assert s.task(t["id"])["status"]=="review"
    f=s.rows("SELECT * FROM files WHERE kind='output'")[0]
    w=load_workbook(s.root/f["path"])
    assert w["汇总"].max_row==3
    assert w["校验"]["B2"].value==2
    assert w["校验"]["B3"].value==1
    assert w["校验"]["B4"].value==1
def test_restart_recovery_and_revocation(tmp_path):
    s=setup(tmp_path)
    s.ingest("group@chatroom",[msg(1)],now())
    analyze(s,decision())
    id=s.rows("SELECT id FROM tasks")[0]["id"]
    with s.db() as c:c.execute("UPDATE tasks SET status='running',authorization='manual' WHERE id=?",(id,))
    s2=Store(tmp_path)
    assert s2.task(id)["status"]=="queued"
    s2.settings({"watch":{}})
    assert s2.task(id)["status"]=="paused"
def test_http_history_pagination_and_compensation(tmp_path):
    requests=[]
    def handler(req):
        requests.append(req)
        if req.url.path=="/health":return httpx.Response(200,json={"status":"ok"})
        if req.url.path=="/api/v1/sessions":return httpx.Response(200,json={"success":True,"sessions":[]})
        if req.url.path=="/api/v1/messages":
            offset=int(req.url.params["offset"])
            return httpx.Response(200,json={"success":True,"messages":[msg(offset+1)],"hasMore":offset==0})
        return httpx.Response(404)
    a=WeFlow("http://127.0.0.1:5031","fake-test-token",httpx.MockTransport(handler))
    a.probe()
    rows=a.history("group@chatroom",now()-60,now())
    s=setup(tmp_path)
    assert s.ingest("group@chatroom",rows,now())==2
    assert s.ingest("group@chatroom",a.history("group@chatroom",now()-60,now()),now())==0
    assert len(rows)==2
    assert all(r.headers["authorization"]=="Bearer fake-test-token" for r in requests)
    a.close()
def test_http_and_file_permissions(tmp_path):
    app=create_app(tmp_path,background=False)
    with TestClient(app,base_url="http://127.0.0.1:8765") as client:
        assert client.get("/").status_code==200
        assert client.post("/api/tasks",json={}).status_code==403
        assert client.get("/api/tasks",headers={"Origin":"https://unrelated.example"}).status_code==403
        assert client.get("/api/tasks",headers={"Host":"attacker.example"}).status_code==403
        token=client.get("/api/session").json()["token"]
        h={"X-Wemass-Token":token}
        d={"title":"通知","requirements":"测试","tool":"text","draft":"测试正文"}
        r=client.post("/api/tasks",headers=h,json=d)
        assert r.status_code==200,r.text
        id=r.json()["id"]
        assert client.post("/api/tasks/"+id+"/upload?name=../test.csv",headers=h,content=b"a,b\n1,2").status_code==200
        files=client.get("/api/files").json()
        assert files[0]["name"]=="test.csv"
        assert client.get("/api/files/"+files[0]["id"]+"/download").content==b"a,b\n1,2"
        assert client.post("/api/tasks/"+id+"/action/deliver",headers=h).status_code==400
        assert client.get("/api/send").status_code==404
    with pytest.raises(ValueError):scoped(tmp_path,"../private","inbox")
    with pytest.raises(ValueError):loopback("https://external.example")
def test_new_revision_invalidates_review(tmp_path):
    s=setup(tmp_path)
    s.ingest("group@chatroom",[msg(1)],now());analyze(s,decision())
    id=s.rows("SELECT id FROM tasks")[0]["id"]
    s.transition(id,"run");run(s,id)
    old=s.task(id)["revision"]
    s.ingest("group@chatroom",[msg(2,"取消旧时间")],now())
    analyze(s,decision(category="update",task_id=id,requirements="更新通知时间",draft="周六三点"))
    assert s.task(id)["revision"]>old
    assert s.task(id)["status"]=="prepare"
    with pytest.raises(ValueError):s.transition(id,"approve")
def test_auto_permission_revoked(tmp_path):
    s=setup(tmp_path)
    s.settings({"level":3,"auto":True,"tools":["docx"]})
    s.ingest("group@chatroom",[msg(1)],now());analyze(s,decision())
    t=s.rows("SELECT * FROM tasks")[0]
    assert t["status"]=="queued" and t["authorization"]=="auto"
    s.settings({"auto":False})
    assert s.task(t["id"])["status"]=="paused"
    assert not Engine(s).run_one()
    s.transition(t["id"],"run")
    run(s,t["id"])
    assert s.task(t["id"])["status"]=="review"

@pytest.mark.parametrize("tool",["pptx","pdf","text"])
def test_other_real_artifacts(tmp_path,tool):
    s=setup(tmp_path)
    s.ingest("group@chatroom",[msg(1)],now());analyze(s,decision(tool=tool,draft="已确认会议安排。\n请按时参加。"))
    t=s.rows("SELECT * FROM tasks")[0]
    s.transition(t["id"],"run");run(s,t["id"])
    assert s.task(t["id"])["status"]=="review"
    f=s.rows("SELECT * FROM files")[0]
    assert digest(s.root/f["path"])==f["sha256"]
    assert (s.root/f["path"]).stat().st_size>0

def test_model_failure_stops_and_persists(tmp_path):
    s=setup(tmp_path)
    s.ingest("group@chatroom",[msg(1)],now())
    analyze(s,{"category":"invalid"})
    assert s.rows("SELECT category FROM messages")[0]["category"]=="error"
    assert not s.rows("SELECT * FROM tasks")
