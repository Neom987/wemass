"""Deterministic, allowlisted file tools. No model-controlled paths, shell or network."""
import csv, hashlib, io, json, os, zipfile
from pathlib import Path
from collections import Counter
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from docx import Document
from pptx import Presentation
from pptx.util import Inches, Pt
import fitz

MAX_FILE=25*1024*1024
def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(65536),b""): h.update(chunk)
    return h.hexdigest()
def scoped(root,relative,area):
    p=(root/relative).resolve()
    if not p.is_relative_to((root/area).resolve()):
        raise ValueError("文件超出授权目录")
    return p
def check_archive(p):
    with zipfile.ZipFile(p) as z:
        if sum(i.file_size for i in z.infolist())>100*1024*1024: raise ValueError("压缩文档展开体积过大")
        if z.testzip(): raise ValueError("压缩文档损坏")
def spreadsheet_rows(p):
    if p.suffix.lower()==".csv":
        with p.open(encoding="utf-8-sig",newline="") as f:
            yield from csv.reader(f)
    elif p.suffix.lower()==".xlsx":
        check_archive(p)
        w=load_workbook(p,read_only=True,data_only=True)
        try:
            if len(w.sheetnames)!=1:
                raise ValueError("源表必须只有一张工作表，请先选择需要统计的表")
            for r in w.active.iter_rows(values_only=True):
                yield ["" if v is None else str(v) for v in r]
        finally: w.close()
    else: raise ValueError("统计仅支持 CSV/XLSX")
def xlsx(t,inputs,p):
    if not inputs: raise ValueError("缺少统计源表")
    header=None
    seen=set()
    rows=[]
    total=0
    incomplete=0
    for src in inputs:
        it=iter(spreadsheet_rows(src))
        h=tuple(str(v).strip() for v in next(it,[]))
        if not h or any(not v for v in h) or len(set(h))!=len(h):
            raise ValueError("表头为空或重复")
        if header is None: header=h
        if h!=header: raise ValueError("源表列结构不一致，请提供统一表头")
        if len(h)>100: raise ValueError("表格列数超过限制")
        for r in it:
            total+=1
            if total>50000: raise ValueError("源数据超过 50000 行")
            if len(r)!=len(h): raise ValueError("数据行与表头列数不一致")
            row=tuple(str(v).strip() for v in r)
            if row in seen: continue
            seen.add(row)
            missing=[name for name,value in zip(h,row) if not value]
            incomplete+=bool(missing)
            rows.append(row+("缺少："+ "、".join(missing) if missing else "完整",))
    w=Workbook()
    s=w.active
    s.title="汇总"
    s.append(list(header)+["完整性检查"])
    for row in rows:
        s.append(list(row))
        # Never turn external cell strings into formulas.
        for cell in s[s.max_row]:
            cell.data_type="s"
    for cell in s[1]:
        cell.data_type="s"
        cell.fill=PatternFill("solid",fgColor="176B62")
        cell.font=Font(color="FFFFFF",bold=True)
    s.freeze_panes="A2"
    s.auto_filter.ref=s.dimensions
    for i in range(1,len(header)+2):
        s.column_dimensions[get_column_letter(i)].width=24
    q=w.create_sheet("校验")
    for row in [("源记录",total),("去重后",len(rows)),("重复记录",total-len(rows)),("缺项记录",incomplete)]:
        q.append(row)
    w.save(p)
    check_archive(p)
    v=load_workbook(p,read_only=True,data_only=True)
    try:
        if v["汇总"].max_row!=len(rows)+1: raise ValueError("输出行数不一致")
    finally: v.close()
    return f"源记录 {total}，去重后 {len(rows)}，缺项 {incomplete}；仅执行同表头合并、整行去重及空值标注。需人工核对特定业务统计要求。"

def body(t):
    draft=t["draft"].strip()
    if not draft: raise ValueError("没有经过语义分析的正文；请补充草稿")
    return draft
def docx(t,inputs,p):
    if inputs: raise ValueError("当前文档工具不自动读取附件正文；请先提取并确认")
    d=Document()
    d.add_heading(t["title"],0)
    for line in body(t).splitlines():
        if line.strip(): d.add_paragraph(line)
    d.save(p)
    check_archive(p)
    if not Document(p).paragraphs: raise ValueError("空文档")
    return "DOCX 结构验证通过；内容真实性与要求符合性仍需审核"
def text(t,inputs,p):
    if inputs: raise ValueError("请先人工确认附件正文")
    p.write_text(t["title"]+"\n\n"+body(t),encoding="utf-8")
    if not p.read_text(encoding="utf-8").strip(): raise ValueError("空文件")
    return "UTF-8 文本验证通过"
def pptx(t,inputs,p):
    if inputs: raise ValueError("请先人工确认附件正文")
    r=Presentation()
    r.slide_width=Inches(13.333)
    r.slide_height=Inches(7.5)
    title=r.slides.add_slide(r.slide_layouts[0])
    title.shapes.title.text=t["title"]
    title.placeholders[1].text="工作草稿 · 待审核"
    chunks=[]
    for line in body(t).splitlines():
        if line.strip():
            chunks.extend(line[i:i+120] for i in range(0,len(line),120))
    for i in range(0,len(chunks),4):
        s=r.slides.add_slide(r.slide_layouts[1])
        s.shapes.title.text=t["title"][:30]+" · "+str(i//4+1)
        tf=s.placeholders[1].text_frame
        for index,line in enumerate(chunks[i:i+4]):
            para=tf.paragraphs[0] if index==0 else tf.add_paragraph()
            para.text=line
            para.font.size=Pt(22)
    r.save(p)
    check_archive(p)
    if len(Presentation(p).slides)<2: raise ValueError("没有内容页")
    return "PPTX 文件结构验证通过；排版与内容需审核"
def pdf(t,inputs,p):
    if inputs: raise ValueError("请先人工确认附件正文")
    d=fitz.open()
    lines=[t["title"],""]+[line[i:i+35] for line in body(t).splitlines() for i in range(0,max(1,len(line)),35)]
    for i in range(0,len(lines),37):
        page=d.new_page(width=595,height=842)
        for k,line in enumerate(lines[i:i+37]):
            page.insert_text((50,55+k*20),line,fontname="china-s",fontsize=13)
    d.save(p)
    d.close()
    with fitz.open(p) as v:
        if not len(v) or not any(page.get_text().strip() for page in v): raise ValueError("PDF 内容为空")
    return "PDF 可打开且包含文字；视觉及内容需人工审核"
REGISTRY={"xlsx":xlsx,"docx":docx,"text":text,"pptx":pptx,"pdf":pdf}
EXT={"xlsx":".xlsx","docx":".docx","text":".txt","pptx":".pptx","pdf":".pdf"}

def execute(store,t):
    from core import uid, now
    input_rows=store.rows("SELECT * FROM files WHERE task_id=? AND kind='input' ORDER BY created",t["id"])
    inputs=[]
    for f in input_rows:
        p=scoped(store.root,f["path"],"inbox")
        if digest(p)!=f["sha256"]: raise ValueError("附件校验失败")
        inputs.append(p)
    id=uid()
    tool=t["tool"]
    p=store.root/"outbox"/(id+EXT[tool])
    try:
        report=REGISTRY[tool](t,inputs,p)
        if not p.is_file() or p.stat().st_size==0: raise ValueError("成果为空")
        sha=digest(p)
        with store.db() as c:
            current=store.task(t["id"])
            if current["revision"]!=t["revision"] or current["status"]!="running":
                p.unlink(missing_ok=True)
                store.log(c,t["id"],"stale","要求已变更，旧成果已丢弃")
                return
            c.execute("INSERT INTO files VALUES(?,?,?,?,?,?,?,?)",(id,t["id"],t["revision"],"output",t["title"][:80]+EXT[tool],str(p.relative_to(store.root)),sha,now()))
            c.execute("UPDATE tasks SET status='review',updated=? WHERE id=?",(now(),t["id"]))
            store.log(c,t["id"],"verify",report+"；SHA256 "+sha)
    except Exception:
        p.unlink(missing_ok=True)
        raise
