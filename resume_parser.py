"""批量解析 pdf/ 下所有简历 PDF（直接调用千问多模态 API），结果写入 CSV。

用法：
  python test_pdf.py

输出：
  output/pdf_ai提取结果.csv（utf-8-sig，含 PDF 绝对路径 + 提取字段 + 解析状态）
"""

import base64
import csv
import json
import re
import sys
import time
import os
from datetime import datetime
from pathlib import Path

from openai import OpenAI
from dotenv import load_dotenv
from wecom import push_rows_to_wecom
from config_store import (
    ENV_FILE,
    RESUME_DEFAULT_BASE_URL,
    RESUME_DEFAULT_MODEL,
    mask_key,
    update_env_file,
    validate_config_payload,
)
BASE_DIR = Path(__file__).resolve().parent
PDF_DIR = BASE_DIR / "pdf"
OUTPUT_FILE = BASE_DIR / "output" / "pdf_ai提取结果2.csv"

start_time = time.time()
load_dotenv(ENV_FILE)


def _get_resume_api_key() -> str:
    return (os.getenv("DASHSCOPE_API_KEY") or os.getenv("QWEN_API_KEY") or "").strip()


def _get_resume_model() -> str:
    return (os.getenv("QWEN_MODEL") or RESUME_DEFAULT_MODEL).strip() or RESUME_DEFAULT_MODEL


def _get_resume_base_url() -> str:
    return (os.getenv("DASHSCOPE_BASE_URL") or RESUME_DEFAULT_BASE_URL).strip().rstrip("/")


def _get_env_config() -> dict:
    api_key = _get_resume_api_key()
    return {
        "module": "resume",
        "moduleLabel": "简历筛选",
        "configured": bool(api_key),
        "model": _get_resume_model(),
        "baseUrl": _get_resume_base_url(),
        "keyHint": mask_key(api_key),
        "defaultModel": RESUME_DEFAULT_MODEL,
        "defaultBaseUrl": RESUME_DEFAULT_BASE_URL,
    }


def public_config() -> dict:
    return _get_env_config()


def save_config(data: dict) -> dict:
    data = dict(data or {})
    if not str(data.get("apiKey") or "").strip():
        data["apiKey"] = _get_resume_api_key()
    config = validate_config_payload(
        data,
        default_model=RESUME_DEFAULT_MODEL,
        default_base_url=RESUME_DEFAULT_BASE_URL,
    )
    update_env_file(
        {
            "DASHSCOPE_API_KEY": config["apiKey"],
            "QWEN_MODEL": config["model"],
            "DASHSCOPE_BASE_URL": config["baseUrl"],
        },
        ENV_FILE,
    )
    return public_config()


def ensure_configured() -> None:
    if not _get_resume_api_key():
        raise ValueError("当前模块未配置。请先在简历筛选页的“API 设置”中保存 DashScope 配置")


def _get_client() -> OpenAI:
    """延迟创建 OpenAI 客户端，避免启动时因未配置密钥直接崩溃。"""
    api_key = _get_resume_api_key()
    if not api_key:
        raise ValueError(
            "当前模块未配置 DashScope API Key，请在简历筛选页的「API 设置」中填写，"
            "或在 .env 中设置 DASHSCOPE_API_KEY。"
        )
    return OpenAI(
        api_key=api_key,
        base_url=_get_resume_base_url(),
    )


SYSTEM_PROMPT = """你是一名简历信息提取助手。输入为 PDF 格式的简历文件（可能多页、含扫描件或复杂排版），请逐页阅读、综合全部页面后，按语义理解提取信息。

仅输出纯 JSON，不要任何其他文字或代码块标记：
{"姓名":"","性别":"","年龄":null,"年龄标记":"","手机号":"","邮箱":"","最高学历":"","第一学历":"","学历标记":"","毕业院校":"","专业":"","毕业时间":"","工作年限":"","跳槽频率":"","技能标签":"","工作经历":[{"公司":"","职位":"","开始":"YYYY.MM","结束":"YYYY.MM或至今"}]}

规则：
1. 学校类词（就读/毕业院校/学校/大学/学院）统一为"毕业院校"；学历归一化为 高中/大专/本科/硕士研究生/博士研究生，出现"非全日制/在职/函授/自考/成教/夜大"则保留前缀（如"非全日制本科"）；第一学历=最初全日制学历（通常本科或大专）
2. 毕业时间=最高学历毕业年月 YYYY.MM，未毕业/在读则输出预计毕业时间
3. 工作经历按时间倒序排列，实习经历保留且职位注明"实习"字样
4. 年龄/工作年限输出数字（如 28、3年），如果没有年龄和工作年限，则必须按照第一学历的毕业时间推算（毕业时间最早的那一个），计算公式：年龄 = 今年 - 毕业年 + 学历系数（本22/专21）
工龄 = 今年 - 毕业年；技能标签逗号分隔；无信息填 null，不编造；英文名照实输出。
5. 跳槽频率：仅统计正式工作经历（排除实习），取最近 3 段，若其中 ≥2 段任职不足 2 年则输出"跳槽频繁"，否则输出"正常"；正式工作不足 2 段时输出"正常"；应届生统一标记正常。
6. 学历标记：第一学历为 高中/大专/非全日制本科 → 输出"低于全日制本科"；为 本科/全日制本科/统招本科/硕士研究生/博士研究生 → 输出"全日制本科及以上"；无法判断输出 null
7. 年龄标记：年龄 ≤45 → 输出"45岁以内"；年龄 >45 → 输出"超45岁"；年龄未知输出 null"""


def _extract_usage_value(source, *keys):
    if source is None:
        return None
    for key in keys:
        if isinstance(source, dict):
            if key in source:
                return source.get(key)
        elif hasattr(source, key):
            value = getattr(source, key)
            if value is not None:
                return value
    return None


def _print_usage(label: str, response) -> None:
    usage = getattr(response, "usage", None)
    if usage is None:
        return
    prompt_details = getattr(usage, "prompt_tokens_details", None) or getattr(usage, "input_tokens_details", None)
    cache_hit = _extract_usage_value(prompt_details, "cached_tokens", "cache_read_tokens")
    batch_file = _extract_usage_value(prompt_details, "batch_tokens")
    input_tokens = _extract_usage_value(usage, "prompt_tokens", "input_tokens")
    output_tokens = _extract_usage_value(usage, "completion_tokens", "output_tokens")
    total_tokens = _extract_usage_value(usage, "total_tokens")
    print(
        f"[Token Usage] {label} | input={input_tokens} | input_cache_hit={cache_hit} | input_batch_file={batch_file} | output={output_tokens} | total={total_tokens}"
    )


def _parse_json_content(content: str) -> dict:
    """解析模型输出，兼容 ```json ... ``` 包裹和前后杂文。"""
    text = content.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.S)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("模型输出不是 JSON 对象")
    return data


def _parse_year_month(value):
    """把 2020.07 / 2020-07 / 2020/07 / 2020年7月 解析为 (年, 月)；失败返回 None。"""
    if value is None:
        return None
    text = str(value).strip()
    m = re.search(r"(\d{4})[.年/-](\d{1,2})", text)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    m = re.search(r"(\d{4})", text)
    if m:
        return (int(m.group(1)), 1)
    return None


def _current_year_month() -> tuple:
    now = datetime.now()
    return (now.year, now.month)


def _is_intern(job: dict) -> bool:
    """判断工作段是否为实习（职位含 实习/intern）。"""
    title = str(job.get("职位") or "")
    return ("实习" in title) or ("intern" in title.lower())


def _calc_job_hopping(jobs) -> str:
    """按规则计算跳槽频率：最近 3 段正式工作（排除实习）中 ≥2 段任职 <2 年 -> 跳槽频繁。
    返回 "跳槽频繁" / "正常"。
    """
    if not isinstance(jobs, list):
        return "正常"

    parsed = []
    for job in jobs:
        if not isinstance(job, dict) or _is_intern(job):
            continue  # 排除实习段
        start = _parse_year_month(job.get("开始"))
        end_raw = job.get("结束")
        if end_raw and str(end_raw).strip().lower() in ("至今", "present", "now", "当前"):
            end = _current_year_month()
        else:
            end = _parse_year_month(end_raw)
        if start and end:
            parsed.append((start, end))

    # 按开始时间倒序取最近 3 段
    parsed.sort(key=lambda x: x[0], reverse=True)
    recent = parsed[:3]
    if len(recent) < 2:
        return "正常"  # 正式工作不足 2 段，无法判定频繁

    min_months = 24
    short_count = sum(
        1
        for start, end in recent
        if (end[0] - start[0]) * 12 + (end[1] - start[1]) < min_months
    )
    return "跳槽频繁" if short_count >= 2 else "正常"


def _job_duration(start_value, end_value) -> str:
    """计算一段工作经历的持续时间，按完整月份展示。"""
    start = _parse_year_month(start_value)
    if end_value and str(end_value).strip().lower() in ("至今", "present", "now", "当前"):
        end = _current_year_month()
    else:
        end = _parse_year_month(end_value)
    if not start or not end:
        return ""

    months = (end[0] - start[0]) * 12 + end[1] - start[1]
    if months < 0:
        return ""
    years, remaining_months = divmod(months, 12)
    if years and remaining_months:
        return f"{years}年{remaining_months}个月"
    if years:
        return f"{years}年"
    return f"{remaining_months}个月"


def _stringify(value) -> str:
    """提取值转字符串：dict 列表（工作经历）用 '-' 连字段、'; ' 分隔；普通列表用逗号。"""
    if value is None:
        return ""
    if isinstance(value, list):
        if value and isinstance(value[0], dict):
            items = []
            for job in value:
                item = "-".join(str(job.get(k, "") or "") for k in ("公司", "职位", "开始", "结束"))
                duration = _job_duration(job.get("开始"), job.get("结束"))
                items.append(f"{item}（{duration}）" if duration else item)
            return "; ".join(items)
        return ", ".join(str(v) for v in value)
    return str(value)


# 判定结果 -> 归档文件夹（英文）
RESULT_DIR_MAP = {
    "通过": "Passed",
    "不通过": "Failed",
    "待确认": "PendingReview",
    "待审核": "PendingReview",
}


def judge_resume(row: dict) -> tuple:
    """按学历、年龄和跳槽频率判定简历是否通过。

    返回 (判定结果, 不通过原因)：
      - 解析失败 -> 待审核
      - 学历标记 == 全日制本科及以上且年龄不超 45 岁、跳槽不频繁 -> 通过
      - 学历达标但年龄超 45 岁或跳槽频繁 -> 待确认
      - 学历标记 == 低于全日制本科 -> 不通过
      - 学历标记缺失/无法判断 -> 待审核
    """
    status = str(row.get("解析状态") or "")
    if not status.startswith("成功"):
        return ("待审核", "解析失败，无法提取信息")
    mark = str(row.get("学历标记") or "").strip()
    if mark == "全日制本科及以上":
        reasons = []
        age_mark = str(row.get("年龄标记") or "").strip()
        age_text = str(row.get("年龄") or "").strip()
        age_match = re.search(r"\d+", age_text)
        if age_mark == "超45岁" or (age_match and int(age_match.group()) > 45):
            reasons.append("年龄超过45岁")
        if "频繁" in str(row.get("跳槽频率") or ""):
            reasons.append("跳槽频率高")
        if reasons:
            return ("待确认", "；".join(reasons) + "，需人工确认")
        return ("通过", "")
    if mark == "低于全日制本科":
        return ("不通过", "第一学历低于全日制本科（非全日制/大专/高中）")
    return ("待审核", "学历信息缺失，需人工审核")


def archive_pdf_bytes(name: str, data: bytes, result: str) -> Path:
    """按判定结果归档 PDF 到 Passed/Failed/PendingReview。

    目录不存在才创建一次（exist_ok=True，已存在则跳过）；同名文件覆盖。
    """
    folder = RESULT_DIR_MAP.get(result, "PendingReview")
    target = BASE_DIR / folder
    target.mkdir(parents=True, exist_ok=True)
    dest = target / name
    dest.write_bytes(data)
    return dest


def extract_pdf_from_bytes(pdf_name: str, pdf_bytes: bytes) -> dict:
    """从 PDF 字节数据调用千问多模态 API 提取，返回字段字典（供 Web 后端复用，不落盘）。"""
    pdf_base64 = base64.b64encode(pdf_bytes).decode("utf-8")

    completion = _get_client().chat.completions.create(
        model=_get_resume_model(),
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "file",
                        "file": {
                            "file_data": f"data:application/pdf;base64,{pdf_base64}",
                            "filename": pdf_name,
                        },
                    },
                    {"type": "text", "text": SYSTEM_PROMPT},
                ],
            }
        ],
        extra_body={"enable_thinking": False},
    )
    _print_usage("resume_parser", completion)
    content = completion.choices[0].message.content
    if not content:
        raise RuntimeError("模型返回内容为空")
    return _parse_json_content(content)


def extract_pdf(pdf_path: Path) -> dict:
    """读取单个 PDF 并调用千问多模态 API 提取，返回字段字典。"""
    with open(pdf_path, "rb") as f:
        return extract_pdf_from_bytes(pdf_path.name, f.read())


FIELD_ORDER = [
    "姓名", "性别", "年龄", "年龄标记", "手机号", "邮箱",
    "最高学历", "第一学历", "学历标记", "毕业院校", "专业",
    "毕业时间", "工作年限", "跳槽频率", "技能标签", "工作经历",
]


def main() -> int:
    pdf_files = sorted(PDF_DIR.glob("*.pdf"))
    if not pdf_files:
        print(f"[提示] {PDF_DIR} 下没有找到 PDF 文件。")
        return 1

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    print(f"共发现 {len(pdf_files)} 个 PDF，开始提取...\n")

    headers = ["时间", "不通过原因", "判定结果", "PDF路径"] + FIELD_ORDER + ["解析状态"]
    rows = []

    for idx, pdf_path in enumerate(pdf_files, start=1):
        start = time.time()
        print(f"[{idx}/{len(pdf_files)}] 提取: {pdf_path.name} ...")
        row = {
            "时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "不通过原因": "",
            "判定结果": "",
            "PDF路径": str(pdf_path.resolve()),
        }
        try:
            pdf_bytes = pdf_path.read_bytes()
            data = extract_pdf_from_bytes(pdf_path.name, pdf_bytes)
            for field in FIELD_ORDER:
                row[field] = _stringify(data.get(field))
            # 跳槽频率由代码按规则精确计算，覆盖 AI 判断
            row["跳槽频率"] = _calc_job_hopping(data.get("工作经历"))
            row["解析状态"] = "成功"
            result, reason = judge_resume(row)
            row["判定结果"], row["不通过原因"] = result, reason
            archive_pdf_bytes(pdf_path.name, pdf_bytes, result)
            print(
                f"    ✓ 完成 ({time.time() - start:.1f}s) "
                f"姓名={row['姓名'] or '-'} 判定={result}"
            )
        except Exception as exc:  # noqa: BLE001 - 单份失败不影响整体
            for field in FIELD_ORDER:
                row[field] = ""
            row["解析状态"] = f"失败: {exc}"
            result, reason = judge_resume(row)
            row["判定结果"], row["不通过原因"] = result, reason
            print(f"    ✗ 失败 ({time.time() - start:.1f}s): {exc}")
        rows.append(row)

    # 写入 CSV（utf-8-sig 保证 Excel 打开不乱码）
    try:
        with open(OUTPUT_FILE, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=headers, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
    except PermissionError:
        print(
            f"\n[错误] 无法写入 {OUTPUT_FILE}\n"
            "      该文件可能正被 Excel 打开（Windows 文件锁）。\n"
            "      请关闭 Excel 中打开的“pdf_ai提取结果.csv”后重新运行。"
        )
        return 1

    # 企微智能表格推送（只推解析成功的行，未配置时自动跳过）
    try:
        wstatus, wmsg = push_rows_to_wecom(rows)
    except Exception as exc:  # noqa: BLE001 - 保留失败状态，允许用户重试
        wstatus, wmsg = "error", f"企微同步失败: {exc}"
    print(f"\n企微推送: [{wstatus}] {wmsg}")

    total = time.time() - start_time
    ok = sum(1 for r in rows if r["解析状态"] == "成功")
    passed = sum(1 for r in rows if r["判定结果"] == "通过")
    failed = sum(1 for r in rows if r["判定结果"] == "不通过")
    pending = sum(1 for r in rows if r["判定结果"] == "待审核")
    print(f"\n处理完成: 成功 {ok} 个, 失败 {len(rows) - ok} 个, 总耗时 {total:.1f}s")
    print(f"归档: 通过 {passed} / 不通过 {failed} / 待审核 {pending}（Passed/Failed/PendingReview）")
    print(f"结果文件: {OUTPUT_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
