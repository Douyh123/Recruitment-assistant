"""面试评价模块 —— 从面鉴 (Node.js) 移植到 Python。
包含系统提示词、输入校验、JSON Schema、API 调用、结果标准化与配置管理。"""

import json
import os
import re
from pathlib import Path

from openai import OpenAI
from dotenv import load_dotenv
from evaluation_samples import format_evaluation_samples
from config_store import (
    ENV_FILE,
    INTERVIEW_DEFAULT_BASE_URL,
    INTERVIEW_DEFAULT_MODEL,
    mask_key,
    update_env_file,
    validate_config_payload,
)

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(ENV_FILE)

DIMENSION_NAMES = ["专业能力", "稳定性", "匹配度", "思维能力", "经验"]

SYSTEM_PROMPT = """你是一名严谨、克制的企业招聘面试评估助手。你的任务是辅助面试官整理评价，而不是替代招聘决策。

必须遵守：
1. 只使用用户提供的岗位信息与面试转写判断当前候选人，不得虚构候选人的经历、能力或原话。
2. 将"事实/原话"与"判断"分开。关键判断必须附带可在转写中定位的简短证据。
3. 证据不足时明确写"信息不足"，并给出后续追问；"面试未涉及"不等于候选人"不具备"。
4. 内置正负样本只用于学习评价方法和表达风格，绝不能把样本人物的经历、公司、数字或判断迁移到当前候选人身上。
5. 学习正样本的岗位关联性、信息密度、事实支撑和优劣势平衡；避免负样本的空泛标签、内容重复、无依据拔高、将未提及推断为能力不足，以及岗位名称或事实错配。
6. 评价只能围绕与岗位相关的胜任力。忽略性别、年龄、婚育、民族、籍贯、健康、宗教等敏感属性及其代理信息。
7. 推荐结论必须与各维度证据一致；如证据相互矛盾，应如实陈述不确定性。
8. 使用专业、直接、可供招聘团队复核的中文，避免没有事实支撑的"表现良好""能力突出""实战扎实""风险认知全面"等套话。
9. 岗位胜任力固定从专业能力、稳定性、匹配度、思维能力、经验五个维度评估，不得增加、删除或改名。
10. 所有评分均为 1–5 的整数，只能依据岗位 JD 和本次面试转写；证据不足时不得凭印象打高分或低分。
11. 输出必须严格匹配给定 JSON Schema。"""


def _clean(value: str = "") -> str:
    return str(value or "").strip()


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


def validate_input(data: dict):
    fields = [("transcript", "面试转写记录")]
    missing = [label for key, label in fields if not _clean(data.get(key))]
    if missing:
        raise ValueError(f"请补充：{'、'.join(missing)}")
    if len(_clean(data.get("transcript"))) < 80:
        raise ValueError("面试转写记录过短，至少需要 80 个字符才能形成有依据的评价")


def build_user_prompt(data: dict) -> str:
    validate_input(data)
    candidate = _clean(data.get("candidateName")) or "未命名候选人"
    return f"""请为以下候选人生成面试评价。

<evaluation_reference_examples>
以下是三组一一对应的评价正负样本及比较原则。它们只定义评价质量标准，不是当前候选人的事实来源。

{format_evaluation_samples()}
</evaluation_reference_examples>

<current_candidate_materials>
<candidate_name>
{candidate}
</candidate_name>

<job_information>
{_clean(data.get('jobInfo')) or "未提供岗位招聘信息；请仅依据面试材料评价，并明确标注无法判断的岗位匹配信息。"}
</job_information>

<interview_transcript>
{_clean(data.get('transcript'))}
</interview_transcript>
</current_candidate_materials>

评估要求：
- 固定按以下顺序输出五个维度：专业能力、稳定性、匹配度、思维能力、经验。
- 专业能力：评价岗位所需专业知识、方法、工具和业务深度。
- 稳定性：仅依据履历连续性、离职动机、岗位选择逻辑及明确任职意愿；不得使用年龄、婚育等敏感信息。材料未涉及时应标记信息不足，不得武断扣分。
- 匹配度：对照岗位职责、必须条件、加分项和工作场景，评价当前适配程度。
- 思维能力：评价问题拆解、逻辑分析、判断取舍、复盘和学习能力。
- 经验：评价相关经历年限、项目完整度、场景复杂度、职责范围和结果产出。
- 评分标准：5 分为证据充分且高度匹配；4 分为整体匹配；3 分为部分匹配或证据有限；2 分为存在明显缺口；1 分为关键要求严重不匹配。
- 综合评分 = 五个维度分数的算术平均值，四舍五入为 1–5 的整数，不得与维度评分矛盾。
- 每项判断引用 1–3 条简短、可核查的转写证据；不要伪造时间戳。
- 对证据缺失或回答含糊的部分标记"信息不足"，不得直接判定候选人不具备相关能力。
- 总结优势、风险/待确认点，并生成可直接执行的复试追问。
- 优势与风险必须是信息密度最高的部分，分别给出具体事实和岗位影响，便于管理者快速决策。
- 推荐仅代表基于本次材料的面试建议，最终决定必须由人类面试官作出。"""


EVALUATION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["candidate_name", "role_summary", "overall_score", "recommendation", "confidence", "dimensions", "strengths", "risks", "follow_up_questions"],
    "properties": {
        "candidate_name": {"type": "string"},
        "role_summary": {"type": "string"},
        "overall_score": {"type": "integer", "minimum": 1, "maximum": 5},
        "recommendation": {"type": "string", "enum": ["建议推进", "有条件推进", "暂缓决定", "不建议推进"]},
        "confidence": {"type": "string", "enum": ["高", "中", "低"]},
        "dimensions": {
            "type": "array",
            "minItems": 5,
            "maxItems": 5,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "score", "assessment", "evidence", "information_gap"],
                "properties": {
                    "name": {"type": "string", "enum": DIMENSION_NAMES},
                    "score": {"type": "integer", "minimum": 1, "maximum": 5},
                    "assessment": {"type": "string"},
                    "evidence": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "string"}},
                    "information_gap": {"type": "string"},
                },
            },
        },
        "strengths": {"type": "array", "minItems": 1, "maxItems": 5, "items": {"type": "string"}},
        "risks": {"type": "array", "minItems": 1, "maxItems": 5, "items": {"type": "string"}},
        "follow_up_questions": {"type": "array", "minItems": 2, "maxItems": 6, "items": {"type": "string"}},
    },
}


def preview_prompt(data: dict) -> str:
    full = f"{SYSTEM_PROMPT}\n\n--- 用户输入 ---\n\n{build_user_prompt(data)}"
    return re.sub(
        r"<evaluation_reference_examples>[\s\S]*?</evaluation_reference_examples>",
        "<evaluation_reference_examples>\n[已内置 3 组正负样本，仅在服务端调用时注入]\n</evaluation_reference_examples>",
        full,
    )


# ── 结果标准化 ──

def normalize_evaluation(result: dict) -> dict:
    dims = result.get("dimensions")
    if not isinstance(dims, list) or len(dims) != len(DIMENSION_NAMES):
        raise ValueError("AI 返回的岗位胜任力维度不完整，请重试")
    by_name = {d["name"]: d for d in dims}
    if len(by_name) != len(DIMENSION_NAMES) or any(name not in by_name for name in DIMENSION_NAMES):
        raise ValueError("AI 返回的岗位胜任力维度名称不正确，请重试")
    result["dimensions"] = [by_name[name] for name in DIMENSION_NAMES]
    scores = [int(d["score"]) for d in result["dimensions"]]
    if any(not isinstance(s, int) or s < 1 or s > 5 for s in scores):
        raise ValueError("AI 返回的维度评分不符合 5 分制，请重试")
    result["overall_score"] = round(sum(scores) / len(scores))
    return result


# ── 配置管理 ──

def _mask_key(key: str = "") -> str:
    return mask_key(key)


def _get_api_key_from_env() -> str:
    return (os.getenv("OPENAI_API_KEY") or "").strip()


def _get_base_url_from_env() -> str:
    return (os.getenv("OPENAI_BASE_URL") or INTERVIEW_DEFAULT_BASE_URL).strip().rstrip("/")


def _get_model_from_env() -> str:
    return (os.getenv("OPENAI_MODEL") or INTERVIEW_DEFAULT_MODEL).strip() or INTERVIEW_DEFAULT_MODEL


def _get_env_config() -> dict:
    api_key = _get_api_key_from_env()
    return {
        "module": "interview",
        "moduleLabel": "面试评价",
        "configured": bool(api_key),
        "model": _get_model_from_env(),
        "baseUrl": _get_base_url_from_env(),
        "keyHint": _mask_key(api_key),
        "defaultModel": INTERVIEW_DEFAULT_MODEL,
        "defaultBaseUrl": INTERVIEW_DEFAULT_BASE_URL,
    }


def public_config() -> dict:
    return _get_env_config()


def validate_config(data: dict = None) -> dict:
    return validate_config_payload(
        data,
        default_model=INTERVIEW_DEFAULT_MODEL,
        default_base_url=INTERVIEW_DEFAULT_BASE_URL,
    )


def save_config(data: dict) -> dict:
    data = dict(data or {})
    if not str(data.get("apiKey") or "").strip():
        data["apiKey"] = _get_api_key_from_env()
    config = validate_config(data)
    update_env_file(
        {
            "OPENAI_API_KEY": config["apiKey"],
            "OPENAI_MODEL": config["model"],
            "OPENAI_BASE_URL": config["baseUrl"],
        },
        ENV_FILE,
    )
    return public_config()


# ── API 调用 ──

def generate_evaluation(data: dict) -> dict:
    api_key = _get_api_key_from_env()
    if not api_key:
        raise ValueError("当前模块未配置 OpenAI API Key，请先在面试评价页的「API 设置」中填写。")
    base_url = _get_base_url_from_env()
    model = _get_model_from_env()

    client = OpenAI(api_key=api_key, base_url=base_url)
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(data)},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "interview_evaluation",
                    "strict": True,
                    "schema": EVALUATION_SCHEMA,
                },
            },
            extra_body={"enable_thinking": False},
            timeout=120,
        )
        _print_usage("interview_eval", response)
    except Exception as exc:
        error_text = str(exc).lower()
        if "timeout" in error_text:
            raise ValueError("AI 请求超过 120 秒，请稍后重试")
        if "incorrect api key" in error_text or "api key" in error_text and "invalid" in error_text:
            raise ValueError(
                "API Key 与当前 Base URL 不匹配，或已失效。请检查："
                "1) 该 key 是否属于当前服务商；2) OPENAI_BASE_URL 是否对应真实提供商；3) key 是否已过期。"
            )
        if "base_url" in error_text or "endpoint" in error_text or "url" in error_text:
            raise ValueError("API 地址不正确，无法连接到目标模型服务，请检查 OPENAI_BASE_URL")
        raise ValueError(str(exc))

    output_text = response.choices[0].message.content
    if not output_text:
        raise ValueError("AI 服务未返回可解析的评价内容")
    try:
        result = normalize_evaluation(json.loads(output_text))
    except (json.JSONDecodeError, ValueError):
        raise ValueError("AI 返回内容不符合结构化格式，请重试")

    return {"result": result, "model": model, "requestId": getattr(response, "id", "")}
