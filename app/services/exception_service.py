"""Rule-based abnormal detection — no AI calls."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.config import Settings

DELIVERED_KEYWORDS = ("delivered", "签收", "已送达", "signed", "completed")
CUSTOMS_KEYWORDS = ("customs", "清关", "clearance", "held in customs")
BAD_STATUS_KEYWORDS = ("exception", "异常", "returned", "退回", "return", "failed", "失败", "delivery failed")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _days_since(dt: datetime | None, now: datetime) -> float | None:
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (now - dt).total_seconds() / 86400


def _is_delivered(status: str | None) -> bool:
    if not status:
        return False
    s = status.lower()
    return any(k in s for k in DELIVERED_KEYWORDS)


def _is_customs(status: str | None, content: str | None) -> bool:
    text = f"{status or ''} {content or ''}".lower()
    return any(k in text for k in CUSTOMS_KEYWORDS)


def _has_bad_status(status: str | None) -> bool:
    if not status:
        return False
    s = status.lower()
    return any(k in s for k in BAD_STATUS_KEYWORDS)


def evaluate_abnormal(
    *,
    settings: Settings,
    logistics_status: str | None,
    latest_track_content: str | None,
    latest_track_at: datetime | None,
    shipped_at: datetime | None,
) -> tuple[bool, list[str]]:
    now = _now()
    reasons: list[str] = []

    if _has_bad_status(logistics_status):
        reasons.append(f"物流状态异常: {logistics_status}")

    if _is_delivered(logistics_status):
        return bool(reasons), reasons

    stale_days = _days_since(latest_track_at, now)
    if stale_days is not None and stale_days >= settings.rule_no_update_days:
        reasons.append(f"超过{settings.rule_no_update_days}天物流无更新")

    if _is_customs(logistics_status, latest_track_content):
        if stale_days is not None and stale_days >= settings.rule_customs_stale_days:
            reasons.append(f"清关超过{settings.rule_customs_stale_days}天未更新")

    ship_days = _days_since(shipped_at, now)
    if ship_days is not None and ship_days >= settings.rule_unsigned_ship_days:
        reasons.append(f"发货超过{settings.rule_unsigned_ship_days}天未签收")

    return bool(reasons), reasons


def is_delivered(status: str | None) -> bool:
    return _is_delivered(status)


def is_in_transit(logistics_status: str | None) -> bool:
    if _is_delivered(logistics_status):
        return False
    if _has_bad_status(logistics_status):
        return False
    return True
