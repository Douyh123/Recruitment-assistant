# HR 招聘助手

集成简历筛选与面试评价的一体化 Web 工具，面向 HR 招聘场景。

## 功能模块

### 📄 简历筛选
- 批量拖拽上传 PDF 简历，AI 自动提取信息（姓名、学历、工作经历等）
- 规则判定：学历达标 + 年龄 ≤45 + 跳槽正常 → 通过；学历不达标 → 不通过；其他 → 待确认/待审核
- 简历自动归档到 Passed / Failed / PendingReview 文件夹
- 结果表格支持筛选、搜索、分页、详情查看
- 一键下载 CSV（Excel 可直接打开）
- 可选同步到企微智能表格

### 🎯 面试评价
- 输入岗位 JD + 面试转写记录，AI 生成结构化评价报告
- 固定五维度 5 分制评分：专业能力、稳定性、匹配度、思维能力、经验
- 每项评价附带可核查的转写证据
- 自动识别候选人姓名
- 支持导入 DOCX/TXT/Markdown 文件
- 内置 3 组正负评价样本，AI 自动学习评价标准
- 生成复试追问建议

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置 API Key
#    编辑 .env，分别填入简历筛选与面试评价自己的 API 配置

# 3. 启动服务
python app.py

# 4. 浏览器访问
#    http://127.0.0.1:8000
```

Windows 用户可直接双击「启动HR招聘助手.cmd」。

## 配置说明 (.env)

| 变量 | 用途 | 获取地址 |
|------|------|----------|
| `DASHSCOPE_API_KEY` | 简历筛选（千问多模态） | https://dashscope.console.aliyun.com/apiKey |
| `QWEN_MODEL` | 千问模型名 | 默认 qwen3.8-max |
| `DASHSCOPE_BASE_URL` | 简历筛选 API 地址 | 默认 https://dashscope.aliyuncs.com/compatible-mode/v1 |
| `OPENAI_API_KEY` | 面试评价（OpenAI 兼容） | 也可通过网页「API 设置」配置 |
| `OPENAI_MODEL` | 评价模型名 | 默认 gpt-5 |
| `OPENAI_BASE_URL` | API 地址 | 默认 https://api.openai.com/v1 |
| `WECOM_WEBHOOK_URL` | 企微智能表格推送 | 企微表格「接收外部数据」 |

## API 端点

### 简历筛选
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/resume/parse` | 上传多个 PDF，返回 task_id |
| GET | `/api/resume/parse/status/{task_id}` | 轮询解析进度与结果 |
| GET | `/api/resume/health` | 简历 AI 健康检查 + 配置状态 |
| GET | `/api/resume/config` | 获取简历筛选 API 配置 |
| POST | `/api/resume/config` | 保存简历筛选 API 配置 |
| POST | `/api/resume/sync/{task_id}` | 同步结果到企微 |
| GET | `/api/resume/download/{task_id}` | 下载 CSV |

### 面试评价
| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/interview/health` | 健康检查 + 配置状态 |
| GET | `/api/interview/config` | 获取 API 配置 |
| POST | `/api/interview/config` | 保存 API 配置 |
| POST | `/api/interview/preview` | 预览完整提示词 |
| POST | `/api/interview/generate` | 生成面试评价 |

## 文件结构

```
hr-toolkit/
├── app.py                 # 统一 FastAPI 后端
├── resume_parser.py       # 简历解析核心逻辑
├── interview_eval.py      # 面试评价核心逻辑
├── evaluation_samples.py  # 内置评价样本
├── wecom.py               # 企微智能表格推送
├── wecom_schema.json      # 企微字段映射
├── .env                   # API Key 配置
├── requirements.txt       # Python 依赖
├── templates/index.html   # 统一前端页面
├── static/
│   ├── app.js             # 前端逻辑
│   ├── styles.css         # 统一样式
│   └── jszip.min.js       # DOCX 解析库
├── pdf/                   # 简历 PDF 存放（命令行模式）
├── output/                # 解析结果输出
├── Passed/                # 归档：通过
├── Failed/                # 归档：不通过
├── PendingReview/         # 归档：待审核
├── 启动HR招聘助手.cmd      # Windows 启动脚本
└── 开始使用.txt            # 使用说明
```

## 技术栈

- **后端**：Python + FastAPI + Uvicorn
- **简历解析**：千问多模态大模型 (qwen3.8-max)
- **面试评价**：OpenAI 兼容 API（支持 gpt-5 等模型）
- **前端**：原生 HTML/CSS/JS（无框架依赖）

## 配置隔离

- 简历筛选只读取 `DASHSCOPE_API_KEY`、`QWEN_MODEL`、`DASHSCOPE_BASE_URL`。`QWEN_API_KEY` 仅保留为简历模块的旧变量兼容，不再回退到 `OPENAI_API_KEY`。
- 面试评价只读取 `OPENAI_API_KEY`、`OPENAI_MODEL`、`OPENAI_BASE_URL`。
- 简历筛选页和面试评价页分别提供自己的 API 状态、当前模型和「API 设置」按钮，互不共用配置入口。
- 保存配置时只按变量更新 `.env`，不会覆盖另一模块配置，也不会清掉企微 Webhook 等已有变量。

## 注意事项

- 必须配置对应的 API Key 才能使用各功能
- 简历解析每份约 10-20 秒；面试评价约 30-60 秒
- 任务状态保存在内存中，服务重启后清空
- AI 生成内容仅供招聘决策参考，请由面试官核实
