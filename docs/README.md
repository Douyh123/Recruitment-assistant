# HR 招聘助手 · Code Wiki

> 集成简历筛选与面试评价的一体化 Web 工具，面向 HR 招聘场景。

本 Wiki 对 `hr-toolkit` 仓库的代码结构、模块职责、关键接口与运行方式做了系统化梳理，供开发者快速上手、维护与二次开发参考。

---

## 文档导航

| 编号 | 文档 | 内容要点 |
|------|------|----------|
| 01 | [项目整体架构](./01-architecture.md) | 项目定位、技术栈、整体架构图、目录结构、模块依赖关系、核心数据流 |
| 02 | [后端模块详解](./02-backend.md) | `app.py` / `resume_parser.py` / `interview_eval.py` / `evaluation_samples.py` / `wecom.py` 的职责与关键函数 |
| 03 | [前端模块详解](./03-frontend.md) | `templates/index.html` / `static/app.js` / `styles.css` / `jszip.min.js` 的结构与关键函数 |
| 04 | [API 接口参考](./04-api-reference.md) | 全部 HTTP 接口的方法、路径、入参、返回值与典型流程 |
| 05 | [配置 / 依赖 / 运行](./05-config-and-run.md) | `.env` 环境变量、`requirements.txt` 依赖清单、安装与启动方式、注意事项 |

---

## 项目一句话概览

- **后端**：Python + FastAPI + Uvicorn，单文件 `app.py` 统一暴露简历与面试两组 API。
- **简历筛选**：调用阿里千问多模态大模型 (`qwen3.8-max`) 从 PDF 提取结构化字段，再用代码规则判定「通过 / 不通过 / 待确认 / 待审核」并自动归档。
- **面试评价**：基于 OpenAI 兼容 API（默认 `gpt-5`，可改千问等其他兼容模型），固定五维度（专业能力 / 稳定性 / 匹配度 / 思维能力 / 经验）5 分制输出结构化报告。
- **前端**：原生 HTML/CSS/JS（无框架），单页面承载两个功能 Tab，自带拖拽上传、轮询进度、CSV 下载、企微同步、API 设置弹窗等。
- **可选集成**：企微智能表格 Webhook 推送（`wecom.py` + `wecom_schema.json`）。

---

## 快速链接

- 想了解整体怎么跑 → [01-architecture.md](./01-architecture.md)
- 想改后端逻辑 → [02-backend.md](./02-backend.md)
- 想改前端交互 → [03-frontend.md](./03-frontend.md)
- 想对接接口 → [04-api-reference.md](./04-api-reference.md)
- 想本地启动 → [05-config-and-run.md](./05-config-and-run.md)

> 项目根目录另有一份面向最终用户的 [../README.md](../README.md)，内容偏使用说明；本 Wiki 面向开发者，侧重代码层面。
