/* ═══════════════════════════════════════════
   HR 招聘助手 — 统一前端逻辑
   ═══════════════════════════════════════════ */
(function() {
"use strict";

// ── 通用工具 ──
const esc = v => String(v ?? "").replace(/[&<>'"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;","\"":"&quot;"}[c]));
const $ = id => document.getElementById(id);
function toast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2200);
}

// ═══════════════════════════════════════════
//  导航切换
// ═══════════════════════════════════════════
document.querySelectorAll(".nav-tab").forEach(btn => {
  btn.addEventListener("click", () => {
    switchTab(btn.dataset.tab);
  });
});

const MODULE_CONFIG = {
  resume: {
    healthPath: "/api/resume/health",
    configPath: "/api/resume/config",
    label: "简历筛选",
    readyText: "简历 AI 已就绪",
    missingText: "简历 AI 未配置",
    savedToast: "简历筛选 API 设置已保存"
  },
  interview: {
    healthPath: "/api/interview/health",
    configPath: "/api/interview/config",
    label: "面试评价",
    readyText: "面试 AI 已就绪",
    missingText: "面试 AI 未配置",
    savedToast: "面试评价 API 设置已保存"
  }
};
let currentTab = "resume";
const CONFIG_UI = {
  resume: {
    dialog: "resumeSettingsDialog", form: "resumeSettingsForm", key: "resumeApiKey",
    model: "resumeModelName", baseUrl: "resumeBaseUrl", savedKey: "resumeSavedKey",
    keyHint: "resumeKeyHint", defaultModel: "resumeDefaultModelHint", defaultBaseUrl: "resumeDefaultBaseUrlHint",
    saveButton: "saveResumeSettings", toggleKey: "toggleResumeKey", close: "closeResumeSettings", cancel: "cancelResumeSettings"
  },
  interview: {
    dialog: "interviewSettingsDialog", form: "interviewSettingsForm", key: "interviewApiKey",
    model: "interviewModelName", baseUrl: "interviewBaseUrl", savedKey: "interviewSavedKey",
    keyHint: "interviewKeyHint", defaultModel: "interviewDefaultModelHint", defaultBaseUrl: "interviewDefaultBaseUrlHint",
    saveButton: "saveInterviewSettings", toggleKey: "toggleInterviewKey", close: "closeInterviewSettings", cancel: "cancelInterviewSettings"
  }
};

function switchTab(tab) {
  currentTab = tab;
  document.querySelectorAll(".nav-tab").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".tab-content").forEach(c => c.classList.toggle("active", c.id === "tab-" + tab));
  checkHealth(tab);
}

/* ═══════════════════════════════════════════
   简历筛选模块
   ═══════════════════════════════════════════ */
const RESUME_FIELDS = ["时间","文件名","姓名","性别","年龄","年龄标记","手机号","邮箱","最高学历","第一学历","学历标记","毕业院校","专业","毕业时间","工作年限","跳槽频率","技能标签","工作经历","不通过原因","判定结果","解析状态"];
const PAGE_SIZE = 20;
let selectedFiles = [], showAllFiles = false, taskId = null, pollTimer = null, startTime = null, clockTimer = null, currentResults = [], currentPage = 1;

const dz = $("drop-zone"), fi = $("file-input"), fl = $("file-list"), ft = $("file-toggle");
const pb = $("parse-btn"), db = $("download-btn"), sb = $("sync-btn");
const pa = $("progress-area"), pf = $("progress-fill"), pt = $("progress-text"), ptime = $("progress-time");
const sm = $("resume-status-msg"), tw = $("table-wrap"), tb = $("result-tbody");
const vf = $("verdict-filter"), si = $("search-input"), dd = $("detail-dialog");

dz.addEventListener("dragover", e => { e.preventDefault(); dz.classList.add("dragover"); });
dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
dz.addEventListener("drop", e => { e.preventDefault(); dz.classList.remove("dragover"); addFiles(e.dataTransfer.files); });
dz.addEventListener("click", () => fi.click());
fi.addEventListener("change", () => { addFiles(fi.files); fi.value = ""; });
ft.onclick = () => { showAllFiles = !showAllFiles; renderFiles(); };
vf.onchange = si.oninput = () => { currentPage = 1; renderResults(); };
$("dialog-close").onclick = () => dd.close();

function addFiles(files) {
  for (const f of files)
    if ((f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf")) && !selectedFiles.some(x => x.name === f.name))
      selectedFiles.push(f);
  renderFiles();
}

function renderFiles() {
  $("file-count").textContent = selectedFiles.length;
  fl.innerHTML = "";
  if (!selectedFiles.length) {
    fl.textContent = "尚未选择文件";
    ft.hidden = true;
    pb.disabled = true;
    return;
  }
  const files = showAllFiles ? selectedFiles : selectedFiles.slice(0, 5);
  files.forEach(f => {
    const i = selectedFiles.indexOf(f);
    const row = document.createElement("div");
    row.className = "file";
    row.innerHTML = `<span>${esc(f.name)} <em class="muted">${(f.size/1024).toFixed(0)} KB</em></span><button class="remove" data-i="${i}">×</button>`;
    fl.appendChild(row);
  });
  fl.querySelectorAll(".remove").forEach(b => b.onclick = e => {
    e.stopPropagation();
    selectedFiles.splice(+b.dataset.i, 1);
    renderFiles();
  });
  ft.hidden = selectedFiles.length <= 5;
  ft.textContent = showAllFiles ? "收起文件列表" : `展开全部 ${selectedFiles.length} 份文件`;
  pb.disabled = false;
}

function resetTask() {
  db.disabled = sb.disabled = true;
  sb.textContent = "同步到企微";
  taskId = null;
  currentResults = [];
  currentPage = 1;
  sm.textContent = "";
  tw.style.display = "none";
  pa.style.display = "flex";
  pf.style.width = "0%";
  pt.textContent = "上传中…";
  ptime.textContent = "已用 00:00";
  startTime = Date.now();
  clearInterval(clockTimer);
  clockTimer = setInterval(updateClock, 1000);
}

pb.onclick = async () => {
  if (!selectedFiles.length) return;
  pb.disabled = true;
  resetTask();
  const fd = new FormData();
  selectedFiles.forEach(f => fd.append("files", f));
  try {
    const r = await fetch("/api/resume/parse", { method: "POST", body: fd });
    const d = await r.json();
    if (!r.ok) throw Error(d.detail || "上传失败");
    taskId = d.task_id;
    pollTimer = setInterval(pollStatus, 1000);
  } catch(e) {
    clearInterval(clockTimer);
    pt.textContent = `上传失败：${e.message || e}`;
    pb.disabled = false;
  }
};

async function pollStatus() {
  try {
    const r = await fetch(`/api/resume/parse/status/${taskId}`);
    const d = await r.json();
    if (!r.ok) throw Error(d.detail || "查询失败");
    const p = d.total ? Math.round(d.done / d.total * 100) : 0;
    pf.style.width = `${p}%`;
    pt.textContent = `解析中 ${d.done}/${d.total}（${p}%）`;
    currentResults = d.results || [];
    renderResults();
    if (d.finished) finishTask(d);
  } catch(e) {
    clearInterval(pollTimer);
    clearInterval(clockTimer);
    pt.textContent = `解析状态获取失败：${e.message || e}`;
    pb.disabled = false;
  }
}

function fmt(s) {
  s = Math.max(0, Math.floor(s));
  return `${String(Math.floor(s/60)).padStart(2,"0")}:${String(s%60).padStart(2,"0")}`;
}

function finishTask(d) {
  clearInterval(pollTimer);
  clearInterval(clockTimer);
  pf.style.width = "100%";
  pt.textContent = `解析完成（共 ${d.total} 份）`;
  ptime.textContent = `总耗时 ${fmt((Date.now()-startTime)/1000)}`;
  sm.textContent = `归档已完成：通过 ${count("通过")} / 不通过 ${count("不通过")} / 待审核 ${count("待审核")}（Passed / Failed / PendingReview）`;
  db.disabled = sb.disabled = false;
  pb.disabled = false;
}

function updateClock() {
  if (startTime) ptime.textContent = `已用 ${fmt((Date.now()-startTime)/1000)}`;
}

function count(v) {
  if (v === "待审核") return currentResults.filter(r => ["待确认","待审核"].includes(r["判定结果"])).length;
  return currentResults.filter(r => r["判定结果"] === v).length;
}

function filtered() {
  const v = vf.value, q = si.value.trim().toLowerCase();
  return currentResults.filter(r =>
    (v === "all" || r["判定结果"] === v) &&
    (!q || [r["姓名"],r["文件名"],r["毕业院校"],r["专业"],r["技能标签"]].join(" ").toLowerCase().includes(q))
  );
}

function renderResults() {
  if (!currentResults.length) return;
  tw.style.display = "block";
  $("stat-all").textContent = currentResults.length;
  $("stat-pass").textContent = count("通过");
  $("stat-fail").textContent = count("不通过");
  $("stat-review").textContent = count("待审核");
  const rows = filtered();
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  currentPage = Math.min(currentPage, pages);
  const start = (currentPage - 1) * PAGE_SIZE;
  const shown = rows.slice(start, start + PAGE_SIZE);
  $("result-meta").textContent = `已完成 ${currentResults.length} 份；使用筛选与搜索快速定位候选人`;
  $("visible-count").textContent = `显示 ${rows.length} / ${currentResults.length} 份`;
  tb.innerHTML = shown.length ? shown.map(r => {
    const v = r["判定结果"] || "待审核";
    const vc = v === "通过" ? "success" : v === "不通过" ? "fail" : "pending";
    const ok = (r["解析状态"] || "").startsWith("成功");
    const i = currentResults.indexOf(r);
    return `<tr>
      <td class="candidate">${esc(r["姓名"]||"未识别")}<div class="muted">${esc(r["文件名"]||"")}</div></td>
      <td>${esc(r["第一学历"]||r["最高学历"]||"—")}<div class="muted">${esc(r["毕业院校"]||"—")}</div></td>
      <td>${esc(r["年龄"]||"—")}</td>
      <td>${esc(r["工作年限"]||"—")}</td>
      <td class="skills">${esc(r["技能标签"]||"—")}</td>
      <td><span class="tag ${vc}">${esc(v)}</span></td>
      <td><span class="tag ${ok?"success":"neutral"}">${ok?"成功":"异常"}</span></td>
      <td><button class="detail" data-i="${i}">详情</button></td>
    </tr>`;
  }).join("") : '<tr><td colspan="8" class="empty">没有符合当前筛选条件的简历</td></tr>';
  tb.querySelectorAll(".detail").forEach(b => b.onclick = () => showDetail(currentResults[+b.dataset.i]));
  renderPages(pages, rows.length, start);
}

function renderPages(total, n, start) {
  $("page-info").textContent = n ? `第 ${start+1}–${Math.min(start+PAGE_SIZE,n)} 项，共 ${n} 项` : "暂无匹配结果";
  const root = $("page-buttons");
  root.innerHTML = "";
  [...new Set([1,currentPage-1,currentPage,currentPage+1,total].filter(p => p>=1 && p<=total))].forEach(p => {
    const b = document.createElement("button");
    b.textContent = p;
    if (p === currentPage) b.classList.add("active");
    b.onclick = () => { currentPage = p; renderResults(); };
    root.appendChild(b);
  });
}

function showDetail(r) {
  $("dialog-title").textContent = `${r["姓名"] || "未识别"} — 详情`;
  const labels = RESUME_FIELDS.filter(f => f !== "工作经历");
  let html = labels.map(f => `<div><label>${f}</label><div class="val">${esc(r[f] ?? "—")}</div></div>`).join("");
  if (r["工作经历"]) {
    html += `<div class="full"><label>工作经历</label><div class="val">${esc(r["工作经历"]).replace(/;\s/g, "<br>")}</div></div>`;
  }
  $("detail-grid").innerHTML = html;
  dd.showModal();
}

db.onclick = () => { if (taskId) location.href = `/api/resume/download/${taskId}`; };
sb.onclick = async () => {
  if (!taskId) return;
  sb.disabled = true;
  sb.textContent = "同步中…";
  try {
    const r = await fetch(`/api/resume/sync/${taskId}`, { method: "POST" });
    const d = await r.json();
    if (!r.ok) throw Error(d.detail || "同步失败");
    sm.textContent += ` ｜ 企微推送：${d.status === "ok" ? "已完成" : d.message}`;
    if (d.status === "ok") { sb.textContent = "已同步到企微"; return; }
  } catch(e) {
    sm.textContent += ` ｜ 企微推送失败：${e.message || e}`;
  }
  sb.textContent = "同步到企微";
  sb.disabled = false;
};

/* ═══════════════════════════════════════════
   面试评价模块
   ═══════════════════════════════════════════ */
const evalForm = $("evaluationForm");
const evalFields = ["jobInfo", "transcript"];
const storageKey = "interview-lens-draft-v1";
let lastResult = null;
let candidateName = "";

const sampleData = {
  candidateName: "候选人 A",
  jobInfo: `岗位：B 端产品经理（3–5 年）\n核心职责：负责企业协作产品从需求洞察、方案设计到上线复盘的完整闭环；协调研发、设计和销售推进交付。\n关键要求：1）能通过数据和用户研究定义问题；2）有复杂项目跨团队推进经验；3）具备清晰的优先级判断；4）能够量化产品结果。\n加分项：SaaS 或企业服务经验。`,
  transcript: `面试官：请介绍一个你主导的复杂项目。\n候选人：去年负责审批流程改版。起因是客服每月收到约 400 个配置相关工单。我访谈了 12 家高频客户，也把工单按场景分类，发现 61% 集中在条件分支配置。\n面试官：你具体做了什么取舍？\n候选人：销售希望一次加入 8 类节点，但研发评估要两个季度。我用客户覆盖率、工单占比和开发成本做了排序，首期只做条件分支、抄送和模板复制。与销售有分歧时，我把被延期的客户名单逐一核对，确认首期仍覆盖 78% 的相关续费客户。\n面试官：结果如何？\n候选人：上线后六周，相关工单从每月约 400 个降到 230 个，配置成功率从 72% 到 86%。但使用新模板的客户比例只有 19%，低于 30% 目标。复盘发现入口较深，后来把入口前置并补了引导。\n面试官：你怎么推动跨团队？\n候选人：每周有项目会，我维护风险清单。一次后端接口延期，我先与研发确认最小可交付范围，再让设计调整交互，最终延后了三天。我没有直接管理这些同事。\n面试官：如果重来一次？\n候选人：我会更早验证模板功能的可发现性。当时更多关注配置成功率，对采用率的前置验证不足。\n面试官：你们的访谈对象如何选择？\n候选人：主要让客户成功推荐，都是使用比较深的客户。现在看样本可能偏重度用户，没有覆盖新客户。`
};

function getEvalData() {
  return { candidateName, ...Object.fromEntries(evalFields.map(id => [id, $(id).value.trim()])) };
}

function setEvalData(data) {
  evalFields.forEach(id => { if (data[id] != null) $(id).value = data[id]; });
  candidateName = data.candidateName || detectCandidateName(data.transcript || "");
  showCandidateName();
  updateCounts();
}

function saveDraft() { localStorage.setItem(storageKey, JSON.stringify(getEvalData())); }
function updateCounts() {
  $("jobCount").textContent = `${$("jobInfo").value.length} 字`;
  $("transcriptCount").textContent = `${$("transcript").value.length} 字`;
}

function detectCandidateName(text = "", filename = "") {
  const head = String(text).slice(0, 2500);
  const patterns = [
    /(?:候选人|应聘者|面试者)姓名\s*[：:]\s*([^\n\r，,；;|]{2,30})/i,
    /(?:^|\n)姓名\s*[：:]\s*([^\n\r，,；;|]{2,30})/i,
    /(?:候选人|应聘者)\s*[：:]\s*([\u4e00-\u9fa5]{2,4})(?=\s*(?:先生|女士|\n|\r))/
  ];
  for (const p of patterns) {
    const m = head.match(p);
    if (m) return m[1].trim().replace(/\s*(先生|女士)$/, "");
  }
  let base = String(filename).replace(/\.[^.]+$/, "").replace(/[（(【\[].*?[）)】\]]/g, " ");
  base = base.replace(/面试(转写|记录|纪要|录音|文本)?|候选人|应聘者|初试|复试|终试|招聘|访谈|JD|岗位/gi, " ").replace(/\d{4}[-_.年]\d{1,2}[-_.月]\d{1,2}日?/g, " ").replace(/[_—–-]+/g, " ").trim();
  const chinese = [...base.matchAll(/(?:^|\s)([\u4e00-\u9fa5]{2,4})(?=\s|$)/g)];
  if (chinese.length) return chinese.at(-1)[1];
  if (/^[A-Za-z][A-Za-z .'-]{1,39}$/.test(base)) return base;
  return "";
}

function showCandidateName() {
  $("candidateDetected").classList.toggle("hidden", !candidateName);
  $("detectedName").textContent = candidateName;
}

// 文件导入（DOCX/TXT/PDF）
async function readDocx(file) {
  if (!window.JSZip) throw new Error("Word 解析组件未加载");
  const zip = await window.JSZip.loadAsync(await file.arrayBuffer());
  const entry = zip.file("word/document.xml");
  if (!entry) throw new Error("这不是有效的 DOCX 文件");
  const xml = await entry.async("string");
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  return [...doc.getElementsByTagNameNS("*", "p")].map(p =>
    [...p.getElementsByTagNameNS("*", "t")].map(t => t.textContent).join("")
  ).join("\n");
}

async function readImportFile(file) {
  const ext = file.name.split(".").pop().toLowerCase();
  if (["txt","md","csv","json"].includes(ext)) return file.text();
  if (ext === "docx") return readDocx(file);
  if (ext === "pdf") {
    // 简单提示用户粘贴文本
    throw new Error("面试评价模块暂不支持直接导入 PDF，请将 PDF 内容复制粘贴到文本框");
  }
  throw new Error("暂不支持该文件格式，请使用 DOCX、TXT 或 Markdown");
}

async function importFile(file, zone) {
  if (!file) return;
  const target = zone.dataset.target;
  zone.classList.add("importing");
  try {
    const text = (await readImportFile(file)).trim();
    if (!text) throw new Error("文件中没有识别到可用文字");
    $(target).value = text;
    const chip = zone.querySelector(".file-chip");
    chip.textContent = `✓ 已导入 ${file.name} · ${text.length} 字`;
    chip.classList.remove("hidden");
    if (target === "transcript") {
      candidateName = detectCandidateName(text, file.name);
      showCandidateName();
      toast(candidateName ? `已识别候选人：${candidateName}` : "文件已导入，未明确识别到姓名");
    } else toast("岗位 JD 已导入");
    updateCounts(); saveDraft();
  } catch(e) { toast(e.message); }
  finally { zone.classList.remove("importing", "dragover"); }
}

function initFileDrops() {
  document.querySelectorAll(".file-drop").forEach(zone => {
    const input = zone.querySelector('input[type="file"]');
    zone.querySelector(".file-button").onclick = () => input.click();
    input.onchange = () => importFile(input.files[0], zone);
    ["dragenter","dragover"].forEach(t => zone.addEventListener(t, e => { e.preventDefault(); zone.classList.add("dragover"); }));
    ["dragleave","drop"].forEach(t => zone.addEventListener(t, e => { e.preventDefault(); zone.classList.remove("dragover"); }));
    zone.addEventListener("drop", e => importFile(e.dataTransfer.files[0], zone));
  });
}

async function evalApi(path, data) {
  const res = await fetch(path, { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(data) });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || body.error || "请求失败，请稍后重试");
  return body;
}

async function checkHealth(moduleKey) {
  const module = MODULE_CONFIG[moduleKey];
  const prefix = moduleKey === "resume" ? "resume" : "interview";
  const el = $(`${prefix}ApiStatus`);
  const modelEl = $(`${prefix}ApiModel`);
  if (!module || !el || !modelEl) return;
  try {
    const data = await fetch(module.healthPath).then(r => r.json());
    el.className = `status ${data.configured ? "ok" : "error"}`;
    el.innerHTML = `<span></span>${data.configured ? module.readyText : module.missingText}`;
    modelEl.className = `status ${data.configured ? "ok" : "error"}`;
    modelEl.innerHTML = `<span></span>模型：${esc(data.model || data.defaultModel || "未设置")}`;
  } catch {
    el.className = "status error";
    el.innerHTML = `<span></span>${module.label} 服务异常`;
    modelEl.className = "status error";
    modelEl.innerHTML = "<span></span>模型：读取失败";
  }
}

async function openSettings(moduleKey) {
  try {
    const module = MODULE_CONFIG[moduleKey];
    const ui = CONFIG_UI[moduleKey];
    const response = await fetch(module.configPath);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "无法读取配置");
    $(ui.model).value = data.model || data.defaultModel || "";
    $(ui.baseUrl).value = data.baseUrl || data.defaultBaseUrl || "";
    $(ui.model).placeholder = data.defaultModel || "";
    $(ui.baseUrl).placeholder = data.defaultBaseUrl || "";
    $(ui.defaultModel).textContent = data.defaultModel || "";
    $(ui.defaultBaseUrl).textContent = data.defaultBaseUrl || "";
    $(ui.key).value = "";
    $(ui.savedKey).classList.toggle("hidden", !data.configured);
    $(ui.keyHint).textContent = data.keyHint || "";
    $(ui.dialog).showModal();
  } catch(e) { toast("无法读取 API 设置：" + e.message); }
}

async function saveSettings(event, moduleKey) {
  event.preventDefault();
  const module = MODULE_CONFIG[moduleKey];
  const ui = CONFIG_UI[moduleKey];
  const button = $(ui.saveButton);
  button.disabled = true;
  try {
    await evalApi(module.configPath, {
      apiKey: $(ui.key).value,
      model: $(ui.model).value,
      baseUrl: $(ui.baseUrl).value
    });
    $(ui.dialog).close();
    toast(module.savedToast);
    await checkHealth(moduleKey);
  } catch(e) { toast(e.message); }
  finally { button.disabled = false; }
}

function setEvalLoading(loading) {
  $("emptyState").classList.toggle("hidden", loading || Boolean(lastResult));
  $("loadingState").classList.toggle("hidden", !loading);
  $("resultContent").classList.toggle("hidden", loading || !lastResult);
  $("generateBtn").disabled = loading;
  if (loading) {
    const msgs = ["分析五项岗位胜任力…","核对转写中的事实与原话…","计算 5 分制综合评分…","识别优势与风险待确认…"];
    let i = 0;
    $("loadingText").textContent = msgs[0];
    window.loadingTimer = setInterval(() => $("loadingText").textContent = msgs[++i % msgs.length], 1800);
  } else clearInterval(window.loadingTimer);
}

function dots(score) {
  return `<span class="score-dots">${[1,2,3,4,5].map(i => `<i class="${i<=score?'on':''}"></i>`).join("")}</span>`;
}

function listItems(items = []) {
  return `<ul>${items.map(x => `<li>${esc(x)}</li>`).join("")}</ul>`;
}

function plainText(r) {
  const dims = r.dimensions.map(d => `${d.name}（${d.score}/5）：${d.assessment}\n证据：${d.evidence.join("；")}\n信息缺口：${d.information_gap}`).join("\n\n");
  return `${r.candidate_name}｜${r.recommendation}｜综合 ${r.overall_score}/5｜置信度：${r.confidence}\n\n【可确认的优势】\n${r.strengths.join("\n")}\n\n【风险与待确认】\n${r.risks.join("\n")}\n\n【岗位胜任力】\n${dims}\n\n【复试追问】\n${r.follow_up_questions.join("\n")}`;
}

function renderEvalResult(payload) {
  lastResult = payload.result;
  const r = lastResult;
  $("resultContent").innerHTML = `
    <div class="result-top">
      <div><h2>${esc(r.candidate_name)}</h2><p class="role-summary">${esc(r.role_summary)}</p></div>
      <button class="secondary copy-btn" id="copyResult">复制全文</button>
    </div>
    <div class="decision">
      <div class="metric primary-metric"><label>建议结论</label><strong>${esc(r.recommendation)}</strong></div>
      <div class="metric"><label>五维综合评分</label><strong>${r.overall_score}<small>/5</small></strong></div>
      <div class="metric"><label>证据置信度</label><strong>${esc(r.confidence)}</strong></div>
    </div>
    <div class="section-title priority-title"><h3>上级重点查看</h3><span class="tag positive">核心结论</span></div>
    <div class="twocol priority-cards">
      <div class="list-card good"><h3><span>↑</span> 可确认的优势</h3>${listItems(r.strengths)}</div>
      <div class="list-card risk"><h3><span>!</span> 风险与待确认</h3>${listItems(r.risks)}</div>
    </div>
    <div class="section-title"><h3>岗位胜任力分析</h3><span class="tag positive">固定五维 · 5 分制</span></div>
    <div>${r.dimensions.map(d => `
      <article class="dimension">
        <div class="dimension-head"><strong>${esc(d.name)}</strong>
          <div class="score-view"><b>${d.score}<small>/5</small></b>${dots(d.score)}</div>
        </div>
        <div class="dimension-body">
          <p>${esc(d.assessment)}</p>
          ${d.evidence.map(e => `<div class="evidence">"${esc(e)}"</div>`).join("")}
          <div class="gap"><b>信息缺口：</b>${esc(d.information_gap)}</div>
        </div>
      </article>`).join("")}
    </div>
    <div class="section-title"><h3>建议复试追问</h3></div>
    <ol class="questions">${r.follow_up_questions.map(q => `<li>${esc(q)}</li>`).join("")}</ol>
    <div class="meta">由 ${esc(payload.model)} 生成 · 请人工核实后使用</div>`;
  $("copyResult").onclick = () => navigator.clipboard.writeText(plainText(r)).then(() => toast("评价全文已复制"));
  setEvalLoading(false);
  $("resultPanel").scrollIntoView({ behavior: "smooth", block: "start" });
}

async function generate() {
  if (!evalForm.reportValidity()) return;
  setEvalLoading(true);
  lastResult = null;
  $("promptDialog").close();
  try {
    renderEvalResult(await evalApi("/api/interview/generate", getEvalData()));
  } catch(e) {
    setEvalLoading(false);
    toast(e.message);
    $("emptyState").classList.remove("hidden");
  }
}

// 面试评价事件绑定
evalForm.addEventListener("submit", e => { e.preventDefault(); generate(); });
evalFields.forEach(id => $(id).addEventListener("input", () => { updateCounts(); saveDraft(); }));
$("transcript").addEventListener("change", () => {
  candidateName = detectCandidateName($("transcript").value);
  showCandidateName();
  saveDraft();
});
$("redetectName").onclick = () => {
  candidateName = detectCandidateName($("transcript").value);
  showCandidateName();
  toast(candidateName ? `识别到：${candidateName}` : "未在转写正文中识别到姓名");
};
$("loadSample").onclick = () => { setEvalData(sampleData); saveDraft(); toast("示例材料已载入"); };
$("previewBtn").onclick = async () => {
  if (!evalForm.reportValidity()) return;
  try {
    $("promptPreview").textContent = (await evalApi("/api/interview/preview", getEvalData())).prompt;
    $("promptDialog").showModal();
  } catch(e) { toast(e.message); }
};
$("closeDialog").onclick = () => $("promptDialog").close();
$("copyPrompt").onclick = () => navigator.clipboard.writeText($("promptPreview").textContent).then(() => toast("提示词已复制"));
$("dialogGenerate").onclick = generate;
$("resumeSettingsBtn").onclick = () => openSettings("resume");
$("interviewSettingsBtn").onclick = () => openSettings("interview");
$("resumeSettingsForm").addEventListener("submit", event => saveSettings(event, "resume"));
$("interviewSettingsForm").addEventListener("submit", event => saveSettings(event, "interview"));

function bindSettingsDialog(moduleKey) {
  const ui = CONFIG_UI[moduleKey];
  $(ui.close).onclick = () => $(ui.dialog).close();
  $(ui.cancel).onclick = () => $(ui.dialog).close();
  $(ui.toggleKey).onclick = () => {
    const input = $(ui.key);
  const show = input.type === "password";
  input.type = show ? "text" : "password";
    $(ui.toggleKey).textContent = show ? "隐藏" : "显示";
  };
}

bindSettingsDialog("resume");
bindSettingsDialog("interview");

// 初始化
try {
  const saved = JSON.parse(localStorage.getItem(storageKey));
  if (saved) setEvalData(saved);
} catch {}
initFileDrops();
updateCounts();
switchTab(currentTab);
checkHealth("resume");
checkHealth("interview");

})();
