"""HR 招聘助手 —— 统一 Web 应用。

集成两大功能：
  1. 简历筛选（批量上传 PDF → 千问多模态解析 → 规则判定 → CSV / 企微推送）
  2. 面试评价（岗位 JD + 面试转写 → AI 五维 5 分制评价 → 结构化报告）

启动：python app.py  （浏览器访问 http://127.0.0.1:8000）
"""

import csv
import io
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

import resume_parser
from wecom import push_rows_to_wecom
import interview_eval

BASE_DIR = Path(__file__).resolve().parent
app = FastAPI(title="HR 招聘助手")

# 静态文件
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

# ── 简历解析任务状态 ──
tasks: dict = {}
tasks_lock = threading.Lock()
MAX_WORKERS = 4

CSV_FIELDS = ["时间", "不通过原因", "判定结果", "文件名"] + resume_parser.FIELD_ORDER + ["解析状态"]


def _parse_one(name: str, data: bytes) -> dict:
    row = {
        "时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "不通过原因": "",
        "判定结果": "",
        "文件名": name,
    }
    try:
        info = resume_parser.extract_pdf_from_bytes(name, data)
        for field in resume_parser.FIELD_ORDER:
            row[field] = resume_parser._stringify(info.get(field))
        row["跳槽频率"] = resume_parser._calc_job_hopping(info.get("工作经历"))
        row["解析状态"] = "成功"
        result, reason = resume_parser.judge_resume(row)
        row["判定结果"], row["不通过原因"] = result, reason
    except Exception as exc:
        for field in resume_parser.FIELD_ORDER:
            row[field] = ""
        row["解析状态"] = f"失败: {exc}"
        result, reason = resume_parser.judge_resume(row)
        row["判定结果"], row["不通过原因"] = result, reason
    return row


def _run_task(task_id: str) -> None:
    with tasks_lock:
        task = tasks[task_id]
        files = task["files"]
    results = [None] * len(files)
    done = 0
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(_parse_one, name, data): i for i, (name, data) in enumerate(files)}
        for future in as_completed(futures):
            idx = futures[future]
            row = future.result()
            results[idx] = row
            try:
                name, data = files[idx]
                resume_parser.archive_pdf_bytes(name, data, row.get("判定结果") or "待审核")
            except Exception:
                pass
            done += 1
            with tasks_lock:
                tasks[task_id]["done"] = done
                tasks[task_id]["results"] = [r for r in results if r is not None]
    final_rows = [r for r in results if r is not None]
    with tasks_lock:
        tasks[task_id]["finished"] = True
        tasks[task_id]["results"] = final_rows


# ════════════════════════════════════════════
#  页面
# ════════════════════════════════════════════

@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return HTMLResponse((BASE_DIR / "templates" / "index.html").read_text(encoding="utf-8"))


# ════════════════════════════════════════════
#  简历筛选 API
# ════════════════════════════════════════════

@app.post("/api/resume/parse")
async def parse_resumes(files: list[UploadFile] = File(...)) -> dict:
    try:
        resume_parser.ensure_configured()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not files:
        raise HTTPException(status_code=400, detail="未接收到 PDF 文件")
    task_id = uuid.uuid4().hex
    file_list = []
    for f in files:
        if not f.filename or not f.filename.lower().endswith(".pdf"):
            continue
        file_list.append((f.filename, await f.read()))
    if not file_list:
        raise HTTPException(status_code=400, detail="没有有效的 PDF 文件")
    with tasks_lock:
        tasks[task_id] = {
            "total": len(file_list), "done": 0, "finished": False,
            "results": [], "files": file_list,
        }
    threading.Thread(target=_run_task, args=(task_id,), daemon=True).start()
    return {"task_id": task_id, "total": len(file_list)}


@app.get("/api/resume/parse/status/{task_id}")
def resume_status(task_id: str) -> dict:
    with tasks_lock:
        task = tasks.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {
        "total": task["total"], "done": task["done"], "finished": task["finished"],
        "results": task["results"],
        "webhook": task.get("webhook", {"status": "idle", "message": "尚未同步到企微"}),
    }


@app.get("/api/resume/health")
def resume_health() -> dict:
    cfg = resume_parser.public_config()
    return {"ok": True, **cfg}


@app.get("/api/resume/config")
def resume_get_config() -> dict:
    return resume_parser.public_config()


@app.post("/api/resume/config")
def resume_save_config(data: dict) -> dict:
    try:
        return resume_parser.save_config(data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/resume/sync/{task_id}")
def sync_wecom(task_id: str) -> dict:
    with tasks_lock:
        task = tasks.get(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="任务不存在")
        if not task["finished"]:
            raise HTTPException(status_code=409, detail="任务尚未完成")
        webhook = task.get("webhook", {})
        if webhook.get("status") == "ok":
            raise HTTPException(status_code=409, detail="该任务已同步到企微")
        if webhook.get("status") == "syncing":
            raise HTTPException(status_code=409, detail="企微同步正在进行")
        rows = list(task["results"])
        task["webhook"] = {"status": "syncing", "message": "正在同步到企微"}
    try:
        status, message = push_rows_to_wecom(rows)
    except Exception as exc:
        status, message = "error", f"企微同步失败: {exc}"
    with tasks_lock:
        task = tasks.get(task_id)
        if task is not None:
            task["webhook"] = {"status": status, "message": message}
    return {"status": status, "message": message}


@app.get("/api/resume/download/{task_id}")
def download_csv(task_id: str) -> Response:
    with tasks_lock:
        task = tasks.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if not task["finished"]:
        raise HTTPException(status_code=409, detail="任务尚未完成")
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(task["results"])
    data = buf.getvalue().encode("utf-8-sig")
    return Response(
        content=data, media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="resume_parse_result_{task_id[:8]}.csv"'},
    )


# ════════════════════════════════════════════
#  面试评价 API
# ════════════════════════════════════════════

@app.get("/api/interview/health")
def interview_health() -> dict:
    cfg = interview_eval.public_config()
    return {"ok": True, **cfg}


@app.get("/api/interview/config")
def interview_get_config() -> dict:
    return interview_eval.public_config()


@app.post("/api/interview/config")
def interview_save_config(data: dict) -> dict:
    try:
        return interview_eval.save_config(data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/interview/preview")
def interview_preview(data: dict) -> dict:
    try:
        return {"prompt": interview_eval.preview_prompt(data)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/interview/generate")
def interview_generate(data: dict) -> dict:
    try:
        return interview_eval.generate_evaluation(data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ════════════════════════════════════════════

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
