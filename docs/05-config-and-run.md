# 05 · 配置 / 依赖 / 运行方式

本章面向运维与开发者，覆盖环境变量、Python 依赖、安装步骤、三种启动方式、常见问题与注意事项。

## 5.1 环境变量（`.env`）

`.env` 由 `python-dotenv` 在 `resume_parser.py` / `interview_eval.py` / `wecom.py` 启动时加载，所有变量都是**字符串值**（写入时带双引号）。

| 变量 | 用途 | 默认 / 取值 | 来源模块 |
|------|------|-------------|----------|
| `DASHSCOPE_API_KEY` | 千问 API Key（简历筛选主用） | 必填（无默认） | `resume_parser` |
| `QWEN_API_KEY` | 简历筛选旧变量兼容名，仅用于读取 | — | `resume_parser` |
| `OPENAI_API_KEY` | 面试评价 API Key | 必填（面试模块） | `interview_eval` |
| `OPENAI_MODEL` | 面试评价模型名 | `gpt-5` | `interview_eval` |
| `OPENAI_BASE_URL` | 面试评价 API 地址 | `https://api.openai.com/v1` | `interview_eval` |
| `DASHSCOPE_BASE_URL` | 简历筛选 API 地址 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `resume_parser` |
| `WECOM_WEBHOOK_URL` | 企微智能表格「接收外部数据」Webhook | 不配置则跳过推送 | `wecom` |

### 多变量兼容逻辑

简历与面试模块分别独立读取自己的变量：

```
简历筛选：`DASHSCOPE_API_KEY → QWEN_API_KEY → ""`

面试评价：`OPENAI_API_KEY → ""`
```

两个模块不会互相复制或回退 API Key。保存网页设置时，只更新当前模块的环境变量；缺少哪一套配置，对应页面就显示未配置。

### `.env` 模板

> ⚠️ **安全提示**：`.env` 中 API Key 为明文存储，请勿分享配置完成后的项目文件夹，也勿提交到 Git。

```ini
# HR 工具箱本地私密配置，请勿分享或提交到 Git
DASHSCOPE_API_KEY="<your-dashscope-key>"
OPENAI_API_KEY="<your-openai-key>"
OPENAI_MODEL="gpt-5"
OPENAI_BASE_URL="https://api.openai.com/v1"
WECOM_WEBHOOK_URL="<your-wecom-webhook-or-leave-empty>"
```

> 项目根目录的 `.env` 不会随仓库分发，需用户自行创建。也可以通过网页「API 设置」弹窗在线写入（见 5.5）。

### 获取 API Key

- 千问（DashScope）：https://dashscope.console.aliyun.com/apiKey
- OpenAI 兼容服务：以服务商文档为准
- 企微智能表格 Webhook：在智能表格「接收外部数据」处复制 URL

## 5.2 Python 依赖（`requirements.txt`）

```text
# HR 招聘助手 — Python 依赖
openai>=1.0.0
python-dotenv>=1.0.0
fastapi>=0.100.0
uvicorn>=0.20.0
python-multipart>=0.0.6
requests>=2.31
```

| 依赖 | 用途 |
|------|------|
| `openai` | 调用千问多模态与 OpenAI 兼容 API（简历提取 + 面试评价） |
| `python-dotenv` | 加载 `.env` |
| `fastapi` | Web 框架 |
| `uvicorn` | ASGI 服务器 |
| `python-multipart` | FastAPI 解析 `multipart/form-data` 上传 PDF（必须，否则 `UploadFile` 报错） |
| `requests` | 企微 Webhook POST 推送 |

> Python 版本：建议 3.10+（代码使用了 `list[UploadFile]` 等 3.9+ 语法与 `tuple` 类型注解）。

## 5.3 安装步骤

```bash
# 1. 进入项目目录
cd /path/to/hr-toolkit

# 2. （推荐）创建虚拟环境
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate

# 3. 安装依赖
pip install -r requirements.txt

# 4. 配置 API Key（编辑 .env，至少填 DASHSCOPE_API_KEY）
#    也可启动后通过网页「API 设置」在线配置
```

> Windows 用户首次双击「启动HR招聘助手.cmd」会自动检查并安装依赖，无需手动执行 `pip install`。

## 5.4 启动方式

### 方式 A：直接命令行（跨平台）

```bash
python app.py
```
- 默认监听 `127.0.0.1:8000`。
- 浏览器访问 http://127.0.0.1:8000
- `Ctrl+C` 停止。

### 方式 B：Windows 一键启动

双击项目根目录的 `启动HR招聘助手.cmd`：

1. 设置控制台为 UTF-8（`chcp 65001`）。
2. 检查 `python` 是否在 PATH；不在则报错退出。
3. `python -c "import fastapi, uvicorn, openai, dotenv"` 检查依赖；缺失则自动 `pip install -r requirements.txt`。
4. 检查 `.env` 是否含 `DASHSCOPE_API_KEY=`，缺失给出警告。
5. `start "" http://127.0.0.1:8000` 自动打开浏览器。
6. `python app.py` 启动服务。

### 方式 C：开发模式（带热重载，可选）

```bash
uvicorn app:app --host 127.0.0.1 --port 8000 --reload
```
- `--reload` 修改 Python 文件后自动重启，便于调试。
- 注意：`app.py` 内的 `if __name__ == "__main__"` 块在 `uvicorn app:app` 方式下不会执行。

### 方式 D：命令行批处理简历（不走 Web）

```bash
python resume_parser.py
```
- 直接处理 `pdf/` 目录下所有 PDF，输出到 `output/pdf_ai提取结果2.csv`。
- 末尾会自动尝试企微推送（未配置则跳过）。
- 适合无界面环境或一次性大批量处理。

## 5.5 在线修改配置

启动后浏览器打开页面，简历筛选页和面试评价页各自的 API 设置区域可分别在线修改对应模块配置：

- 字段：API Key（≥10 字符）/ 模型名 / API 地址（`http(s)://...`）。
- 保存即写回 `.env`，并同步 `os.environ`，**下次调用立刻生效，无需重启**。
- 已保存的密钥不会在页面回显，只显示脱敏 `keyHint`（如 `sk-••••abcd`）。
- 首次保存必须输入 API Key；已有配置时可留空 Key 仅修改模型或地址，系统会保留当前模块已保存的 Key。

## 5.6 运行时目录与归档

启动后，项目根目录会按需创建以下文件夹：

| 目录 | 触发 | 用途 |
|------|------|------|
| `Passed/` | 简历判定为「通过」 | 归档对应 PDF（同名覆盖） |
| `Failed/` | 简历判定为「不通过」 | 归档对应 PDF |
| `PendingReview/` | 简历判定为「待审核 / 待确认」 | 归档对应 PDF |
| `pdf/` | 命令行模式 `python resume_parser.py` | 待解析 PDF 存放（手动放置） |
| `output/` | 命令行模式 | 输出 `pdf_ai提取结果2.csv` |

Web 模式下，PDF 字节流只在内存中处理并归档，不会落盘到 `pdf/`。

## 5.7 常见问题

| 现象 | 原因 / 解决 |
|------|-------------|
| 启动报 `未配置 DashScope API Key` | `.env` 未填 `DASHSCOPE_API_KEY`，或变量名拼写错误 |
| 简历解析报 `模型返回内容为空` | 千问返回空，多为限流或 PDF 过大，稍后重试 |
| 面试评价报 `API Key 与当前 Base URL 不匹配` | key 与 `OPENAI_BASE_URL` 不属同一服务商；改 `.env` 或在线设置 |
| 面试评价报 `AI 请求超过 120 秒` | 转写过长或网络慢，精简输入或重试 |
| 企微推送返回 `跳过` | 未配置 `WECOM_WEBHOOK_URL` / 无 `wecom_schema.json` / 无可推送记录 |
| 企微推送 `errcode != 0` | 智能表格字段 ID 与 `wecom_schema.json` 不一致，需同步更新 schema |
| CSV 下载报 `PermissionError` | `output/pdf_ai提取结果2.csv` 被 Excel 锁定，关闭 Excel 重试（命令行模式） |
| 服务重启后任务丢失 | 任务态仅存内存（已知限制），无法恢复 |
| Windows 启动脚本报 `未找到 Python` | 未安装 Python 或未加入 PATH，装 3.10+ 并勾选 Add to PATH |

## 5.8 注意事项

- **本地部署**：默认仅监听 `127.0.0.1`，外网不可访问；如需局域网共享，改 `app.py` 末尾 `host="0.0.0.0"` 并自行负责访问控制。
- **隐私**：所有简历 PDF 与面试材料仅在本地处理；面试 AI 调用是一次性请求，服务端**不持久化**面试材料（提示词在内存中拼装即发即弃）。
- **任务态**：简历解析任务存在内存 `tasks{}`，服务重启即清空（含未完成与已完成）。
- **并发**：简历解析线程池上限 4（`MAX_WORKERS`），并发过高可能触发千问限流。
- **性能**：简历解析每份约 10–20 秒；面试评价约 30–60 秒。
- **AI 输出仅供参考**：判定结果、跳槽频率、面试评价均由 AI 与规则生成，招聘决策须由人工核实。
- **二次开发**：修改智能表格字段需同步更新 `wecom_schema.json`；修改面试维度需同时改 `DIMENSION_NAMES` 与 `EVALUATION_SCHEMA`；修改简历字段需同时改 `resume_parser.SYSTEM_PROMPT` 与 `FIELD_ORDER` 与 `CSV_FIELDS`（`app.py`）。
