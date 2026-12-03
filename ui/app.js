"use strict";
const $=s=>document.querySelector(s);
const el=(tag,cls,value)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(value!==undefined)n.textContent=String(value);return n};
const add=(parent,...nodes)=>{nodes.flat().filter(Boolean).forEach(n=>parent.append(n));return parent};
const state={page:"工作台",token:"",tasks:[],messages:[],files:[],audit:[],mode:"列表",query:""};
const statusNames={prepare:"待执行",waiting:"待补充",queued:"已排队",running:"执行中",review:"待审核",delivery:"待交付",done:"已完成",failed:"执行失败",cancelled:"已取消",paused:"已暂停"};
const categoryNames={pending:"待分析",analyzing:"分析中",error:"分析失败",ignored:"已忽略",chat:"普通聊天",notice:"工作通知",new:"任务指派",update:"补充要求",cancel:"取消",deadline:"期限变化",reminder:"催办",meeting:"会议",event:"活动",attachment:"附件",reply:"待回复"};
const tools={docx:"Word 文档",xlsx:"Excel 统计",pptx:"PPT 演示",pdf:"PDF 文档",text:"文本草稿"};
const navs=[["工作台","◫"],["消息中心","▤"],["任务中心","▦"],["Agent 工作空间","◷"],["成果中心","▱"],["设置","⚙"]];
const formatTime=t=>t?new Date(typeof t==="number"?t*1000:t).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false}):"未设置";
const arr=x=>{try{return JSON.parse(x||"[]")}catch{return []}};
const isOpen=t=>!["done","cancelled"].includes(t.status);
async function api(url,method="GET",data){
  const headers={"X-Wemass-Token":state.token};let body;
  if(data instanceof File){body=data;headers["Content-Type"]="application/octet-stream"}
  else if(data!==undefined){body=JSON.stringify(data);headers["Content-Type"]="application/json"}
  const r=await fetch(url,{method,headers,body,cache:"no-store"});
  if(!r.ok){let detail;try{detail=(await r.json()).detail}catch{detail=r.statusText}throw Error(typeof detail==="string"?detail:JSON.stringify(detail))}
  return r.json();
}
function notice(msg,ok=false){$("#notice").replaceChildren(msg?el("div","alert"+(ok?" success":""),msg):document.createTextNode(""))}
function button(label,fn,cls=""){const b=el("button",cls,label);b.type="button";b.onclick=async()=>{b.disabled=true;notice("");try{await fn()}catch(e){notice(e.message);if($("#dialog").open){const old=$("#dialog-content").querySelector(".dialog-error");if(old)old.remove();$("#dialog-content").prepend(el("div","alert dialog-error",e.message))}}finally{b.disabled=false}};return b}
function pill(t){return el("span","pill "+(t.status==="review"?"review":t.priority===1&&isOpen(t)?"urgent":""),statusNames[t.status]||t.status)}
function card(title,...children){return add(el("div","card"),title?el("h2","",title):null,...children)}
function empty(text){return el("p","empty",text)}
function taskLink(t){return button(t.title,()=>showTask(t.id),"task-link")}
function entry(t){return add(el("div","entry"),add(el("div","row"),taskLink(t),pill(t)),el("p","muted","截止："+formatTime(t.due)+" · "+(tools[t.tool]||t.tool)+" · 修订 "+t.revision),t.error?el("p","alert",t.error):null)}
function entries(items,render,text){return items.length?items.map(render):[empty(text)]}
function metric(label,count){return card("",el("div","muted",label),el("div","metric",count))}
function messageEntry(m){return add(el("div","entry"),add(el("div","row"),el("strong","",m.sender),el("span","pill",categoryNames[m.category]||m.category)),el("div","muted",m.session+" · "+formatTime(m.stamp)),el("p","",m.content),m.task_id?button("查看关联任务",()=>showTask(m.task_id),"secondary"):null,m.category==="error"?add(el("div"),el("p","alert",m.error),button("重试分析",async()=>{await api("/api/messages/"+encodeURIComponent(m.id)+"/retry","POST");await refresh()},"secondary")):null)}
function auditEntry(a){return add(el("div","entry"),add(el("div","row"),el("strong","",a.event),el("span","muted",formatTime(a.stamp))),el("p","",a.detail),a.task_id?button("查看任务",()=>showTask(a.task_id),"secondary"):null)}
function download(f){const a=el("a","","下载");a.href="/api/files/"+encodeURIComponent(f.id)+"/download";return a}
function fileEntry(f){return add(el("div","entry"),add(el("div","row"),el("strong","",f.name),download(f)),el("p","muted",(f.kind==="input"?"授权附件":"生成成果")+" · 修订 "+f.revision+(f.kind==="output"&&f.current_revision&&f.current_revision!==f.revision?" · 历史版本":"")),el("p","muted","SHA256 "+f.sha256))}
async function updateStatus(){try{const s=await api("/api/status");$("#status").replaceChildren(...["微信同步："+s.sync,"实时推送："+s.sse,"Agent："+s.agent].map(x=>el("span","",x)))}catch(e){$("#status").replaceChildren(el("span","","工作台连接异常："+e.message))}}
async function refresh(){
  await updateStatus();
  const [tasks,messages,files,audit]=await Promise.all(["/api/tasks","/api/messages","/api/files","/api/audit"].map(u=>api(u)));
  Object.assign(state,{tasks,messages,files,audit});
  if(state.page==="设置")await renderSettings();else render();
}
function navigate(page){state.page=page;state.query="";$("#page-title").textContent=page;$("#nav").replaceChildren(...navs.map(([n,icon])=>button(icon+"  "+n,async()=>navigate(n),n===page?"active":"")));refresh().catch(e=>notice(e.message))}
function render(){
  const root=$("#content");root.replaceChildren();
  if(state.page==="工作台"){
    const open=state.tasks.filter(isOpen),urgent=open.filter(t=>t.priority===1||t.due&&Date.parse(t.due)<Date.now()+86400000);
    add(root,add(el("div","grid"),metric("待处理任务",open.length),metric("紧急 / 24小时内",urgent.length),metric("Agent 执行中",open.filter(t=>t.status==="running").length),metric("待审核成果",open.filter(t=>t.status==="review").length)),
      add(el("div","split"),card("优先处理",...entries(urgent.sort((a,b)=>(a.due||"9999").localeCompare(b.due||"9999")).slice(0,8),entry,"当前没有紧急任务")),card("等待审核与交付",...entries(open.filter(t=>["review","delivery"].includes(t.status)),entry,"尚无待审核成果"))),
      add(el("div","split"),card("正在执行与排队",...entries(open.filter(t=>["queued","running"].includes(t.status)),entry,"暂无执行任务")),card("最近工作消息",...entries(state.messages.slice(0,5),messageEntry,"请在设置中授权工作会话"))));
  }else if(state.page==="消息中心"){
    const search=el("input");search.placeholder="搜索消息内容、发送者、会话";search.value=state.query;
    const list=el("div","card");
    const draw=()=>{state.query=search.value;const q=search.value.toLowerCase();list.replaceChildren(...entries(state.messages.filter(m=>(m.content+" "+m.sender+" "+m.session).toLowerCase().includes(q)),messageEntry,"暂无符合条件的消息"))};
    search.oninput=draw;add(root,add(el("div","toolbar"),search),list);draw();
  }else if(state.page==="任务中心"){
    const search=el("input");search.placeholder="搜索任务或要求";search.value=state.query;
    const mode=el("select");for(const v of ["列表","看板","截止日期","时间线"]){const o=el("option","",v);o.value=v;mode.append(o)}mode.value=state.mode;
    const body=el("div");
    const draw=()=>{state.query=search.value;state.mode=mode.value;const q=state.query.toLowerCase();const ts=state.tasks.filter(t=>(t.title+" "+t.requirements).toLowerCase().includes(q));body.replaceChildren();
      if(state.mode==="看板"){
        const groups=[["准备",["prepare","waiting","paused"]],["执行",["queued","running","failed"]],["审核",["review","delivery"]],["归档",["done","cancelled"]]];
        add(body,add(el("div","board"),...groups.map(([name,ss])=>add(el("div","column"),el("h3","",name),...ts.filter(t=>ss.includes(t.status)).map(t=>card("",entry(t)))))));
      }else if(state.mode==="截止日期"){
        const groups=new Map();for(const t of ts.sort((a,b)=>(a.due||"9999").localeCompare(b.due||"9999"))){const date=t.due?t.due.slice(0,10):"未设置日期";if(!groups.has(date))groups.set(date,[]);groups.get(date).push(t)}
        for(const [date,items] of groups)add(body,add(el("div","section"),card(date,...items.map(entry))));
        if(!groups.size)add(body,empty("暂无任务"));
      }else if(state.mode==="时间线"){
        add(body,card("最近修订",add(el("div","timeline"),...entries(ts,entry,"暂无任务"))));
      }else{
        const table=el("table"),tr=el("tr");add(tr,...["任务","状态","优先级","截止时间","工具"].map(x=>el("th","",x)));add(table,add(el("thead"),tr));
        const tbody=el("tbody");for(const t of ts)add(tbody,add(el("tr"),add(el("td"),taskLink(t)),add(el("td"),pill(t)),el("td","",["","紧急","普通","低"][t.priority]),el("td","",formatTime(t.due)),el("td","",tools[t.tool])));add(table,tbody);
        add(body,card("",ts.length?add(el("div","table-scroll"),table):empty("尚无任务；可等待工作消息或手工新建")));
      }};
    search.oninput=draw;mode.onchange=draw;add(root,add(el("div","toolbar"),search,mode),body);draw();
  }else if(state.page==="Agent 工作空间"){
    add(root,add(el("div","split"),card("实际执行任务",...entries(state.tasks.filter(t=>["queued","running","failed","waiting","paused"].includes(t.status)),entry,"没有正在执行的任务")),card("执行与审计时间线",add(el("div","timeline"),...entries(state.audit,auditEntry,"没有执行记录")))));
  }else if(state.page==="成果中心"){
    add(root,card("成果与历史版本",...entries(state.files.filter(f=>f.kind==="output"),fileEntry,"Agent 尚未生成文件")),add(el("div","section"),card("授权输入附件",...entries(state.files.filter(f=>f.kind==="input"),fileEntry,"尚未上传附件"))));
  }
}
function field(name,type,value,opts){
  const wrap=el("div","field"),label=el("label","",name);let inp;
  if(type==="textarea")inp=el("textarea");else if(type==="select"){inp=el("select");for(const [v,text] of opts){const o=el("option","",text);o.value=v;inp.append(o)}}else{inp=el("input");inp.type=type}
  inp.value=value??"";label.append(inp);add(wrap,label);return {wrap,inp};
}
function dialog(title,...nodes){
  const d=$("#dialog"),c=$("#dialog-content");c.replaceChildren(add(el("div","dialog-header"),el("h2","",title),button("关闭",()=>d.close(),"secondary")),...nodes);
  if(!d.open)d.showModal();
}
function taskForm(t){
  const f={title:field("任务名称","text",t.title),requirements:field("工作要求","textarea",t.requirements),due:field("截止时间（带时区 ISO 8601）","text",t.due),priority:field("优先级","select",t.priority||2,[["1","紧急"],["2","普通"],["3","低"]]),tool:field("交付格式","select",t.tool||"text",Object.entries(tools)),missing:field("缺失信息（每行一项；仅确认已解决后清除）","textarea",arr(t.missing).join("\n")),plan:field("执行计划（每行一步）","textarea",arr(t.plan).join("\n")),draft:field("草稿 / 经确认的输入正文","textarea",t.draft)};
  f.due.inp.placeholder="2026-12-03T18:00:00+08:00";
  const values=()=>({title:f.title.inp.value,requirements:f.requirements.inp.value,due:f.due.inp.value||null,priority:Number(f.priority.inp.value),tool:f.tool.inp.value,missing:f.missing.inp.value.split("\n").filter(x=>x.trim()),plan:f.plan.inp.value.split("\n").filter(x=>x.trim()),draft:f.draft.inp.value});
  return {node:add(el("div"),f.title.wrap,f.requirements.wrap,add(el("div","form-grid"),f.due.wrap,f.priority.wrap),f.tool.wrap,f.missing.wrap,f.plan.wrap,f.draft.wrap),values};
}
function newTask(){
  const form=taskForm({});dialog("创建任务",form.node,button("保存任务",async()=>{const t=await api("/api/tasks","POST",form.values());await refresh();await showTask(t.id)}));
}
async function showTask(id){
  const d=await api("/api/tasks/"+id),t=d.task,form=taskForm(t);
  const closed=["done","cancelled"].includes(t.status);
  const actions=el("div","form-actions");
  const act=(label,action,cls)=>button(label,async()=>{await api("/api/tasks/"+id+"/action/"+action,"POST");await refresh();await showTask(id)},cls);
  if(!closed){
    add(actions,button("保存修订",async()=>{await api("/api/tasks/"+id,"PUT",form.values());await refresh();await showTask(id)},"secondary"));
    if(["prepare","paused","failed"].includes(t.status))add(actions,act("授权本次执行","run"));
    if(["queued","running","prepare"].includes(t.status))add(actions,act("暂停 / 接管","pause","secondary"));
    if(t.status==="review")add(actions,act("审核通过","approve"));
    if(t.status==="delivery")add(actions,button("确认已手工交付",async()=>{if(confirm("确认已通过你自己的渠道交付当前审核成果？本系统不会发送消息。")){await api("/api/tasks/"+id+"/action/deliver","POST");await refresh();await showTask(id)}}));
    add(actions,button("取消任务",async()=>{if(confirm("取消当前任务？")){await api("/api/tasks/"+id+"/action/cancel","POST");await refresh();await showTask(id)}},"danger"));
  }else{
    form.node.querySelectorAll("input,textarea,select").forEach(e=>e.disabled=true);
    add(actions,button("删除归档及附件",async()=>{if(confirm("永久删除此任务、消息和文件？")){await api("/api/tasks/"+id,"DELETE");$("#dialog").close();await refresh()}},"danger"));
  }
  const uploadInput=el("input");uploadInput.type="file";uploadInput.accept=".csv,.xlsx,.txt,.docx,.pdf,.pptx,.png,.jpg,.jpeg";
  const attachment=closed?null:add(el("div"),el("label","","上传授权附件（单文件 ≤ 25 MB）"),uploadInput,button("导入附件",async()=>{const file=uploadInput.files[0];if(!file)throw Error("请先选择文件");await api("/api/tasks/"+id+"/upload?name="+encodeURIComponent(file.name),"POST",file);await refresh();await showTask(id)},"secondary"));
  dialog("任务详情",add(el("div","row"),pill(t),el("span","muted","指派人："+t.sender+" · 修订 "+t.revision)),t.error?el("p","alert",t.error):null,form.node,actions,el("hr"),card("相关附件与成果",attachment,...entries(d.files,fileEntry,"暂无文件")),el("hr"),card("原始消息",...entries(d.messages,messageEntry,"手工任务或暂无关联消息")),el("hr"),card("执行记录",add(el("div","timeline"),...entries(d.audit,auditEntry,"尚未执行"))));
}
async function renderSettings(){
  const c=await api("/api/settings"),root=$("#content");root.replaceChildren();
  const flow=field("WeFlow 本机 API 地址","text",c.weflow_url),modelUrl=field("本地模型 OpenAI 兼容 API","text",c.model_url),model=field("模型名称","text",c.model),watch=field("监测白名单（会话 ID → 获准指派人 ID 数组）","textarea",JSON.stringify(c.watch,null,2)),level=field("执行等级","select",c.level,[["1","L1 感知"],["2","L2 准备"],["3","L3 自动执行获准工具"]]),retention=field("未关联消息保留天数","number",c.retention_days),lookback=field("新授权会话回溯分钟数","number",c.lookback_minutes);
  const auto=el("input");auto.type="checkbox";auto.checked=c.auto;
  const toolChecks=Object.entries(tools).map(([v,label])=>{const e=el("input");e.type="checkbox";e.checked=c.tools.includes(v);return [v,e,add(el("label","checkbox"),e,document.createTextNode(label))]});
  const sessionList=el("div");
  const members=el("div");
  const group=el("input");group.placeholder="群聊 ID（xxx@chatroom）";
  const memberDiscover=button("查询群成员",async()=>{
    const rows=await api("/api/group-members?session="+encodeURIComponent(group.value));
    members.replaceChildren(...entries(rows,m=>add(el("div","settings-item"),el("strong","",m.name),el("p","muted",m.id),button("授权此指派人",()=>{const w=JSON.parse(watch.inp.value||"{}");w[group.value]=Array.from(new Set([...(w[group.value]||[]),m.id]));watch.inp.value=JSON.stringify(w,null,2);notice("已添加至待保存白名单",true)},"secondary")),"未找到成员"));
  },"secondary");
  const q=el("input");q.placeholder="按会话名称搜索";
  const discover=button("查询 WeFlow 会话",async()=>{const sessions=await api("/api/sessions?q="+encodeURIComponent(q.value));sessionList.replaceChildren(...entries(sessions,s=>add(el("div","settings-item"),el("strong","",s.name||s.id),el("p","muted",s.id),button("添加到白名单",()=>{const w=JSON.parse(watch.inp.value||"{}");if(!w[s.id])w[s.id]=s.id.endsWith("@chatroom")?[]:[s.id];watch.inp.value=JSON.stringify(w,null,2);notice("群聊必须填入允许指派任务的实际发送人 ID；未填写时只保存消息，不自动创建任务",true)},"secondary")),"未找到会话"))},"secondary");
  add(root,add(el("div","split"),card("微信连接与工作范围",flow.wrap,el("p","muted","在启动终端配置 WEMASS_WEFLOW_TOKEN。仅授权工作会话，群聊请填写实际辅导员 ID。"),add(el("div","toolbar"),q,discover),sessionList,add(el("div","toolbar"),group,memberDiscover),members,watch.wrap,lookback.wrap),card("AI 模型与执行授权",modelUrl.wrap,model.wrap,el("p","muted","仅本机地址；WEMASS_MODEL_TOKEN 与 WEMASS_IDENTITY 由环境变量配置。请确保本地模型不会再转发数据。"),level.wrap,add(el("label","checkbox"),auto,document.createTextNode("自动执行已授权低风险工具")),...toolChecks.map(x=>x[2]),retention.wrap)),
    card("数据控制",el("p","muted","数据库与成果只保存在本机；归档关联消息保留为任务证据。可从任务详情删除。"),(()=>{const a=el("a","","导出本地任务与消息 JSON");a.href="/api/export";return a})(),el("hr"),button("保存配置",async()=>{const data={watch:JSON.parse(watch.inp.value),weflow_url:flow.inp.value,model_url:modelUrl.inp.value,model:model.inp.value,level:Number(level.inp.value),auto:auto.checked,tools:toolChecks.filter(x=>x[1].checked).map(x=>x[0]),retention_days:Number(retention.inp.value),lookback_minutes:Number(lookback.inp.value)};await api("/api/settings","PUT",data);notice("已保存配置",true);await updateStatus()})));
}
$("#refresh").onclick=()=>refresh().catch(e=>notice(e.message));
$("#new-task").onclick=newTask;
(async()=>{try{state.token=(await api("/api/session")).token;navigate("工作台");setInterval(()=>{if(state.page==="设置"||$("#dialog").open||["INPUT","TEXTAREA","SELECT"].includes(document.activeElement?.tagName)){updateStatus()}else{refresh().catch(e=>notice(e.message))}},5000)}catch(e){notice("启动失败："+e.message)}})();
