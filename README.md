# WeMass · 微信兼职辅导员 AI 工作代理

**当前版本：v0.1 核心闭环验证版（非正式生产版）**

WeMass 在本机接收已授权的工作消息，使用本地大语言模型识别任务和关联上下文，保存执行计划，生成真实办公文件，并等待人工审核、交付确认。默认无监测范围、无自动执行权限，不向远端发送工作数据。

## 快速启动（Windows）

前提：安装 Python 3.11 或 3.12、Git。WeFlow 必须已合法登录微信并提供兼容的本地 HTTP API；当前 WeFlow-Lite 不一定支持旧接口。不要为使用本程序绕过微信登录、系统权限或上游限制。

```powershell
git clone https://github.com/Neom987/wemass.git
cd wemass
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

浏览器打开 http://127.0.0.1:8765 。也可使用 `scripts/start.ps1`。Linux/macOS 可执行 `bash scripts/start.sh`；WeFlow 客户端的操作系统支持另行确认。

### 配置微信及 AI

1. 在兼容版 WeFlow 中启用本地 HTTP API 和主动推送，设置访问令牌。不要将 API 暴露至局域网或互联网。
2. 在当前 PowerShell 会话中设置环境变量（以下为变量名称，不是实际令牌）：
   ```powershell
   $env:WEMASS_WEFLOW_TOKEN = Read-Host "WeFlow Token"
   $env:WEMASS_MODEL_TOKEN = Read-Host "Local model token (if required)"
   $env:WEMASS_IDENTITY = Read-Host "Your name / alias used in work groups"
   .\.venv\Scripts\python.exe app.py
   ```
   变量须在启动前设置；已启动时需重启。若本地模型不需要 token，可省略对应变量。不要保存实际密钥至仓库。
3. 安装并运行你选择的本地模型服务，确认它提供 OpenAI 兼容的 `/chat/completions` 和 JSON object 输出。例如 Ollama 的本机 OpenAI 兼容地址通常是 http://127.0.0.1:11434/v1 。自行安装模型；本项目不下载模型。
4. 打开设置，填写本机服务地址、实际模型名称。点击查询会话，把获得工作授权的会话加入白名单。群聊还需选择有权指派任务的实际发送者 ID。
5. 默认 L1，不自动执行。可在任务详情中明确授权本次文件生成。需要 L3 时，主动勾选自动执行及指定工具，保存设置。
6. 查看工作台状态。如果 WeFlow 版本不兼容、令牌错误或消息接口不可用，系统会显示错误。不要把仅有健康检查成功视为整个连接成功。

### 不连接微信时的手工验证

打开工作台 → 新任务 → 输入真实工作要求、交付格式及已确认正文（或上传 CSV/XLSX 源表）→ 保存修订 → 授权本次执行 → 等待待审核 → 下载检查 → 审核通过 → 自行交付 → 确认已交付。Excel 任务须上传同表头的源表并明确确认缺失条件已解决。此流程不依赖模型服务。

### 可选常驻运行

启动后保持进程运行即可后台轮询和处理队列。Windows 开机登录启动：

```powershell
.\scripts\autostart.ps1
# 如要读取本机独立配置文件：
.\scripts\autostart.ps1 -Config "C:\private\wemass.env"
# 取消：
.\scripts\autostart.ps1 -Remove
```

配置文件采用简单 KEY=value 行，必须保存在仓库之外并设置仅本人可读的 OS 权限。脚本不改变系统执行策略。开机启动脚本已提供但未在真实 Windows 桌面登录场景测试；请先确保 WeFlow/模型自行启动。

## 已实现

- 工作台、消息中心、任务中心（列表/看板/按截止日期/时间线）、Agent 工作空间、成果中心、设置。
- 历史 API 契约适配、SSE 唤醒、15 秒轮询、分页、游标与重叠补偿、去重、失败状态及重连。
- 仅保存白名单会话消息；群聊发送者权限独立校验；引用字段和媒体元数据保留。使用模型进行结构化语义决策而非关键词识别；同一指派人/会话内关联已有任务，无法关联则标记分析错误。
- 任务修订、优先级、截止时间、人工编辑、暂停、重试、归档；审批前校验当前修订的文件哈希；权限撤销会使旧执行版本失效。
- 实际生成 DOCX、XLSX、PPTX、PDF 和 TXT。Excel 仅支持同表头合并、整行去重、缺失标注与校验表；不会假装完成任意复杂统计或模板复刻。
- 手工授权附件导入和下载，版本文件、审计记录、JSON 导出、已归档任务删除、未关联消息保留期。
- 本地 SQLite、仅 loopback HTTP、跨站/Host 拒绝、写操作请求令牌、路径和哈希校验、无自动外发或命令执行接口。

## 明确未完成/未验证

真实微信实时接收、兼容当前 WeFlow-Lite、真实模型语义准确率及自然语言时限推断尚未端到端验收。SSE 仅触发历史拉取，不保留 SSE 中未获授权的聊天内容；撤回事件仅触发刷新，不保证自动推导撤回的历史任务。多模态识别、微信媒体自动下载、语音转写、复杂 Excel 模板/公式、PDF 合并/提取、OCR、网页检索、MCP、日历、模型自我检查和多步骤 DAG 执行、可检索长期工作记忆、自动周报月报、在线 Office 预览/编辑、桌面安装包和跨设备同步未实现。原始要求中的全部功能不可据此宣称完成。

## 安全

数据默认在用户家目录 `.wemass` 下，Windows 可设置 WEMASS_DATA 为仅本人可访问的文件夹。数据库和文件尚未做应用层加密；建议启用系统磁盘加密、专用用户目录和备份。仅允许 loopback 模型地址，但你仍需核实模型服务没有向外部服务转发学生信息。没有远端模型模式、学生记录写入、消息发送或外部系统提交功能。未经用户与机构授权不得处理个人信息。导出的 JSON 可能含工作内容，不要共享到仓库。

## 开发与测试

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -v
node --check ui/app.js
```

测试使用合成消息及脚本化模型决策和 HTTP MockTransport；实际文件写入及读取检查不是模拟成果。详见 [TEST_REPORT.md](TEST_REPORT.md)、[HANDOFF.md](HANDOFF.md)、[DESIGN.md](DESIGN.md)、[THIRD_PARTY.md](THIRD_PARTY.md)。CI：[GitHub Actions](https://github.com/Neom987/wemass/actions)。

## 文件布局

- app.py：本地 API / 安全边界
- core.py：数据库结构、任务修订、模型调用
- weflow.py：历史 HTTP / SSE 独立适配器
- engine.py：同步、分析、执行、保留期后台循环
- worktools.py：受限办公工具与结果校验
- ui/：响应式工作台
- scripts/：启动和 Windows 登录启动脚本
- tests/：状态、权限、实际文件生成及 HTTP 契约测试
