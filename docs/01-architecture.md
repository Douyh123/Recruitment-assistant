# 01 · 项目整体架构

## 1.1 项目定位

`hr-toolkit` 是一个**单进程、本地部署**的 Web 工具，面向 HR 招聘流程，把两件原本割裂的事合到一个页面里：

1. **简历筛选**：批量上传 PDF 简历 → AI 提取结构化字段 → 代码规则判定 → 自动归档 + CSV / 企微推送。
2. **面试评价**：岗位 JD + 面试转写文本 → AI 五维度 5 分制评价 → 结构化报告 + 复试追问。

设计取向：

- **轻量单体**：一个 `app.py` 暴露全部 HTTP 接口，无微服务、无消息队列、无外部数据库。
- **任务态存内存**：简历解析任务用 `dict + threading.Lock` 维护，进程重启即丢失（详见 1.6 节限制）。
- **AI 即业务**：核心能力由两家大模型提供；业务代码负责 prompt 工程、结果标准化与规则判定。
- **前端零依赖**：原生 HTML/CSS/JS，仅引入一个第三方库 `jszip.min.js` 用于 DOCX 解析。

## 1.2 技术栈

| 层 | 选型 | 说明 |
|----|------|------|
| Web 框架 | FastAPI | 同步路由 + `async` 上传接口，挂载 `/static` 静态目录 |
| ASGI 服务器 | Uvicorn | `python app.py` 直接 `uvicorn.run(...)` 启动 |
| 简历 AI | 阿里千问多模态 (`qwen3.8-max`) | 通过 DashScope OpenAI 兼容模式调用，可直接吃 PDF base64 |
| 面试 AI | OpenAI 兼容 API（默认 `gpt-5`，可改） | 使用 `response_format=json_schema` 强约束输出 |
| 配置 | python-dotenv + `.env` | 同时支持运行时通过网页「API 设置」写回 `.env` |
| HTTP 客户端 | requests | 仅用于企微 Webhook 推送 |
| 并发 | `concurrent.futures.ThreadPoolExecutor` | 简历批量解析上限 4 并发 |
| 前端 | 原生 HTML/CSS/JS | 单页面 + Tab 切换；`localStorage` 草稿；`<dialog>` 弹窗 |
| 前端依赖 | JSZip（`static/jszip.min.js`） | 浏览器侧解压 DOCX → `word/document.xml` → 文本 |

## 1.3 整体架构图

```
┌───────────────────────────────────────────────────────────────────────┐
│                         浏览器（单页面 SPA）                            │
│  templates/index.html  +  static/app.js  +  styles.css  +  jszip.min.js │
│   ├─ 简历筛选 Tab：拖拽上传 / 轮询进度 / 表格 / CSV / 企微同步           │
│   └─ 面试评价 Tab：JD&转写录入 / 提示词预览 / 评价结果 / API 设置         │
└───────────────┬───────────────────────────────────┬────────────────────┘
                │ HTTP (fetch)                       │ HTTP (fetch)
                ▼                                    ▼
┌───────────────────────────────────────────────────────────────────────┐
│                          app.py  (FastAPI)                            │
│   ┌─────────────────── 路由层 ──────────────────┐                       │
│   │  GET  /                       → index.html │                       │
│   │  POST /api/resume/parse       → 启动任务   │                       │
│   │  GET  /api/resume/parse/status/{id}        │                       │
│   │  POST /api/resume/sync/{id}   → 企微推送   │                       │
│   │  GET  /api/resume/download/{id} → CSV      │                       │
│   │  GET/POST /api/interview/config             │                       │
│   │  POST /api/interview/preview | generate    │                       │
│   │  GET  /api/interview/health                 │                       │
│   └───────────────┬───────────────────────────┘                       │
│                   │ 任务调度                                              │
│   ┌───────────────▼───────────────────────────┐                       │
│   │  内存任务表 tasks{} + tasks_lock          │                       │
│   │  ThreadPoolExecutor(max_workers=4)        │                       │
│   │  _parse_one() → _run_task()               │                       │
│   └───────┬───────────────────────────┬──────┘                       │
└───────────┼───────────────────────────┼───────────────────────────────┘
            ▼                            ▼
┌────────────────────────┐    ┌────────────────────────────────────────┐
│  resume_parser.py      │    │  interview_eval.py                     │
│  ├─ extract_pdf_from_  │    │  ├─ validate_input / build_user_prompt │
│  │   bytes()           │    │  ├─ EVALUATION_SCHEMA (JSON Schema)     │
│  ├─ _calc_job_hopping()│    │  ├─ normalize_evaluation()              │
│  ├─ judge_resume()     │    │  ├─ public_config / save_config         │
│  ├─ archive_pdf_bytes()│    │  └─ generate_evaluation()               │
│  └─ _stringify()       │    └──────────────┬─────────────────────────┘
└──────┬─────────────────┘                    │
       │ 依赖                                   │ 调用
       ▼                                       ▼
┌────────────────────────┐    ┌────────────────────────────────────────┐
│  wecom.py              │    │  evaluation_samples.py                │
│  ├─ load_schema()      │    │  EVALUATION_SAMPLE_PAIRS (3 组)        │
│  ├─ build_add_records()│    │  format_evaluation_samples()           │
│  └─ push_rows_to_wecom()│   └────────────────────────────────────────┘
└──────┬─────────────────┘
       │
       ▼  读取
┌────────────────────────┐
│  wecom_schema.json     │   字段 ID → 字段定义（title/type/enum）
└────────────────────────┘

          ┌──────────────────────────────────────────┐
          │  外部服务                                  │
          │  ┌─ DashScope (千问多模态)  → PDF 解析     │
          │  ├─ OpenAI 兼容 API        → 面试评价     │
          │  └─ 企微智能表格 Webhook    → 推送         │
          └──────────────────────────────────────────┘

          ┌──────────────────────────────────────────┐
          │  文件系统（项目根目录）                    │
          │  ├─ Passed/    归档：通过                │
          │  ├─ Failed/    归档：不通过              │
          │  ├─ PendingReview/ 归档：待审核/待确认   │
          │  ├─ pdf/       命令行模式 PDF 存放        │
          │  ├─ output/    命令行模式 CSV 输出        │
          │  └─ .env       API Key / 模型 / 企微 URL  │
          └──────────────────────────────────────────┘
```

## 1.4 目录结构

```
hr-toolkit/
├── app.py                  # 统一 FastAPI 后端（路由 + 任务调度）
├── resume_parser.py        # 简历解析 + 规则判定 + 归档（千问多模态）
├── interview_eval.py       # 面试评价 prompt + JSON Schema + 配置管理
├── evaluation_samples.py   # 内置 3 组正负评价样本
├── wecom.py                # 企微智能表格 Webhook 推送
├── wecom_schema.json       # 企微字段 ID → 字段定义映射
├── .env                    # 本地私密配置（API Key / 模型 / Base URL / Webhook）
├── requirements.txt        # Python 依赖
├── templates/
│   └── index.html          # 统一前端页面（双 Tab）
├── static/
│   ├── app.js              # 前端逻辑（简历模块 + 面试模块）
│   ├── styles.css          # 统一样式
│   └── jszip.min.js        # 第三方：浏览器端 DOCX 解压
├── pdf/                    # （命令行模式）待解析 PDF 存放
├── output/                 # （命令行模式）CSV 输出目录
├── Passed/                 # 归档：通过
├── Failed/                 # 归档：不通过
├── PendingReview/          # 归档：待审核 / 待确认
├── README.md               # 面向用户的项目说明
├── 启动HR招聘助手.cmd       # Windows 一键启动脚本
├── 开始使用.txt             # 面向用户的中文使用说明
└── docs/                   # 本 Code Wiki
    ├── README.md
    ├── 01-architecture.md
    ├── 02-backend.md
    ├── 03-frontend.md
    ├── 04-api-reference.md
    └── 05-config-and-run.md
```

## 1.5 模块依赖关系

模块间是**单向依赖**，没有循环；`app.py` 是唯一的入口与编排层。

```
                    app.py
                  ┌───┼───┐
            ┌─────┘   │   └──────┐
            ▼         ▼          ▼
   resume_parser  interview_eval  wecom
            │         │            │
            │         │            ▼
            └───┐     │     wecom_schema.json
                ▼     │
              wecom   │     （resume_parser 命令行模式
                      │      也会调用 wecom 推送）
                      ▼
              evaluation_samples
```

文字版依赖清单：

- `app.py`
  - → `resume_parser`（`extract_pdf_from_bytes` / `archive_pdf_bytes` / `judge_resume` / `_stringify` / `_calc_job_hopping` / `FIELD_ORDER`）
  - → `interview_eval`（`public_config` / `save_config` / `preview_prompt` / `generate_evaluation`）
  - → `wecom.push_rows_to_wecom`
- `resume_parser.py`
  - → `wecom.push_rows_to_wecom`（命令行 `main()` 末尾推送）
  - → `openai.OpenAI` + `dotenv`
- `interview_eval.py`
  - → `evaluation_samples.format_evaluation_samples`
  - → `openai.OpenAI` + `dotenv`
- `wecom.py`
  - → `wecom_schema.json`（文件读取）
  - → `requests` + `dotenv`
- `evaluation_samples.py`：纯数据模块，无外部依赖
- 前端 `app.js`：依赖 `jszip.min.js`（仅 DOCX 导入分支）

## 1.6 核心数据流

### 简历筛选流

```
浏览器                  app.py                 resume_parser            千问 API        文件系统/企微
  │  拖拽 N 份 PDF         │                        │                      │                │
  │ ──POST /api/resume/parse(files)─▶│              │                      │                │
  │                        │  生成 task_id           │                      │                │
  │                        │  存 tasks{} 并起线程   │                      │                │
  │                        │  ─调用 _run_task()────▶│                      │                │
  │                        │                        │  对每份 PDF：         │                │
  │                        │                        │  ─extract_pdf_from_  │                │
  │                        │                        │    bytes(name,bytes)─▶│ (qwen3.8-max) │
  │                        │                        │  ◀────JSON 字段──────│                │
  │                        │                        │  _stringify +        │                │
  │                        │                        │  _calc_job_hopping   │                │
  │                        │                        │  judge_resume        │                │
  │                        │                        │  archive_pdf_bytes──▶│                │ ─写 Passed/Failed/
  │                        │                        │                      │                │   PendingReview
  │ ──GET /parse/status/{id}─▶│ (每秒轮询)          │                      │                │
  │  ◀─{total,done,finished,results[]}─│            │                      │                │
  │  渲染表格/进度条        │                        │                      │                │
  │ ──GET /download/{id}────▶│ 返回 CSV (utf-8-sig)  │                      │                │
  │ ──POST /sync/{id}──────▶│ ─push_rows_to_wecom()─▶│ ──────────────────────────POST webhook─▶ 企微表格
```

要点：

- **并发上限 4**（`MAX_WORKERS`），结果按提交顺序回填到 `results[idx]`，但「实时结果列表」按完成顺序展示。
- **跳槽频率由代码计算，覆盖 AI 输出**：`_calc_job_hopping()` 用正则解析年月、排除实习、取最近 3 段正式工作判断。
- **PDF 归档按判定结果**：`Passed / Failed / PendingReview`，同名文件覆盖。

### 面试评价流

```
浏览器                        app.py                 interview_eval          OpenAI 兼容 API
  │  录入 JD + 转写 + 候选人名   │                        │                      │
  │ ──POST /api/interview/preview(data)─▶│               │                      │
  │                        │  ─preview_prompt(data)─▶│                      │
  │                        │                        │  validate_input       │
  │                        │                        │  build_user_prompt    │
  │                        │                        │  (内嵌 evaluation_   │
  │                        │                        │   samples 正负样本)   │
  │  ◀──{prompt: 完整提示词}──│  ◀────────────────│                      │
  │  （用户检查弹窗）        │                        │                      │
  │ ──POST /api/interview/generate(data)─▶│          │                      │
  │                        │  ─generate_evaluation()─▶│                      │
  │                        │                        │  build_user_prompt   │
  │                        │                        │  ─chat.completions──▶│ (json_schema 严格模式)
  │                        │                        │  ◀────JSON 结果──────│
  │                        │                        │  normalize_evaluation │
  │                        │                        │  （维度顺序/分数校验）│
  │  ◀──{result,model,requestId}──│  ◀────────────│                      │
  │  渲染五维度评分卡        │                        │                      │
```

要点：

- **评价样本不进前端**：`evaluation_samples.py` 仅在服务端 `build_user_prompt()` 内拼进 prompt；前端预览版会用占位文本替换。
- **JSON Schema 强约束**：`response_format=json_schema` + `strict=True`，5 维度固定、`overall_score` 由 5 维算术平均重算（覆盖 AI 输出，避免与维度分矛盾）。
- **配置可热改**：网页「API 设置」直接写回 `.env` 并同步设置 `os.environ`，下次调用即生效，无需重启。

## 1.7 关键设计取舍

| 设计点 | 取舍 | 原因 |
|--------|------|------|
| 单文件后端 | 一个 `app.py` 装下所有路由 | 项目小，拆服务反而增加维护成本 |
| 任务态存内存 | `dict + Lock`，不落库 | 简历筛选是一次性批处理，无需持久化；代价是**服务重启任务即丢** |
| 跳槽频率代码计算 | 覆盖 AI 输出 | 规则可解释、可审计；AI 易在日期解析上出错 |
| 综合评分代码计算 | `round(五维均值)`，覆盖 AI 输出 | 强约束与维度分一致，避免 AI 算错 |
| 前端零框架 | 原生 JS + `<dialog>` | 双 Tab + 表格 + 表单量级，框架不划算；唯一引入 JSZip 是为了浏览器端 DOCX 解析 |
| `.env` 写回 | 网页设置直接覆盖 `.env` | 让非技术用户也能改配置；代价是**密钥以明文存于本地文件**，已在 UI 提示 |
| 简历用千问、面试用 OpenAI 兼容 | 两套不同模型 | 简历需要多模态吃 PDF（千问支持）；面试需要 `json_schema` 严格输出（OpenAI 兼容协议） |
| API 配置隔离 | 简历与面试分别使用各自变量与配置接口 | 避免跨模块 Key 回退、误写和联动覆盖 |

## 1.8 已知限制

- 任务状态仅存内存，**服务重启即丢失**（含未完成与已完成任务）。
- 简历解析每份约 10–20 秒，受千问 API 限流影响；并发上限 4。
- 面试评价约 30–60 秒，单次请求 120 秒超时。
- `.env` 中 API Key 为明文，需自行保管项目文件夹，**勿分享/提交到 Git**。
- 前端 DOCX 解析依赖 JSZip，PDF 转写文本需用户自行复制粘贴。
- AI 生成内容仅供招聘决策参考，须由面试官核实证据。
