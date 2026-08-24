# HR 招聘助手

一个面向 HR 招聘场景的本地 Web 工具，集成简历批量筛选和面试记录评价。项目使用 FastAPI 提供后端接口，浏览器访问单页前端。

## 功能

### 简历筛选

- 批量上传 PDF 简历，调用千问多模态模型提取候选人信息。
- 根据学历、年龄、工作经历和跳槽频率等规则生成“通过 / 不通过 / 待确认”结果。
- 异步处理任务，前端可轮询进度和查看结果。
- 支持结果筛选、搜索、分页和 CSV 下载，导出的 CSV 可直接用 Excel 打开。
- 按判定结果将原始 PDF 归档到 `Passed/`、`Failed/`、`PendingReview/`。
- 可选通过企业微信 Webhook 推送结果。

### 面试评价

- 输入岗位 JD 和面试转写记录，生成结构化评价报告。
- 从专业能力、稳定性、匹配度、思维能力、经验五个维度评分，每项 5 分制。
- 每项评价包含可核查的面试证据，并生成复试追问建议。
- 支持 DOCX、TXT 和 Markdown 面试记录导入。
- 内置评价样例，可用于补充和调整评价标准。

## 快速开始

### 1. 安装依赖

建议使用 Python 3.10 或更高版本：

```bash
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. 配置 API

编辑项目根目录的 `.env`，至少配置需要使用的模块对应的 API Key。也可以启动后在页面中分别配置，保存时只更新当前模块的配置，不会覆盖另一模块或企业微信配置。

```dotenv
# 简历筛选
DASHSCOPE_API_KEY=your_dashscope_key
QWEN_MODEL=qwen3.8-max
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1

# 面试评价
OPENAI_API_KEY=your_openai_key
OPENAI_MODEL=gpt-5
OPENAI_BASE_URL=https://api.openai.com/v1

# 可选，企业微信智能表格 Webhook
WECOM_WEBHOOK_URL=https://your-wecom-webhook-url
```

| 变量 | 用途 | 默认值 |
| --- | --- | --- |
| `DASHSCOPE_API_KEY` | 简历筛选 API Key | 无 |
| `QWEN_MODEL` | 简历筛选模型 | `qwen3.8-max` |
| `DASHSCOPE_BASE_URL` | 简历筛选 API 地址 | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| `OPENAI_API_KEY` | 面试评价 API Key | 无 |
| `OPENAI_MODEL` | 面试评价模型 | `gpt-5` |
| `OPENAI_BASE_URL` | 面试评价 API 地址 | `https://api.openai.com/v1` |
| `WECOM_WEBHOOK_URL` | 企业微信推送地址 | 可选 |

不要把包含真实 API Key 的 `.env` 提交到版本库。

### 3. 启动服务

```bash
python app.py
```

打开 <http://127.0.0.1:8000>。服务默认只监听本机地址 `127.0.0.1:8000`。

## API 端点

### 简历筛选

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/resume/parse` | 上传一个或多个 PDF，返回 `task_id` |
| `GET` | `/api/resume/parse/status/{task_id}` | 查询任务进度和结果 |
| `GET` | `/api/resume/health` | 查看简历模块健康状态和配置状态 |
| `GET` / `POST` | `/api/resume/config` | 读取 / 保存简历模块配置 |
| `POST` | `/api/resume/sync/{task_id}` | 将任务结果推送到企业微信 |
| `GET` | `/api/resume/download/{task_id}` | 下载任务结果 CSV |

### 面试评价

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/interview/health` | 查看面试模块健康状态和配置状态 |
| `GET` / `POST` | `/api/interview/config` | 读取 / 保存面试模块配置 |
| `POST` | `/api/interview/preview` | 预览评价提示词 |
| `POST` | `/api/interview/generate` | 生成面试评价报告 |

## 项目结构

```text
hr-toolkit/
├── app.py                    # FastAPI 应用和 HTTP 路由
├── resume_parser.py          # PDF 简历解析、规则判定和文件归档
├── interview_eval.py         # 面试评价提示词和结果生成
├── evaluation_samples.py     # 内置评价样例
├── config_store.py            # .env 配置读写与配置校验
├── wecom.py                   # 企业微信智能表格推送
├── templates/index.html       # Web 页面
├── static/app.js              # 前端交互逻辑
├── static/styles.css          # 页面样式
├── tests/                     # API 配置隔离测试
├── docs/                      # 面向开发者的 Code Wiki
├── pdf/                       # 命令行模式的待处理 PDF
├── output/                    # 命令行模式的结果文件
├── Passed/                    # 通过的简历归档
├── Failed/                    # 不通过的简历归档
└── PendingReview/             # 待确认简历归档
```

## 测试

在项目根目录运行：

```bash
python -m unittest discover -s tests -p "test*.py"
python -m unittest test_config_split.py
```

测试不会调用真实模型接口，重点覆盖配置隔离、配置保存和 API 配置端点行为。

## 开发文档

- [开发文档索引](docs/README.md)
- [项目架构](docs/01-architecture.md)
- [后端模块](docs/02-backend.md)
- [前端模块](docs/03-frontend.md)
- [API 参考](docs/04-api-reference.md)
- [配置与运行](docs/05-config-and-run.md)

## 注意事项

- AI 输出仅供招聘决策参考，最终结论应由招聘人员复核。
- 任务状态和结果保存在进程内存中，服务重启后任务记录会丢失。
- 简历解析和面试评价耗时取决于文件数量、文件大小及模型接口响应速度。
- 处理候选人简历和面试记录时，请遵守适用的数据保护和隐私合规要求。
