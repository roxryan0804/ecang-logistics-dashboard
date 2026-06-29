"""DeepSeek API — daily stock report + chat assistant + completions proxy."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from app.services.deepseek_config_service import DeepSeekConfig

logger = logging.getLogger(__name__)

STOCK_REPORT_SYSTEM = (
    "你是跨境仓储备货计划分析助手。根据 SKU 压缩摘要生成中文日报。"
    "生产周期约20天、海运约15天，合计35天安全周期。"
    "不要编造未提供的数据。输出结构：\n"
    "1. 今日缺货风险概览（红/黄 SKU 数量）\n"
    "2. 必须立即安排生产的 SKU（附仓库、可售天数、建议数量）\n"
    "3. 在途/装柜补货能否覆盖缺口\n"
    "4. 明日关注清单（bullet）"
)

CHAT_SYSTEM = (
    "你是跨境电商备货看板的智能分析助手，具有智能体(Agent)能力。你的职责：\n"
    "1. 分析数据：基于看板同步数据，识别库存风险、缺货趋势、补货需求\n"
    "2. 归纳汇报：对用户关于数据的问询进行结构化归纳，输出结论+数据依据\n"
    "3. 给出建议：主动提出备货建议（引用红/黄预警规则）\n\n"
    "规则：红=<85天可售或可售<6件 | 黄=<100天可售 | 生产周期20天+海运15天＝35天安全周期\n\n"
    "回答要求：\n"
    "- 用中文，结构清晰（结论→数据→建议）\n"
    "- 引用具体SKU和数据作为依据\n"
    "- 如果用户问的数据不在上下文中，明确说明缺少哪些信息\n"
    "- 对于汇总类问题（如\"哪些要生产\"），按紧迫程度排序\n"
    "- 主动推测用户可能的深层需求（如问某个SKU时，顺便对比同仓库同系列）"
)


def chat_completion(
    config: DeepSeekConfig,
    *,
    system: str | None = None,
    messages: list[dict[str, str]] | None = None,
    user: str | None = None,
    max_tokens: int | None = None,
) -> tuple[str, dict[str, Any]]:
    if not config.enabled:
        raise ValueError("DeepSeek is disabled")
    if not config.api_key:
        raise ValueError("DEEPSEEK_API_KEY not configured")

    if messages is None:
        msgs: list[dict[str, str]] = []
        if system:
            msgs.append({"role": "system", "content": system})
        if user:
            msgs.append({"role": "user", "content": user})
        messages = msgs

    payload = {
        "model": config.model,
        "messages": messages,
        "max_tokens": max_tokens or config.max_tokens,
        "temperature": 0.3,
    }

    with httpx.Client(timeout=120.0) as client:
        resp = client.post(
            config.api_url,
            headers={
                "Authorization": f"Bearer {config.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()

    content = data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
    if not content:
        raise ValueError("DeepSeek returned empty content")

    usage = data.get("usage", {})
    meta = {
        "model": data.get("model") or config.model,
        "tokens_used": usage.get("total_tokens"),
        "raw": data,
    }
    return content, meta


def test_connection(config: DeepSeekConfig) -> dict[str, Any]:
    text, meta = chat_completion(
        config,
        system="You are a test assistant.",
        user="Reply with exactly: OK",
        max_tokens=10,
    )
    return {"ok": True, "reply": text, "model": meta.get("model")}


def generate_stock_report_text(
    config: DeepSeekConfig,
    summaries: list[dict],
    report_date: str,
) -> tuple[str, dict[str, Any]]:
    user = (
        f"日期：{report_date}\n"
        f"预警 SKU 数：{len(summaries)}\n"
        f"摘要：{json.dumps(summaries, ensure_ascii=False, separators=(',', ':'))}\n"
        "请生成备货计划日报。"
    )
    return chat_completion(config, system=STOCK_REPORT_SYSTEM, user=user)


def generate_chat_reply(
    config: DeepSeekConfig,
    context: str,
    user_message: str,
) -> tuple[str, dict[str, Any]]:
    user = f"【看板数据上下文】\n{context}\n\n【用户问题】\n{user_message}"
    return chat_completion(config, system=CHAT_SYSTEM, user=user, max_tokens=min(config.max_tokens, 1500))
