# WeMass 测试报告（2026-12-03）

## 实际 CI 记录
首轮提交 e3782ef7740e1fdeaa89803488380f6716345deb：
https://github.com/Neom987/wemass/actions/runs/47055473132

- ubuntu-latest：10 passed，1 warning（0.73 秒）。
- windows-latest：10 passed，1 warning（3.14 秒）。
- 两个平台 Python 编译检查、Node JavaScript 语法检查均通过。

以上数据来自实际 GitHub Actions job 日志。

## 最新代码测试

代码提交 53da4d109fce157195ddf63f73e351193a377023：
https://github.com/Neom987/wemass/actions/runs/47055837701

- ubuntu-latest：14 passed，1 warning（1.32 秒）。
- windows-latest：14 passed，1 warning（4.39 秒）。
- 两个平台编译、JS 语法检查均通过。

新增 4 个测试覆盖自动执行权限撤销、实际 PPTX/PDF/TXT 文件生成与 SHA256 检查。此提交之后仅更新文档；如有后续代码变更，以对应提交的 CI 为准。浏览器视觉验收、真实微信 SSE 和真实模型语义能力未验证。

## 需求验收映射

|验收|已测试内容|真实环境状态|
|---|---|---|
|自动识别任务|合成消息、脚本化模型决策通过|实际微信 + LLM 未验证|
|多条消息合并|既有任务更新、原始消息关联|实际模型上下文准确率未验证|
|补充要求|revision 增长及旧审核失效|实际模型未验证|
|截止时间和优先级|带时区结构值保存|自然语言推断未验证|
|Excel 统计|真实 XLSX 文件、重复与缺项计数|复杂业务模板未实现|
|通知撰写|真实 DOCX 文件正文读取|真实模型撰写准确率未验证|
|授权附件|HTTP 上传、下载、路径限制|微信媒体自动导入未实现|
|缺少信息|待补充阻止执行|实际场景需复测|
|断线重连|模拟 HTTP 分页及重复拉取补偿|实际 SSE 断流未验证|
|程序重启|SQLite 任务状态恢复|常驻和系统启动未实测|
|去重|相同 ID 重复入库不新增|实际消息 ID 稳定性未验证|
|权限|白名单、发送者、CSRF、Host/Origin、路径、审核顺序|真实客户端环境需安全审查|

脚本化模型仅用于状态测试；HTTP MockTransport 仅用于接口契约测试，均不是生产模型或真实微信连接。实际办公成果在测试临时目录中生成、读取并校验。
