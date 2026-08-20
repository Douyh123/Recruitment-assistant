import os
import re
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"

RESUME_DEFAULT_MODEL = "qwen3.8-max"
RESUME_DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
INTERVIEW_DEFAULT_MODEL = "gpt-5"
INTERVIEW_DEFAULT_BASE_URL = "https://api.openai.com/v1"

_ENV_ASSIGNMENT_RE = re.compile(r"^(\s*(?:export\s+)?)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")


def mask_key(key: str = "") -> str:
    if not key:
        return ""
    return "********" if len(key) < 9 else f"{key[:3]}****{key[-4:]}"


def validate_config_payload(
    data: dict | None,
    *,
    default_model: str,
    default_base_url: str,
) -> dict:
    payload = data or {}
    api_key = str(payload.get("apiKey") or "").strip()
    model = str(payload.get("model") or default_model).strip()
    base_url = str(payload.get("baseUrl") or default_base_url).strip().rstrip("/")
    if len(api_key) < 10:
        raise ValueError("API Key 无效：长度至少需要 10 个字符")
    if not model or len(model) > 100:
        raise ValueError("模型名称无效")
    if not re.match(r"^https?://", base_url):
        raise ValueError("API 地址不是有效 URL")
    return {"apiKey": api_key, "model": model, "baseUrl": base_url}


def update_env_file(updates: dict[str, str], env_file: Path | None = None) -> None:
    target = env_file or ENV_FILE
    existing_text = target.read_text(encoding="utf-8") if target.exists() else ""
    newline = "\r\n" if "\r\n" in existing_text else "\n"
    lines = existing_text.splitlines()
    remaining = set(updates)
    rendered: list[str] = []

    for line in lines:
        match = _ENV_ASSIGNMENT_RE.match(line)
        if not match:
            rendered.append(line)
            continue
        prefix, key, _ = match.groups()
        if key not in updates:
            rendered.append(line)
            continue
        if key in remaining:
            rendered.append(f"{prefix or ''}{key}={_quote_env_value(updates[key])}")
            remaining.remove(key)

    for key, value in updates.items():
        if key not in remaining:
            continue
        rendered.append(f"{key}={_quote_env_value(value)}")

    if rendered:
        target.write_text(newline.join(rendered) + newline, encoding="utf-8")
    else:
        target.write_text("", encoding="utf-8")

    for key, value in updates.items():
        os.environ[key] = value


def _quote_env_value(value: str) -> str:
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'
