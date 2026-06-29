"""DeepSeek configuration — .env defaults + database overrides from web UI."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import AppSetting

DEEPSEEK_SETTING_KEY = "deepseek"


@dataclass
class DeepSeekConfig:
    api_key: str
    api_url: str
    model: str
    max_tokens: int
    enabled: bool
    source: str = "env"


def mask_api_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "****"
    return f"{key[:4]}****{key[-4:]}"


def _from_settings(settings: Settings) -> DeepSeekConfig:
    return DeepSeekConfig(
        api_key=settings.deepseek_api_key,
        api_url=settings.deepseek_api_url,
        model=settings.deepseek_model,
        max_tokens=settings.deepseek_max_tokens,
        enabled=settings.deepseek_enabled,
        source="env",
    )


def get_deepseek_config(db: Session | None = None) -> DeepSeekConfig:
    base = _from_settings(get_settings())
    if db is None:
        return base

    row = db.get(AppSetting, DEEPSEEK_SETTING_KEY)
    if not row or not row.value:
        return base

    data = row.value
    return DeepSeekConfig(
        api_key=data.get("api_key") or base.api_key,
        api_url=data.get("api_url") or base.api_url,
        model=data.get("model") or base.model,
        max_tokens=int(data.get("max_tokens") or base.max_tokens),
        enabled=bool(data.get("enabled") if "enabled" in data else base.enabled),
        source="database",
    )


def save_deepseek_config(db: Session, payload: dict) -> DeepSeekConfig:
    current = get_deepseek_config(db)
    merged = {
        "api_key": payload.get("api_key") or current.api_key,
        "api_url": payload.get("api_url") or current.api_url,
        "model": payload.get("model") or current.model,
        "max_tokens": int(payload.get("max_tokens") or current.max_tokens),
        "enabled": payload.get("enabled") if payload.get("enabled") is not None else current.enabled,
    }
    if payload.get("api_key") == "":
        merged["api_key"] = current.api_key

    row = db.get(AppSetting, DEEPSEEK_SETTING_KEY)
    if row:
        row.value = merged
    else:
        db.add(AppSetting(key=DEEPSEEK_SETTING_KEY, value=merged))
    db.commit()
    return get_deepseek_config(db)


def deepseek_config_public(db: Session) -> dict:
    cfg = get_deepseek_config(db)
    return {
        "configured": bool(cfg.api_key),
        "api_key_masked": mask_api_key(cfg.api_key),
        "api_url": cfg.api_url,
        "model": cfg.model,
        "max_tokens": cfg.max_tokens,
        "enabled": cfg.enabled,
        "source": cfg.source,
    }
