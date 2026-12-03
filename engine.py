"""Background loops: durable ingestion, semantic analysis, execution."""
import os, threading, time, json
from core import Model, now, j
from weflow import WeFlow
from worktools import execute

class Engine:
    def __init__(self,store):
        self.store=store
        self.stop=threading.Event()
        self.wake=threading.Event()
        self.sync_status="尚未配置"
        self.sse_status="未启动"
        self.agent_status="未启动"
        self.threads=[]
    def start(self):
        for fn in (self.sync_loop,self.analysis_loop,self.execution_loop,self.retention_loop):
            t=threading.Thread(target=fn,daemon=True)
            t.start()
            self.threads.append(t)
    def close(self):
        self.stop.set()
        self.wake.set()
        for t in self.threads: t.join(timeout=1)
    def sync_loop(self):
        adapter=None
        sse_stop=None
        signature=None
        while not self.stop.is_set():
            cfg=self.store.config()
            token=os.getenv("WEMASS_WEFLOW_TOKEN","")
            sig=(cfg["weflow_url"],token)
            try:
                if not cfg["watch"] or not token:
                    self.sync_status="需要授权会话及 WeFlow Token"
                    if sse_stop: sse_stop.set()
                    signature=None
                else:
                    if signature!=sig:
                        if sse_stop: sse_stop.set()
                        adapter=WeFlow(*sig)
                        adapter.probe()
                        sse_stop=threading.Event()
                        threading.Thread(target=adapter.listen,args=(sse_stop,self.wake,
                            lambda:self.store.config()["watch"],lambda s:setattr(self,"sse_status",s)),daemon=True).start()
                        signature=sig
                    for session in cfg["watch"]:
                        if self.stop.is_set(): return
                        cursor=self.store.cursor(session)
                        if cursor is None: continue
                        end=now()
                        rows=adapter.history(session,max(0,cursor-60),end)
                        self.store.ingest(session,rows,end)
                    self.sync_status="历史接口同步成功 "+time.strftime("%H:%M:%S")
            except Exception as e:
                self.sync_status="同步失败："+type(e).__name__+"；请核实 WeFlow 版本、接口及令牌"
                if sse_stop: sse_stop.set()
                signature=None
            self.wake.wait(15)
            self.wake.clear()
        if sse_stop: sse_stop.set()
    def analyze_one(self,model=None):
        cfg=self.store.config()
        if model is None and not cfg["model"]: 
            self.agent_status="等待配置本地模型"
            return False
        with self.store.db() as c:
            r=c.execute("SELECT * FROM messages WHERE category='pending' ORDER BY stamp,id LIMIT 1").fetchone()
            if not r: return False
            m=dict(r)
            if m["session"] not in cfg["watch"]:
                c.execute("UPDATE messages SET category='ignored' WHERE id=?",(m["id"],))
                return True
            c.execute("UPDATE messages SET category='analyzing' WHERE id=?",(m["id"],))
        try:
            context=self.store.rows("SELECT id,sender,stamp,content,raw,category,task_id FROM messages WHERE session=? AND stamp<=? ORDER BY stamp DESC LIMIT 20",m["session"],m["stamp"])
            tasks=self.store.rows("SELECT id,title,requirements,due,tool,missing,status,plan,draft FROM tasks WHERE session=? AND sender=? AND status NOT IN ('done','cancelled') ORDER BY updated DESC LIMIT 20",m["session"],m["sender"])
            self.agent_status="分析工作消息"
            result=(model or Model(cfg)).classify(m,context,tasks,os.getenv("WEMASS_IDENTITY",""))
            self.store.decide(m,result)
        except Exception as e:
            with self.store.db() as c:
                c.execute("UPDATE messages SET category='error',error=? WHERE id=? AND category='analyzing'",(type(e).__name__+"：语义分析未完成，需检查配置或人工关联",m["id"]))
                self.store.log(c,None,"analysis_error",type(e).__name__)
        return True
    def analysis_loop(self):
        while not self.stop.is_set():
            try:
                if not self.analyze_one():
                    if self.store.config()["model"]: self.agent_status="等待消息"
                    self.stop.wait(2)
            except Exception:
                self.agent_status="分析服务异常"
                self.stop.wait(5)
    def run_one(self):
        cfg=self.store.config()
        with self.store.db() as c:
            # Wait for the message stream to settle, and do not execute while newer messages need analysis.
            row=c.execute("""SELECT * FROM tasks t WHERE status='queued' AND updated<=?
                AND NOT EXISTS(SELECT 1 FROM messages m WHERE m.session=t.session AND m.category IN ('pending','analyzing','error'))
                ORDER BY CASE WHEN due IS NULL THEN 1 ELSE 0 END,due,priority,created LIMIT 1""",(now()-5,)).fetchone()
            if not row: return False
            t=dict(row)
            if (t["session"]!="manual" and t["sender"] not in cfg["watch"].get(t["session"],[])) or t["authorization"] not in ("manual","auto") or (t["authorization"]=="auto" and (not cfg["auto"] or cfg["level"]<3 or t["tool"] not in cfg["tools"])):
                c.execute("UPDATE tasks SET status='paused',authorization='none',revision=revision+1 WHERE id=?",(t["id"],))
                self.store.log(c,t["id"],"permission","当前权限不允许执行")
                return True
            if json.loads(t["missing"]):
                c.execute("UPDATE tasks SET status='waiting' WHERE id=?",(t["id"],))
                return True
            c.execute("UPDATE tasks SET status='running',updated=? WHERE id=?",(now(),t["id"]))
            self.store.log(c,t["id"],"execute",t["tool"]+" 已开始")
        try:
            execute(self.store,t)
        except Exception as e:
            with self.store.db() as c:
                c.execute("UPDATE tasks SET status='failed',error=?,updated=? WHERE id=? AND revision=? AND status='running'",
                          (str(e)[:500],now(),t["id"],t["revision"]))
                self.store.log(c,t["id"],"error",type(e).__name__)
        return True
    def execution_loop(self):
        while not self.stop.is_set():
            try:
                if not self.run_one(): self.stop.wait(2)
            except Exception: self.stop.wait(5)
    def retention_loop(self):
        while not self.stop.is_set():
            try:
                cutoff=now()-self.store.config()["retention_days"]*86400
                with self.store.db() as c:
                    # Preserve task-linked evidence; user can delete completed tasks separately.
                    c.execute("DELETE FROM messages WHERE task_id IS NULL AND stamp<? AND category NOT IN ('pending','analyzing','error')",(cutoff,))
            except Exception: pass
            self.stop.wait(3600)
