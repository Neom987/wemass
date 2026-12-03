# 第三方组件与许可证

## WeFlow
上游 https://github.com/hicccc77/WeFlow 。2026-12-03 查阅当前 main README 与 LICENSE（CC BY-NC-SA 4.0）。
旧版契约来源：
- https://github.com/hicccc77/WeFlow/blob/ca6c479496d4c7f00ccf234d567b1c51c79fe170/docs/HTTP-API.md
- https://github.com/hicccc77/WeFlow/blob/ca6c479496d4c7f00ccf234d567b1c51c79fe170/electron/services/httpService.ts

WeMass 独立实现 API 客户端，不包含上游源代码、二进制、微信数据、密钥或数据库解密工具。仅适配历史公开 API 契约。上游许可证的非商业、相同方式共享等条件需由使用者针对实际使用、修改、分发方式核实；如用于工作或商业场景，需确认授权。当前项目没有用户指定的新代码许可证，不能将公开仓库等同于获得任意使用/再分发权利。

## Python 依赖
- FastAPI / Uvicorn / Pydantic / HTTPX：本地 HTTP 服务和客户端
- openpyxl：Excel 读写
- python-docx：Word 生成
- python-pptx：PPT 生成
- PyMuPDF：PDF 生成和结构验证（AGPL 或商业许可；正式分发前评估许可义务）
- tzdata：时区数据
- pytest：测试

具体版本见 requirements.txt、requirements-dev.txt。安装后可通过 `python -m pip list` 和各包 LICENSE/METADATA 核实直接及间接依赖的实际许可证；此文件不替代完整许可证清单或法律审查。仓库没有捆绑第三方安装包，也不分发模型权重。
