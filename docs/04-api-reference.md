# 04 · API 接口参考

所有接口由 `app.py` 暴露，监听 `http://127.0.0.1:8000`。除 `/` 与 `/static/*` 外，均以 `/api/` 前缀分组：简历接口在 `/api/resume/*`，面试接口在 `/api/interview/*`。

## 接口总览

| 方法 | 路径 | 模块 | 用途 |
|------|------|------|------|
| GET | `/` | 页面 | 返回 `templates/index.html` |
| GET | `/static/{file}` | 静态 | 由 FastAPI `StaticFiles` 提供（`app.js` / `styles.css` / `jszip.min.js`） |
| POST | `/api/resume/parse` | 简历 | 上传多个 PDF，返回 `task_id` |
| GET | `/api/resume/parse/status/{task_id}` | 简历 | 轮询解析进度与结果 |
| GET | `/api/resume/health` | 简历 | 健康检查 + API 配置状态 |
| GET | `/api/resume/config` | 简历 | 读取 API 配置（脱敏） |
| POST | `/api/resume/config` | 简历 | 保存 API 配置（写回 `.env`） |
| POST | `/api/resume/sync/{task_id}` | 简历 | 把结果推送到企微智能表格 |
| GET | `/api/resume/download/{task_id}` | 简历 | 下载 CSV |
| GET | `/api/interview/health` | 面试 | 健康检查 + API 配置状态 |
| GET | `/api/interview/config` | 面试 | 读取 API 配置（脱敏） |
| POST | `/api/interview/config` | 面试 | 保存 API 配置（写回 `.env`） |
| POST | `/api/interview/preview` | 面试 | 预览完整提示词（含样本占位） |
| POST | `/api/interview/generate` | 面试 | 生成面试评价 |

---

## 4.1 页面与静态

### GET `/`
- 返回：`text/html`，内容为 `templates/index.html` 全文（`utf-8`）。

### GET `/static/*`
- 由 `app.mount("/static", StaticFiles(directory=BASE_DIR / "static"))` 提供。
- 实际访问：`/static/app.js`、`/static/styles.css`、`/static/jszip.min.js`。

---

## 4.2 简历筛选 API

### POST `/api/resume/parse`

上传多份 PDF 启动批量解析任务。

- 请求：`multipart/form-data`，字段 `files`（可重复，多个 PDF）。
- 处理：过滤非 PDF / 无文件名的项 → 生成 `task_id = uuid4().hex` → 存入 `tasks{}` → 起后台线程 `_run_task`。
- 返回（200）：
```json
{ "task_id": "<32位hex>", "total": 5 }
```
- 错误：
  - 400 `未接收到 PDF 文件`（空列表）
  - 400 `没有有效的 PDF 文件`（过滤后为空）

> 注意：上传接口是 `async def`，内部 `await f.read()` 读取字节；解析在后台线程进行，立即返回 `task_id`。

### GET `/api/resume/parse/status/{task_id}`

轮询任务进度与实时结果。

- 路径参数：`task_id`。
- 返回（200）：
```json
{
  "total": 5,
  "done": 3,
  "finished": false,
  "results": [ /* 已完成的行，按完成顺序，非按上传顺序 */ ],
  "webhook": { "status": "idle", "message": "尚未同步到企微" }
}
```
- `results` 每行结构（字段顺序见 `CSV_FIELDS`）：
```json
{
  "时间": "2026-08-18 10:23:45",
  "不通过原因": "",
  "判定结果": "通过",
  "文件名": "张三.pdf",
  "姓名": "张三",
  "性别": "男",
  "年龄": "28",
  "年龄标记": "45岁以内",
  "手机号": "...",
  "邮箱": "...",
  "最高学历": "本科",
  "第一学历": "本科",
  "学历标记": "全日制本科及以上",
  "毕业院校": "...",
  "专业": "...",
  "毕业时间": "2020.06",
  "工作年限": "5年",
  "跳槽频率": "正常",
  "技能标签": "Python, SQL",
  "工作经历": "A公司-工程师-2018.03-2020.05; B公司-...",
  "解析状态": "成功"
}
```
- 错误：404 `任务不存在`。

> `webhook` 字段初始为 `{status: "idle", message: "尚未同步到企微"}`，调用 `/sync` 后变为 `syncing` → `ok`/`error`/`skipped`。

### POST `/api/resume/sync/{task_id}`

把已完成任务的结果推送到企微智能表格。

- 前置：任务必须 `finished=True` 且当前 `webhook.status` 非 `ok`/`syncing`。
- 处理：标记 `syncing` → 调 `wecom.push_rows_to_wecom(rows)` → 写回 `webhook`。
- 返回（200）：
```json
{ "status": "ok", "message": "已推送 N 条记录到企微智能表格" }
```
`status ∈ {"ok", "skipped", "error"}`：
  - `ok`：企微返回 `errcode == 0`
  - `skipped`：未配置 webhook URL / 无 schema / 无可推送记录
  - `error`：网络异常或企微返回非 0 错误码
- 错误（HTTP 409）：
  - `任务尚未完成`
  - `该任务已同步到企微`（status == ok）
  - `企微同步正在进行`（status == syncing）
- 错误（HTTP 404）：`任务不存在`

### GET `/api/resume/download/{task_id}`

下载本次任务的 CSV 结果。

- 前置：任务必须 `finished=True`。
- 返回：`text/csv; charset=utf-8`，BOM 为 `utf-8-sig`（Excel 双击不乱码）。
- 表头：`CSV_FIELDS = ["时间", "不通过原因", "判定结果", "文件名"] + resume_parser.FIELD_ORDER + ["解析状态"]`
- 文件名：`resume_parse_result_{task_id前8位}.csv`
- 错误（HTTP 404）：`任务不存在`
- 错误（HTTP 409）：`任务尚未完成`

---

## 4.3 面试评价 API

### GET `/api/interview/health`

健康检查 + 配置状态。

- 返回：
```json
{
  "ok": true,
  "configured": true,
  "model": "qwen3.8-max",
  "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode/v1",
  "keyHint": "sk-•••••abcd"
}
```
- `configured` 为 `bool(api_key)`，前端据此显示「面试 AI 已就绪 / 未配置」。

### GET `/api/interview/config`

读取 API 配置（脱敏）。

- 返回：同 `health` 但不带 `ok` 字段：
```json
{ "configured": true, "model": "...", "baseUrl": "...", "keyHint": "..." }
```

### POST `/api/interview/config`

保存 API 配置（写回 `.env`）。

- 请求（`application/json`）：
```json
{
  "apiKey": "sk-xxxxxx（≥10 字符）",
  "model": "gpt-5",
  "baseUrl": "https://api.openai.com/v1"
}
```
- 处理：`validate_config` → `save_config`（写 `.env` + 同步 `os.environ`）。
- 返回：
```json
{ "configured": true, "model": "gpt-5", "baseUrl": "...", "keyHint": "sk-••••abcd" }
```
- 错误（HTTP 400）：
  - `API Key 无效：长度至少需要 10 个字符`
  - `模型名称无效`
  - `API 地址不是有效 URL`

### POST `/api/interview/preview`

预览完整提示词（不调用模型）。

- 请求（`application/json`）：
```json
{
  "candidateName": "张三",
  "jobInfo": "岗位 JD 全文（必填）",
  "transcript": "面试转写全文（必填，≥80 字符）"
}
```
- 处理：`validate_input` → `preview_prompt`（含 `SYSTEM_PROMPT` + 用户提示词，但 `<evaluation_reference_examples>` 段被替换为占位文本）。
- 返回：
```json
{ "prompt": "完整提示词字符串" }
```
- 错误（HTTP 400）：`请补充：岗位招聘信息、面试转写记录` / `面试转写记录过短，至少需要 80 个字符...`

### POST `/api/interview/generate`

生成面试评价（调用模型）。

- 请求（`application/json`）：同 `/preview`。
- 处理：`generate_evaluation`：
  - 取 key / base_url / model → 创建 OpenAI 客户端
  - `chat.completions.create` + `response_format=json_schema(strict=True)` + `timeout=120`
  - 异常分级提示（timeout / api key 不匹配 / base_url 错误）
  - `normalize_evaluation` 标准化（5 维顺序、分数 1–5、综合分=round(均值)）
- 返回：
```json
{
  "result": {
    "candidate_name": "张三",
    "role_summary": "角色摘要",
    "overall_score": 4,
    "recommendation": "建议推进",
    "confidence": "高",
    "dimensions": [
      { "name": "专业能力", "score": 4, "assessment": "...", "evidence": ["..."], "information_gap": "..." },
      { "name": "稳定性", "score": 4, "assessment": "...", "evidence": ["..."], "information_gap": "..." },
      { "name": "匹配度", "score": 5, "assessment": "...", "evidence": ["..."], "information_gap": "..." },
      { "name": "思维能力", "score": 4, "assessment": "...", "evidence": ["..."], "information_gap": "..." },
      { "name": "经验", "score": 3, "assessment": "...", "evidence": ["..."], "information_gap": "..." }
    ],
    "strengths": ["..."],
    "risks": ["..."],
    "follow_up_questions": ["..."]
  },
  "model": "gpt-5",
  "requestId": "resp_xxx"
}
```
  - `recommendation` 枚举：`建议推进` / `有条件推进` / `暂缓决定` / `不建议推进`
  - `confidence` 枚举：`高` / `中` / `低`
  - `dimensions` 严格 5 项且顺序固定为 `专业能力→稳定性→匹配度→思维能力→经验`
  - `requestId` 取 `response.id`，可能为空字符串
- 错误（HTTP 400）：
  - 输入校验类（同 `/preview`）
  - `服务端未配置 DashScope API Key，请在 .env 中设置 ...`
  - `AI 请求超过 120 秒，请稍后重试`
  - `API Key 与当前 Base URL 不匹配，或已失效...`
  - `API 地址不正确，无法连接到目标模型服务...`
  - `AI 服务未返回可解析的评价内容`
  - `AI 返回内容不符合结构化格式，请重试`
  - `AI 返回的岗位胜任力维度不完整/名称不正确/评分不符合 5 分制，请重试`

---

## 4.4 典型调用时序

### 简历筛选全流程

```
1. POST /api/resume/parse        → { task_id, total }
2. 每秒 GET /api/resume/parse/status/{task_id}
   → { done, total, finished, results, webhook }
   → finished==true 后停止轮询
3.（可选）POST /api/resume/sync/{task_id}    → { status, message }
4.（可选）GET /api/resume/download/{task_id} → CSV 文件下载
```

### 面试评价全流程

```
0. GET /api/interview/health    → 检查 configured
   （未配置 → 调 GET/POST /api/interview/config 配置）
1.（可选）POST /api/interview/preview  → { prompt } 在弹窗里检查
2. POST /api/interview/generate  → { result, model, requestId }
```
