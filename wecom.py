"""企微智能表格 webhook 推送模块。

读取 .env 中的 WECOM_WEBHOOK_URL 与 wecom_schema.json（字段ID -> 字段定义），
按企微「接收外部数据」示例格式（schema + add_records）把解析结果追加到智能表格。
"""

import json
import os
import re
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
SCHEMA_FILE = BASE_DIR / "wecom_schema.json"

load_dotenv(BASE_DIR / ".env")
WECOM_WEBHOOK_URL = os.getenv("WECOM_WEBHOOK_URL", "").strip()


def load_schema() -> dict:
    """读取 wecom_schema.json；文件不存在或损坏时返回空 dict。"""
    if not SCHEMA_FILE.exists():
        return {}
    try:
        data = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        # 企微示例数据会把字段定义嵌套在 schema 中；也兼容直接保存字段映射。
        schema = data.get("schema", data)
        return schema if isinstance(schema, dict) else {}
    except Exception:  # noqa: BLE001 - 配置损坏不阻塞主流程
        return {}


def _to_number(value: str):
    """从文本中提取数字（支持 28 / 28岁 / 2027.06）；失败返回 None。"""
    m = re.search(r"-?\d+(?:\.\d+)?", value)
    if not m:
        return None
    num = m.group()
    return float(num) if "." in num else int(num)


def _format_value(field_def: dict, value) -> object:
    """按字段类型格式化单元格值；无法格式化返回 None（调用方跳过该字段）。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    ftype = field_def.get("type", "text")
    if ftype in ("text", "phone", "email"):
        return text
    if ftype == "number":
        return _to_number(text)
    if ftype == "date_time":
        try:
            parsed = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
        return str(int(parsed.timestamp() * 1000))
    if ftype == "single_select":
        # 解析状态归一化：含"失败"统一为"失败"，避免为每个错误文本生成杂乱选项
        if field_def.get("title") == "解析状态" and "失败" in text:
            return [{"text": "失败"}]
        return [{"text": text}]
    if ftype == "multiple_select":
        items = [t.strip() for t in re.split(r"[,，]", text) if t.strip()]
        return [{"text": t} for t in items] or None
    # 其他类型统一按文本对象写入。
    return [{"text": text}]


def build_add_records(rows: list, schema: dict) -> list:
    """把行数据按 schema 转换成 add_records；空值/缺失/无法格式化的字段跳过。"""
    records = []
    for row in rows:
        values = {}
        for field_id, field_def in schema.items():
            if not isinstance(field_def, dict):
                continue
            title = field_def.get("title", "")
            if not title or title not in row:
                continue
            val = _format_value(field_def, row.get(title))
            if val is None:
                continue
            values[field_id] = val
        if values:
            records.append({"values": values})
    return records


def push_rows_to_wecom(rows: list) -> tuple:
    """把本次任务的全部解析结果推送到企微智能表格。

    返回 (status, message)，status ∈ {"ok", "skipped", "error"}。
    推送失败不影响主流程（调用方自行展示提示）。
    """
    if not WECOM_WEBHOOK_URL:
        return ("skipped", "未配置 WECOM_WEBHOOK_URL，跳过企微推送")
    schema = load_schema()
    if not schema:
        return ("skipped", "未找到或无法读取 wecom_schema.json，跳过企微推送")

    add_records = build_add_records(rows, schema)
    if not add_records:
        return ("skipped", "没有可推送的记录，跳过企微推送")

    payload = {"schema": schema, "add_records": add_records}
    try:
        resp = requests.post(WECOM_WEBHOOK_URL, json=payload, timeout=15)
        data = resp.json()
    except Exception as exc:  # noqa: BLE001 - 网络/解析异常统一降级为 error
        return ("error", f"企微推送请求失败: {exc}")

    if data.get("errcode") == 0:
        return ("ok", f"已推送 {len(add_records)} 条记录到企微智能表格")
    return ("error", f"企微返回错误: {data.get('errmsg', resp.text)} (errcode={data.get('errcode')})")
