# 03 · 前端模块详解

前端是**单页面 + 双 Tab + 零框架**的实现，由 4 个静态文件构成：

| 文件 | 角色 | 大小级别 |
|------|------|----------|
| [templates/index.html](#31-templatesindexhtml--页面骨架) | 页面骨架 + 4 个 `<dialog>` | ~208 行 |
| [static/app.js](#32-staticappjs--统一前端逻辑) | 全部交互逻辑（IIFE 单例） | ~527 行 |
| [static/styles.css](#33-staticstylescss--统一样式) | 主题色 + 布局 + 组件样式 | 较大 |
| [static/jszip.min.js](#34-staticjszipminjs--第三方库) | 浏览器端 DOCX 解压 | 第三方压缩版 |

挂载方式：`app.py` 把 `static/` 目录挂到 `/static` 路径，`/` 路由直接读 `templates/index.html` 返回 `HTMLResponse`。

---

## 3.1 `templates/index.html` — 页面骨架

**职责**：声明 DOM 结构；通过 `<script src>` 引入 `jszip.min.js` 与 `app.js`；不含任何业务逻辑。

**顶层结构**：

```
<body>
  背景氛围（.ambient × 2，纯装饰）

  <header class="topbar">
    品牌 + 双 Tab 导航（data-tab="resume" | "interview"）
    + 简历筛选页、面试评价页各自的 AI 状态、当前模型和独立「API 设置」按钮
  </header>

  <main id="tab-resume" class="tab-content active">      ← 简历筛选
    .section-header / .upload-card（drop-zone + 队列）
    / .actions-row（解析/下载/同步按钮）/ .progress / .results-card（表格 + 分页）
  </main>

  <main id="tab-interview" class="tab-content">          ← 面试评价
    .hero（主张）/ .workspace
      ├─ .input-panel（表单：岗位 JD + 转写 + 候选人识别 + 内置样本提示 + 隐私提示）
      └─ .result-panel（empty / loading / result 三态）
  </main>

  <footer>提示 AI 内容仅供参考</footer>

  4 个 <dialog> 弹窗：
    ├─ #detail-dialog     简历详情
    ├─ #promptDialog      面试提示词预览
    ├─ #resumeSettingsDialog    简历 API 设置（密钥/模型/Base URL）
    ├─ #interviewSettingsDialog 面试 API 设置（密钥/模型/Base URL）
    └─ （toast 在末尾，非 dialog）

  <script src="/static/jszip.min.js"></script>
  <script src="/static/app.js"></script>
</body>
```

**关键 DOM 约定**（与 `app.js` 配合）：
- Tab 切换靠 `.nav-tab[data-tab]` ↔ `#tab-{tab}` 的 `active` class。
- 上传拖拽区 `#drop-zone` 与隐藏 `<input id="file-input" accept=".pdf" multiple>`。
- 面试表单 `#evaluationForm` 包含 `#jobInfo`、`#transcript` 两个必填 textarea。
- 面试结果面板三态：`#emptyState` / `#loadingState` / `#resultContent`，靠 `hidden` class 切换。
- 4 个弹窗都用原生 `<dialog>` + `showModal()` / `close()`。

---

## 3.2 `static/app.js` — 统一前端逻辑

**职责**：单文件 IIFE 包裹全部逻辑，分通用工具、导航、简历模块、面试模块四段。

**整体结构**：
```js
(function() {
  "use strict";
  // ── 通用工具 ──
  const esc = v => ...;          // XSS 转义
  const $ = id => ...;           // document.getElementById 简写
  function toast(msg) { ... }   // 顶部提示

  // ── 导航切换 ──
  document.querySelectorAll(".nav-tab").forEach(...)

  /* ── 简历筛选模块 ── */
  const RESUME_FIELDS = [...];  // 详情弹窗展示字段顺序
  const PAGE_SIZE = 20;
  let selectedFiles, taskId, pollTimer, currentResults, currentPage, ...;
  // 拖拽 / 上传 / 轮询 / 渲染 / 分页 / 详情弹窗 / 下载 / 同步 ...

  /* ── 面试评价模块 ── */
  const evalForm = ...;
  const storageKey = "interview-lens-draft-v1";  // localStorage 草稿
  let lastResult, candidateName;
  // 草稿读写 / 候选人识别 / 文件导入 / API 设置 / 提示词预览 / 生成评价 / 结果渲染 ...

  // ── 初始化 ──
  try { 恢复 localStorage 草稿 } catch {}
  initFileDrops();
  updateCounts();
  checkHealth();
})();
```

### 通用工具
- `esc(v)`：转义 `& < > ' "` 五个字符，所有用户输入插 HTML 前都会过这一层。
- `$(id)`：`document.getElementById` 简写。
- `toast(msg)`：写 `#toast` 文本、加 `show` class、2.2 秒后移除。

### 导航切换
给每个 `.nav-tab` 绑定 click：清掉所有 tab 的 `active`，给当前加 `active`；同步切 `.tab-content` 的 `active`，对应 `#tab-{data-tab}`。

### 简历筛选模块关键点

**模块级状态**：
```js
let selectedFiles = [];      // 待解析 File 列表
let showAllFiles = false;    // 队列是否展开全部
let taskId = null;           // 当前任务 ID
let pollTimer = null;        // 轮询定时器
let startTime = null;        // 计时起点
let clockTimer = null;        // 已用时长定时器
let currentResults = [];     // 当前结果行
let currentPage = 1;         // 当前页码
```

**关键函数**：

| 函数 | 作用 |
|------|------|
| `addFiles(files)` | 过滤 PDF + 同名去重 + push 到 `selectedFiles`，再 `renderFiles()` |
| `renderFiles()` | 渲染队列：默认只显示前 5 份，超出用「展开全部」按钮；每行带 `×` 移除按钮；同时同步「开始解析」按钮 `disabled` |
| `resetTask()` | 重置按钮 / 进度 / 计时，准备新一轮任务 |
| `pollStatus()` | 每秒 `GET /api/resume/parse/status/{id}` → 更新进度条、`currentResults`、表格；`finished` 即 `finishTask` |
| `fmt(s)` | 秒数 → `MM:SS` |
| `finishTask(d)` | 停定时器、进度 100%、显示归档统计、启用下载/同步按钮 |
| `count(v)` | 统计结果中某判定结果数量；「待审核」同时含「待确认」 |
| `filtered()` | 按下拉筛选 + 搜索词过滤（匹配姓名/文件名/院校/专业/技能） |
| `renderResults()` | 渲染统计卡、表格、分页；表格行内联「详情」按钮 |
| `renderPages(total, n, start)` | 智能分页：只显示 `[1, currentPage-1, currentPage, currentPage+1, total]` 去重后的合法页码 |
| `showDetail(r)` | 把单行所有字段渲染进 `#detail-dialog`；工作经历用 `<br>` 折行 |

**事件绑定**：拖拽（dragover/dragleave/drop）/ 文件选择 / 展开切换 / 筛选搜索 / 详情关闭 / 下载 / 同步。

下载直接 `location.href = /api/resume/download/{id}` 触发浏览器下载；同步按钮调 `POST /api/resume/sync/{id}`，按返回 `status` 更新文案。

### 面试评价模块关键点

**模块级状态**：
```js
const evalFields = ["jobInfo", "transcript"];
const storageKey = "interview-lens-draft-v1";
let lastResult = null;       // 上次评价结果（用于 loading 切换）
let candidateName = "";     // 识别出的候选人名
const sampleData = { ... };  // 「载入示例」按钮的演示数据（B 端产品经理面试）
```

**关键函数**：

| 函数 | 作用 |
|------|------|
| `getEvalData()` | 收集 `{candidateName, jobInfo, transcript}` |
| `setEvalData(data)` | 回填表单 + 重识别候选人名 + 更新字数 |
| `saveDraft()` / 恢复草稿 | `localStorage` 读写草稿，刷新不丢 |
| `updateCounts()` | 更新两处「N 字」计数 |
| `detectCandidateName(text, filename)` | **候选人识别**：先试 3 个正则（「候选人姓名：X」「姓名：X」「候选人：X 先生/女士」），失败再从文件名清洗后取末尾 2–4 字中文 / 英文名 |
| `showCandidateName()` | 切换识别提示框显示与按钮文案 |
| `readDocx(file)` | 用 JSZip 解压 DOCX → 取 `word/document.xml` → `DOMParser` 解析 → 拼接所有 `<w:p>` 内 `<w:t>` 文本 |
| `readImportFile(file)` | 按扩展名分发：txt/md/csv/json 直接 `file.text()`；docx 调 `readDocx`；pdf 抛错（不支持）；其他抛错 |
| `importFile(file, zone)` | 导入文件到对应 textarea：读文本 → 写值 → 文件 chip 提示 → 转写则触发姓名识别 → toast + 存草稿 |
| `initFileDrops()` | 给每个 `.file-drop` 绑定按钮点击 / 文件选择 / dragenter / dragover / dragleave / drop |
| `evalApi(path, data)` | 通用 POST JSON 调用，统一抛错（`detail` 或 `error` 或兜底文案） |
| `checkHealth()` | `GET /api/interview/health` → 更新顶部状态指示器；未配置时自动弹设置 |
| `openSettings()` | 读配置 → 填表单（密钥留空）→ 显示已保存 key 的脱敏提示 → `showModal` |
| `saveSettings(event)` | 提交 `POST /api/interview/config` → 关弹窗 + 标记已忽略 + toast + 重新 `checkHealth` |
| `setEvalLoading(loading)` | 切 empty/loading/result 三态；loading 时定时轮播加载文案（4 条） |
| `dots(score)` | 渲染 5 个圆点评分图标，命中 `on` class |
| `listItems(items)` | `<ul><li>` 列表渲染（已转义） |
| `plainText(r)` | 把结果对象转成可复制的纯文本（含五维度、优势、风险、追问） |
| `renderEvalResult(payload)` | 渲染完整结果卡片：顶部姓名+摘要、决策卡（结论/综合分/置信度）、优势与风险双栏、五维度评分卡、复试追问、模型来源提示；并绑定「复制全文」 |
| `generate()` | 表单校验 → `setEvalLoading(true)` → 调 `POST /api/interview/generate` → `renderEvalResult`；失败 toast |

**事件绑定**：表单 submit / 字数 input / 转写 change（重识别姓名）/ 重新识别按钮 / 载入示例 / 预览提示词 / 关弹窗 / 复制提示词 / 弹窗内生成 / 打开设置 / 保存设置 / 关闭设置 / 切换密钥显隐。

### 初始化

```js
try {
  const saved = JSON.parse(localStorage.getItem(storageKey));
  if (saved) setEvalData(saved);
} catch {}
initFileDrops();
updateCounts();
checkHealth();
```

启动即恢复草稿、初始化拖拽、更新字数、检查面试 AI 配置状态。

---

## 3.3 `static/styles.css` — 统一样式

**职责**：定义主题色变量、整体布局、各组件样式与状态色，全文件无逻辑。

**主题色（`:root`）**：
- 文字 `--ink: #18211d`，弱化 `--muted: #68736d`
- 纸面 `--paper: #f4f1e9`，卡片 `--card: #fffefa`，线 `--line: #dcd9cf`
- 主绿 `--green: #184c3a` / `--green2: #28745a` / `--teal: #0c7166` / `--deep: #075249`
- 强调 `--lime: #d8ef93` / `--orange: #da6c36`
- 判定色：`--pass: #16795e`（通过）/ `--fail: #bd473d`（不通过）/ `--review: #a46d17`（待审核）
- 阴影 `--shadow` / `--shadow-sm`

**字体**：`"Microsoft YaHei UI", "PingFang SC", "Noto Sans SC", system-ui, sans-serif`，品牌名用 `serif`。

**布局核心**：
- `.topbar` 顶部 flex 导航，最大宽度 1480px。
- `.tab-content` 默认隐藏，`.active` 才显示。
- `.resume-app` / `.interview-app` 各自的卡片化布局。
- `.workspace` 两栏（input-panel + result-panel）。
- `.ambient` 两个模糊圆形装饰，`position: fixed`、`z-index: -1`。

**组件样式**：drop-zone、queue、btn（primary/secondary/plain）、progress、tag（success/fail/pending/neutral）、stat 卡、pagination、dialog、loader、score-dots、dimension、evidence、toast 等。

> 修改 UI 视觉时主要改本文件；交互逻辑改 `app.js`。

---

## 3.4 `static/jszip.min.js` — 第三方库

**职责**：浏览器端解压 ZIP 格式，仅用于 `app.js` 的 `readDocx()` 解析 DOCX（DOCX 本质是含 `word/document.xml` 的 ZIP）。

**使用方式**：
```js
const zip = await window.JSZip.loadAsync(await file.arrayBuffer());
const entry = zip.file("word/document.xml");
const xml = await entry.async("string");
// 后续用 DOMParser 解析 XML 取 <w:p>/<w:t> 文本
```

**引入方式**：`index.html` 末尾 `<script src="/static/jszip.min.js">`，挂载到 `window.JSZip`。是项目唯一的前端第三方依赖。

> 不需要在本 Wiki 中维护其 API；如需查阅完整文档，参见 JSZip 官方站点。
