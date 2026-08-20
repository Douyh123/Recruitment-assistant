# 02 · 后端模块详解

后端由 5 个 Python 文件 + 1 个 JSON 配置组成。本章按「入口 → 业务 → 集成」顺序逐个拆解，给出**职责、关键函数签名与实现要点**。

| 文件 | 角色 | 行数级别 |
|------|------|----------|
| [app.py](#21-apppy--统一-web-后端) | 入口 / 路由 / 任务调度 | ~220 行 |
| [resume_parser.py](#22-resume_parserpy--简历解析与判定) | 简历 AI 提取 + 规则判定 + 归档 | ~340 行 |
| [interview_eval.py](#23-interview_evalpy--面试评价核心) | 面试 prompt + JSON Schema + 配置 | ~280 行 |
| [evaluation_samples.py](#24-evaluation_samplespy--内置评价样本) | 3 组正负评价样本数据 | ~100 行 |
| [wecom.py](#25-wecompy--企微智能表格推送) | 企微 Webhook 推送 | ~120 行 |
| [wecom_schema.json](#26-wecom_schemajson--企微字段映射) | 企微字段 ID → 字段定义 | 静态配置 |

---

## 2.1 `app.py` — 统一 Web 后端

**职责**：FastAPI 应用入口；挂载静态目录；维护简历解析任务态；暴露简历与面试两组 API；启动 Uvicorn。

**关键全局**：

| 名称 | 类型 | 作用 |
|------|------|------|
| `BASE_DIR` | `Path` | 项目根目录（`app.py` 所在目录的父），所有相对路径锚点 |
| `app` | `FastAPI` | 应用实例，`title="HR 招聘助手"` |
| `tasks` | `dict` | 内存任务表：`task_id → {total, done, finished, results, files, webhook?}` |
| `tasks_lock` | `threading.Lock` | 保护 `tasks` 的所有读写 |
| `MAX_WORKERS` | `int = 4` | 简历解析线程池上限 |
| `CSV_FIELDS` | `list[str]` | CSV 表头顺序：时间/不通过原因/判定结果/文件名 + `resume_parser.FIELD_ORDER` + 解析状态 |

**关键函数**：

### `_parse_one(name: str, data: bytes) -> dict`
解析单份 PDF 的内部函数。流程：
1. 初始化行字典（时间/不通过原因/判定结果/文件名）。
2. `try`：调用 `resume_parser.extract_pdf_from_bytes(name, data)` → 把字段按 `FIELD_ORDER` 填入，用 `_stringify` 转字符串；**跳槽频率由 `_calc_job_hopping` 重算覆盖 AI 输出**；`judge_resume()` 得到判定结果与原因。
3. `except`：字段置空，解析状态写 `失败: {exc}`，仍调 `judge_resume()`（解析失败 → 待审核）。
4. 返回一行字典。

### `_run_task(task_id: str) -> None`
后台线程入口。流程：
1. 加锁取出 `task["files"]`（`(name, bytes)` 列表）。
2. 用 `ThreadPoolExecutor(max_workers=MAX_WORKERS)` 提交所有 `_parse_one`，记录 `future → idx`。
3. `as_completed` 循环：每个 future 完成即写回 `results[idx]`，并调用 `resume_parser.archive_pdf_bytes(name, data, 判定结果 or "待审核")` 归档；更新 `done` 与「已完成结果列表」。
4. 全部完成后置 `finished=True` 与最终 `results`。

**路由**：见 [04-api-reference.md](./04-api-reference.md)。

**启动入口**：

```python
if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
```

> 注意：`uvicorn.run` 仅监听 `127.0.0.1`，外网不可访问；如需局域网调试改成 `host="0.0.0.0"`。

---

## 2.2 `resume_parser.py` — 简历解析与判定

**职责**：调用千问多模态 API 从 PDF 提取结构化简历字段；用代码规则计算跳槽频率；按学历/年龄/跳槽频率判定通过与否；按判定结果归档 PDF。同时保留命令行入口（`python resume_parser.py`）批量处理 `pdf/` 下所有 PDF。

**模块级常量**：

| 名称 | 作用 |
|------|------|
| `BASE_DIR` / `PDF_DIR` / `OUTPUT_FILE` | 项目根 / 命令行模式 PDF 输入目录 / 命令行模式 CSV 输出路径 |
| `DASHSCOPE_API_KEY` | 简历筛选主 Key（兼容读取旧变量 `QWEN_API_KEY`，但不回退 `OPENAI_API_KEY`） |
| `SYSTEM_PROMPT` | 简历提取的系统提示词，定义输出 JSON 字段与归一化规则 |
| `FIELD_ORDER` | 16 个字段输出顺序：姓名/性别/年龄/年龄标记/手机号/邮箱/最高学历/第一学历/学历标记/毕业院校/专业/毕业时间/工作年限/跳槽频率/技能标签/工作经历 |
| `RESULT_DIR_MAP` | 判定结果 → 归档文件夹：通过→Passed、不通过→Failed、待确认/待审核→PendingReview |

**关键函数**：

### `_resolve_dashscope_key() -> str`
简历模块只读取 `DASHSCOPE_API_KEY`，并保留 `QWEN_API_KEY` 作为旧名称兼容；不再回退到 `OPENAI_API_KEY`，也不再做跨模块环境变量同步。

### `_get_client() -> OpenAI`
延迟创建 OpenAI 客户端。若未配置 key 抛 `ValueError`（带操作指引）；模型与 Base URL 分别动态读取 `QWEN_MODEL` 和 `DASHSCOPE_BASE_URL`，保存后无需重启。

### `_parse_json_content(content: str) -> dict`
解析模型输出，兼容三种情况：
1. ```` ```json ... ``` ```` 代码块包裹 → 抽取中间。
2. 前后杂文 → 截取第一个 `{` 到最后一个 `}`。
3. `json.loads` + 校验为 `dict`。

### `_parse_year_month(value) -> tuple | None`
把 `2020.07` / `2020-07` / `2020/07` / `2020年7月` 解析为 `(年, 月)`；仅有 4 位年份时返回 `(年, 1)`；失败返回 `None`。

### `_is_intern(job: dict) -> bool`
判断工作段是否为实习：职位名含「实习」或「intern」（不区分大小写）。

### `_calc_job_hopping(jobs) -> str`
**跳槽频率核心规则**，覆盖 AI 输出：
1. 非 `list` → `正常`。
2. 排除实习段；`开始/结束` 解析为 `(年,月)`；`结束` 含「至今/present/now/当前」 → 用当前年月。
3. 按开始时间倒序取最近 3 段；正式工作不足 2 段 → `正常`。
4. 任职不足 24 个月的段数 ≥ 2 → `跳槽频繁`，否则 `正常`。

### `_stringify(value) -> str`
把提取值转字符串：
- `None` → `""`
- 列表且首元素是 `dict`（工作经历）→ `公司-职位-开始-结束` 用 `; ` 连接
- 普通列表 → 逗号连接
- 其他 → `str(value)`

### `judge_resume(row: dict) -> tuple`
**简历判定核心规则**，返回 `(判定结果, 不通过原因)`：

| 条件 | 结果 | 原因 |
|------|------|------|
| `解析状态` 非 `成功` 开头 | 待审核 | 解析失败，无法提取信息 |
| `学历标记 == 全日制本科及以上` 且 `年龄标记 != 超45岁` 且 年龄 ≤45 且 跳槽不频繁 | 通过 | "" |
| 学历达标但 年龄 >45 或 跳槽频繁 | 待确认 | 「年龄超过45岁」「跳槽频率高」（；连接） |
| `学历标记 == 低于全日制本科` | 不通过 | 第一学历低于全日制本科（非全日制/大专/高中） |
| 学历标记缺失/无法判断 | 待审核 | 学历信息缺失，需人工审核 |

### `archive_pdf_bytes(name: str, data: bytes, result: str) -> Path`
按 `RESULT_DIR_MAP` 把 PDF 字节写入 `Passed/Failed/PendingReview`，目录不存在才创建一次，同名文件覆盖。

### `extract_pdf_from_bytes(pdf_name: str, pdf_bytes: bytes) -> dict`
**Web 后端复用入口**（不落盘）：PDF base64 编码 → 构造 `data:application/pdf;base64,...` → 调 `qwen3.8-max` 多模态接口（`extra_body={"enable_thinking": False}`）→ `_parse_json_content` 解析返回。

### `extract_pdf(pdf_path: Path) -> dict`
读取单个 PDF 文件后委托给 `extract_pdf_from_bytes`。

### `main() -> int`
命令行入口：遍历 `PDF_DIR/*.pdf` → 逐份提取 → 写 `OUTPUT_FILE`（utf-8-sig，Excel 友好）→ `push_rows_to_wecom` 推送 → 打印统计。`PermissionError`（Excel 锁文件）有专门提示。

---

## 2.3 `interview_eval.py` — 面试评价核心

**职责**：构建面试评价 prompt；定义输出 JSON Schema；调用 OpenAI 兼容 API；标准化结果；管理 API 配置（读取/校验/写回 `.env`）。从 Node.js 版「面鉴」移植而来。

**模块级常量**：

| 名称 | 作用 |
|------|------|
| `BASE_DIR` / `ENV_FILE` | 项目根 / `.env` 路径 |
| `DIMENSION_NAMES` | `["专业能力", "稳定性", "匹配度", "思维能力", "经验"]` 固定五维 |
| `SYSTEM_PROMPT` | 评价系统提示词，11 条规则（事实/原话与判断分开、证据不足标信息不足、敏感属性回避等） |
| `EVALUATION_SCHEMA` | 强约束 JSON Schema（见下） |

**`EVALUATION_SCHEMA` 关键约束**：
- 顶层必填：`candidate_name` / `role_summary` / `overall_score`(1–5) / `recommendation`(枚举 4) / `confidence`(枚举 3) / `dimensions`(5 项) / `strengths`(1–5) / `risks`(1–5) / `follow_up_questions`(2–6)。
- `dimensions` 严格 5 项，`name` 必须命中 `DIMENSION_NAMES`，`score` 1–5 整数，`evidence` 1–3 条。
- `additionalProperties: False`，配合 `response_format=json_schema` + `strict=True`。

**关键函数**：

### `_clean(value: str = "") -> str`
去首尾空白 + 容错 `None`。

### `validate_input(data: dict)`
校验输入：`jobInfo` 与 `transcript` 必填非空；`transcript` 长度 < 80 字符抛错（避免无依据评价）。

### `build_user_prompt(data: dict) -> str`
构建用户提示词，结构：
```
请为以下候选人生成面试评价。
<evaluation_reference_examples>
  format_evaluation_samples() 注入的 3 组正负样本 + 比较原则
</evaluation_reference_examples>
<current_candidate_materials>
  <candidate_name>...</candidate_name>
  <job_information>...</job_information>
  <interview_transcript>...</interview_transcript>
</current_candidate_materials>
评估要求：固定五维顺序、评分标准、综合评分算法、证据引用、信息缺口标记、复试追问等
```
返回前会先调 `validate_input`。

### `preview_prompt(data: dict) -> str`
预览版提示词：完整 `SYSTEM_PROMPT + build_user_prompt`，但用正则把 `<evaluation_reference_examples>...</evaluation_reference_examples>` 替换为占位文本（避免泄露/过长）。

### `normalize_evaluation(result: dict) -> dict`
**结果标准化核心**：
1. 校验 `dimensions` 是长度 5 的列表。
2. 按 `DIMENSION_NAMES` 顺序重排（防止 AI 顺序乱）。
3. 校验 5 个 `score` 都是 1–5 整数。
4. `overall_score = round(sum(scores) / 5)`，**覆盖 AI 输出**，保证综合分与维度分一致。

### `_mask_key(key: str = "") -> str`
密钥脱敏：空 → `""`；< 9 字符 → `••••••••`；否则 `前3••••后4`。

### `_get_api_key_from_env() -> str` / `_get_base_url_from_env() -> str` / `_get_env_config() -> dict`
仅从 `OPENAI_API_KEY`、`OPENAI_MODEL`、`OPENAI_BASE_URL` 读取面试评价配置，不读取或修改简历模块变量。默认值：
- 模型：`OPENAI_MODEL` 或 `gpt-5`
- base_url：`OPENAI_BASE_URL` 或 `https://api.openai.com/v1`

### `public_config() -> dict`
返回 `{configured, model, baseUrl, keyHint}`，供前端展示状态（不暴露明文 key）。

### `validate_config(data: dict = None) -> dict`
校验前端提交的配置：`apiKey` ≥ 10 字符；`model` 非空且 ≤ 100 字符；`baseUrl` 必须以 `http(s)://` 开头。

### `save_config(data: dict) -> dict`
**写回 `.env`**：先 `validate_config` → 只更新本模块对应变量 → 保留另一模块与企微等其他配置 → 同步设置 `os.environ` 当前模块变量 → 返回 `{configured, model, baseUrl, keyHint}`。

### `generate_evaluation(data: dict) -> dict`
**生成评价主流程**：
1. 取 key / base_url / model，创建 `OpenAI` 客户端。
2. `chat.completions.create` with `response_format=json_schema(strict=True)` + `timeout=120`。
3. 异常分级处理：`timeout` / `incorrect api key` / `base_url` 相关各自给出可操作提示。
4. `normalize_evaluation(json.loads(content))` 标准化。
5. 返回 `{result, model, requestId}`（`requestId` 取 `response.id`，可能为空字符串）。

---

## 2.4 `evaluation_samples.py` — 内置评价样本

**职责**：保存 3 组一一对应的「正样本 / 负样本 / 比较原则」评价示例，仅服务端使用，**不通过页面表单提交**。

**数据**：`EVALUATION_SAMPLE_PAIRS`（3 项），每项字段：
- `id`：1/2/3
- `positive`：信息密度高、岗位关联强、事实支撑充分的好评
- `negative`：空泛标签、内容重复、无依据拔高、岗位名错配等的差评
- `lesson`：比较原则，告诉 AI 学习什么、避免什么

**关键函数**：

### `format_evaluation_samples() -> str`
把 3 组样本格式化为带 XML 风格标签的字符串，便于在 prompt 中注入：
```xml
<sample_pair id="1">
  <positive_sample>...</positive_sample>
  <negative_sample>...</negative_sample>
  <comparison_lesson>...</comparison_lesson>
</sample_pair>
...
```

样本主题覆盖：跨境投融资/并购 BP、HRBP（美的集团）、财经 BP（业财融合），用于演示「评价质量」而非作为候选人事实来源。

---

## 2.5 `wecom.py` — 企微智能表格推送

**职责**：读取 `wecom_schema.json`，按字段类型把解析行格式化为企微「接收外部数据」格式，POST 到 `WECOM_WEBHOOK_URL`。推送失败不影响主流程。

**模块级常量**：

| 名称 | 作用 |
|------|------|
| `BASE_DIR` / `SCHEMA_FILE` | 项目根 / `wecom_schema.json` 路径 |
| `WECOM_WEBHOOK_URL` | 启动时从 `.env` 读取的 Webhook 地址 |

**关键函数**：

### `load_schema() -> dict`
读取 `wecom_schema.json`：
- 文件不存在或损坏 → 返回 `{}`（不阻塞主流程）。
- 兼容两种结构：`{"schema": {...}}` 或直接 `{...}`；返回 `schema` 字段或整个 dict。

### `_to_number(value: str)`
从文本提取数字（支持 `28` / `28岁` / `2027.06`）：有 `.` 返回 `float`，否则 `int`；失败返回 `None`。

### `_format_value(field_def: dict, value) -> object`
按字段 `type` 格式化单元格值：

| type | 处理 |
|------|------|
| `text` / `phone` / `email` | 直接返回 `str(value).strip()` |
| `number` | `_to_number` |
| `date_time` | `yyyy-MM-dd HH:mm:ss` → 毫秒时间戳字符串 |
| `single_select` | `[{"text": ...}]`；「解析状态」含「失败」统一归为「失败」，避免杂乱选项 |
| `multiple_select` | 按逗号分隔后逐项 `{"text": ...}` |
| 其他 | `[{"text": ...}]` 兜底 |

无法格式化（空/None/解析失败）返回 `None`，调用方跳过该字段。

### `build_add_records(rows: list, schema: dict) -> list`
把行数据按 schema 转成 `add_records`：
1. 遍历每行，遍历 `schema` 中每个 `field_id → field_def`。
2. 用 `field_def.title` 反查行数据（标题 → 值）。
3. `_format_value` 格式化；为 `None` 跳过。
4. 至少有一个字段有效才加入 `records`。

### `push_rows_to_wecom(rows: list) -> tuple`
**推送主入口**，返回 `(status, message)`：
- `WECOM_WEBHOOK_URL` 未配置 → `("skipped", "未配置 ...")`
- `schema` 为空 → `("skipped", "未找到或无法读取 wecom_schema.json ...")`
- 无可推送记录 → `("skipped", "没有可推送的记录 ...")`
- `requests.post(json={schema, add_records}, timeout=15)`：
  - `errcode == 0` → `("ok", "已推送 N 条记录 ...")`
  - 其他 → `("error", "企微返回错误: ... (errcode=...)")`
- 网络/解析异常 → `("error", "企微推送请求失败: ...")`

`status ∈ {"ok", "skipped", "error"}`，调用方据此展示提示。

---

## 2.6 `wecom_schema.json` — 企微字段映射

**职责**：声明智能表格每个字段的 ID 与定义，供 `wecom.py` 把行数据按标题映射到字段。

**结构**：
```json
{
  "schema": {
    "<field_id>": {
      "title": "<列标题>",
      "type": "text|number|date_time|single_select|multiple_select|phone|email",
      "enum": ["..."]   // select 类型可选的合法值
    },
    ...
  },
  "add_records": [ ... ]   // 测试样例，运行时被代码生成的 records 覆盖
}
```

**字段映射摘要**（节选，完整见文件）：

| field_id | title | type |
|----------|-------|------|
| f0kpso | 时间 | date_time |
| f19RTb | 不通过原因 | text |
| fJat0j | 判定结果 | single_select |
| fSHjfK | 文件名 | text |
| fVQO5O | 姓名 | text |
| fWgiZ0 | 性别 | single_select（女/男）|
| fYBPWl | 年龄 | number |
| feCYyG | 手机号 | phone |
| fim4oC | 邮箱 | email |
| fkxPII | 最高学历 | single_select |
| fpIPP2 | 学历标记 | single_select |
| fuiXkC | 跳槽频率 | single_select（正常/跳槽频繁）|
| fvIgYk | 技能标签 | multiple_select（70+ 选项）|
| fztn6B | 解析状态 | single_select |

> 修改智能表格字段时，需同步更新此文件，否则推送会因字段 ID 不匹配而失败。
