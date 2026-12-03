"""WeMass local workbench. Launch with python app.py (one process, loopback only)."""
import os, json, secrets, time
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from core import Store, TOOLS, DEFAULTS, now, uid, j
from engine import Engine
from weflow import WeFlow, loopback
from worktools import scoped, digest, MAX_FILE
from pydantic import BaseModel, Field

BASE=Path(__file__).resolve().parent
PORT=int(os.getenv("WEMASS_PORT","8765"))
class Settings(BaseModel):
    watch: dict[str,list[str]]=Field(default_factory=dict)
    level: int=Field(1,ge=1,le=3)
    tools: list[str]=Field(default_factory=list)
    auto: bool=False
    model_url: str=DEFAULTS["model_url"]
    model: str=""
    weflow_url: str=DEFAULTS["weflow_url"]
    retention_days: int=Field(90,ge=1,le=3650)
    lookback_minutes: int=Field(0,ge=0,le=10080)
class TaskEdit(BaseModel):
    title: str=Field(min_length=1,max_length=180)
    requirements: str=Field(min_length=1,max_length=18000)
    due: str|None=None
    priority: int=Field(2,ge=1,le=3)
    tool: str="text"
    missing: list[str]=Field(default_factory=list)
    plan: list[str]=Field(default_factory=list)
    draft: str=Field("",max_length=40000)

def create_app(root=None,background=True):
    store=Store(root or os.getenv("WEMASS_DATA",str(Path.home()/".wemass")))
    engine=Engine(store)
    token=secrets.token_urlsafe(32)
    @asynccontextmanager
    async def life(app):
        if background: engine.start()
        yield
        engine.close()
    app=FastAPI(title="WeMass",docs_url=None,redoc_url=None,openapi_url=None,lifespan=life)
    app.state.store=store
    app.state.engine=engine
    @app.middleware("http")
    async def security(request,call_next):
        host=request.url.hostname
        origin=request.headers.get("origin")
        allowed_origins={f"http://127.0.0.1:{PORT}",f"http://localhost:{PORT}",f"http://[::1]:{PORT}"}
        if host not in ("127.0.0.1","localhost","::1"):
            return JSONResponse({"detail":"仅限本机访问"},403)
        if origin and origin not in allowed_origins:
            return JSONResponse({"detail":"拒绝跨站请求"},403)
        if request.headers.get("sec-fetch-site")=="cross-site":
            return JSONResponse({"detail":"拒绝跨站请求"},403)
        if request.method not in ("GET","HEAD") and not secrets.compare_digest(request.headers.get("x-wemass-token",""),token):
            return JSONResponse({"detail":"请求授权无效，请刷新页面"},403)
        response=await call_next(request)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response
    @app.exception_handler(ValueError)
    async def invalid(request,exc):
        return JSONResponse({"detail":str(exc)[:500]},400)
    @app.get("/")
    def index(): return FileResponse(BASE/"ui"/"index.html")
    @app.get("/ui/{name}")
    def asset(name:str):
        if name not in ("app.js","style.css"): raise HTTPException(404)
        return FileResponse(BASE/"ui"/name)
    @app.get("/api/session")
    def session(): return {"token":token}
    @app.get("/api/status")
    def status():
        return {"sync":engine.sync_status,"sse":engine.sse_status,"agent":engine.agent_status,
                "weflow_token_configured":bool(os.getenv("WEMASS_WEFLOW_TOKEN"))}
    @app.get("/api/settings")
    def settings(): return store.config()
    @app.put("/api/settings")
    def save_settings(data:Settings):
        cfg=data.model_dump()
        loopback(cfg["model_url"]);loopback(cfg["weflow_url"])
        if set(cfg["tools"])-TOOLS: raise ValueError("未知工具")
        if len(cfg["watch"])>100 or any(not s.strip() or len(s)>250 or len(v)>100 or any(not i.strip() or len(i)>250 for i in v) for s,v in cfg["watch"].items()):
            raise ValueError("监测范围无效")
        store.settings(cfg)
        engine.wake.set()
        return store.config()
    @app.get("/api/sessions")
    def sessions(q:str=""):
        cfg=store.config()
        if not os.getenv("WEMASS_WEFLOW_TOKEN"): raise ValueError("请先设置 WEMASS_WEFLOW_TOKEN 并重启")
        a=WeFlow(cfg["weflow_url"],os.environ["WEMASS_WEFLOW_TOKEN"])
        try:
            a.probe()
            return [{"id":x.get("username"),"name":x.get("displayName"),"type":x.get("type")} for x in a.sessions(q) if x.get("username")]
        except Exception as e:
            raise HTTPException(503,"WeFlow 连接或接口验证失败："+type(e).__name__)
        finally: a.close()
    @app.get("/api/group-members")
    def group_members(session:str):
        if not session.endswith("@chatroom") or len(session)>250: raise ValueError("群聊 ID 无效")
        cfg=store.config()
        if not os.getenv("WEMASS_WEFLOW_TOKEN"): raise ValueError("请先配置 WeFlow Token")
        a=WeFlow(cfg["weflow_url"],os.environ["WEMASS_WEFLOW_TOKEN"])
        try:
            a.probe()
            rows=a.get("/api/v1/group-members",chatroomId=session,includeMessageCounts="0").get("members")
            if not isinstance(rows,list): raise ValueError("群成员接口结构不兼容")
            return [{"id":x["wxid"],"name":x.get("groupNickname") or x.get("displayName") or x["wxid"]} for x in rows if isinstance(x,dict) and x.get("wxid")]
        except Exception as e:
            raise HTTPException(503,"无法读取群成员："+type(e).__name__)
        finally: a.close()
    @app.get("/api/messages")
    def messages(q:str=""):
        return store.rows("SELECT * FROM messages WHERE content LIKE ? ORDER BY stamp DESC,id DESC LIMIT 300","%"+q+"%")
    @app.post("/api/messages/{id}/retry")
    def retry(id:str):
        with store.db() as c:
            r=c.execute("UPDATE messages SET category='pending',error='' WHERE id=? AND category='error'",(id,))
            if not r.rowcount: raise ValueError("仅失败消息可重试")
        return {"ok":True}
    @app.get("/api/tasks")
    def tasks():
        return store.rows("SELECT * FROM tasks ORDER BY updated DESC")
    @app.get("/api/tasks/{id}")
    def detail(id:str):
        return {"task":store.task(id),"messages":store.rows("SELECT * FROM messages WHERE task_id=? ORDER BY stamp",id),
                "files":store.rows("SELECT id,task_id,revision,kind,name,sha256,created FROM files WHERE task_id=? ORDER BY created DESC",id),
                "audit":store.rows("SELECT * FROM audit WHERE task_id=? ORDER BY id DESC",id)}
    def values(data):
        if data.tool not in TOOLS: raise ValueError("未注册工具")
        if data.due:
            dt=datetime.fromisoformat(data.due)
            if dt.tzinfo is None: raise ValueError("截止日期必须带时区，例如 2026-12-03T18:00:00+08:00")
        return (data.title.strip(),data.requirements.strip(),data.due,data.priority,data.tool,j(data.missing),j(data.plan),data.draft)
    @app.post("/api/tasks")
    def create(data:TaskEdit):
        id=uid()
        with store.db() as c:
            c.execute("INSERT INTO tasks(title,requirements,due,priority,tool,missing,plan,draft,id,session,sender,status,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      values(data)+(id,"manual","user","waiting" if data.missing else "prepare",now(),now()))
            store.log(c,id,"manual","用户创建")
        return store.task(id)
    @app.put("/api/tasks/{id}")
    def edit(id:str,data:TaskEdit):
        with store.db() as c:
            t=store.task(id)
            if t["status"] in ("done","cancelled"): raise ValueError("已归档任务不可修改")
            c.execute("UPDATE tasks SET title=?,requirements=?,due=?,priority=?,tool=?,missing=?,plan=?,draft=?,status=?,revision=revision+1,updated=?,error='' WHERE id=?",
                      values(data)+("waiting" if data.missing else "prepare",now(),id))
            store.log(c,id,"edit","用户修订要求，旧成果失效")
        return store.task(id)
    @app.post("/api/tasks/{id}/action/{action}")
    def action(id:str,action:str):
        store.transition(id,action)
        return store.task(id)
    @app.post("/api/tasks/{id}/upload")
    async def upload(id:str,request:Request,name:str):
        t=store.task(id)
        if t["status"] in ("done","cancelled"): raise ValueError("已归档任务不可添加文件")
        safe=Path(name.replace("\\","/")).name
        suffix=Path(safe).suffix.lower()
        if suffix not in (".xlsx",".csv",".txt",".docx",".pdf",".pptx",".png",".jpg",".jpeg"): raise ValueError("不支持此文件格式")
        file_id=uid()
        p=store.root/"inbox"/(file_id+suffix)
        size=0
        try:
            with p.open("xb") as f:
                async for chunk in request.stream():
                    size+=len(chunk)
                    if size>MAX_FILE: raise ValueError("附件超过 25MB")
                    f.write(chunk)
            if not size: raise ValueError("附件为空")
            sha=digest(p)
            with store.db() as c:
                t=store.task(id)
                if t["status"] in ("done","cancelled"): raise ValueError("任务已关闭")
                c.execute("INSERT INTO files VALUES(?,?,?,?,?,?,?,?)",(file_id,id,t["revision"],"input",safe[:250],str(p.relative_to(store.root)),sha,now()))
                c.execute("UPDATE tasks SET status='waiting',revision=revision+1,updated=? WHERE id=?",(now(),id))
                store.log(c,id,"upload","用户授权附件 "+safe[:250]+"；请核对缺失信息后保存")
            return {"id":file_id,"name":safe}
        except Exception:
            p.unlink(missing_ok=True)
            raise
    @app.get("/api/files")
    def files():
        return store.rows("SELECT f.id,f.task_id,f.revision,f.kind,f.name,f.sha256,f.created,t.title,t.revision AS current_revision,t.status FROM files f JOIN tasks t ON t.id=f.task_id ORDER BY f.created DESC")
    @app.get("/api/files/{id}/download")
    def download(id:str):
        rows=store.rows("SELECT * FROM files WHERE id=?",id)
        if not rows: raise HTTPException(404)
        f=rows[0]
        p=scoped(store.root,f["path"],"inbox" if f["kind"]=="input" else "outbox")
        if not p.is_file() or digest(p)!=f["sha256"]: raise HTTPException(409,"文件缺失或校验失败")
        return FileResponse(p,filename=f["name"],media_type="application/octet-stream")
    @app.get("/api/audit")
    def audit(): return store.rows("SELECT * FROM audit ORDER BY id DESC LIMIT 500")
    @app.get("/api/export")
    def export():
        return JSONResponse({k:store.rows("SELECT * FROM "+k) for k in ("tasks","messages","audit")},headers={"Content-Disposition":"attachment; filename=wemass-export.json"})
    @app.delete("/api/tasks/{id}")
    def remove(id:str):
        with store.db() as c:
            t=store.task(id)
            if t["status"] not in ("done","cancelled"): raise ValueError("请先取消或归档任务")
            records=store.rows("SELECT * FROM files WHERE task_id=?",id)
            for f in records:
                scoped(store.root,f["path"],"inbox" if f["kind"]=="input" else "outbox").unlink(missing_ok=True)
            c.execute("DELETE FROM files WHERE task_id=?",(id,))
            c.execute("DELETE FROM messages WHERE task_id=?",(id,))
            c.execute("DELETE FROM audit WHERE task_id=?",(id,))
            c.execute("DELETE FROM tasks WHERE id=?",(id,))
            store.log(c,None,"delete","已删除归档任务 "+id)
        return {"ok":True}
    return app

if __name__=="__main__":
    import uvicorn
    uvicorn.run(create_app(),host="127.0.0.1",port=PORT,access_log=False)
