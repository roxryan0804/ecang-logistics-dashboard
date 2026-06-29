"""SKU stock planning: on-hand, reserved, inbound, alerts."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import InboundPlanLine, ManualProductionPlan, SaleOrderLine, SkuInventory
from app.services.sku_exclude import is_sku_excluded
from app.services.sku_merge import merge_stock_plans
from app.services.yqn_client import DELIVERED_STATUSES, SHIPPED_STATUSES, UNSHIPPED_STATUSES


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_unshipped(status: str | None) -> bool:
    s = (status or "").lower()
    return s in UNSHIPPED_STATUSES or s == "unshipped"


def _is_shipped_not_delivered(status: str | None) -> bool:
    s = (status or "").lower()
    return s in SHIPPED_STATUSES or (s == "shipped")


def _is_countable_sale(status: str | None) -> bool:
    s = (status or "").lower()
    return s in SHIPPED_STATUSES or s in DELIVERED_STATUSES or s in {"shipped", "delivered"}


def _build_shipped_history(
    order_lines: list[SaleOrderLine],
) -> dict[tuple[str | None, str], list[tuple[datetime, int]]]:
    history: dict[tuple[str | None, str], list[tuple[datetime, int]]] = {}
    for line in order_lines:
        if not _is_countable_sale(line.order_status):
            continue
        ship_ts = _aware(line.shipped_at or line.paid_at)
        if not ship_ts:
            continue
        key = (line.warehouse_code, line.sku)
        history.setdefault(key, []).append((ship_ts, int(line.quantity or 0)))
    return history


def _sum_sales_in_window(
    events: list[tuple[datetime, int]], start: datetime, end: datetime
) -> int:
    total = 0
    for ts, qty in events:
        if start <= ts <= end:
            total += qty
    return total


def _compute_demand_metrics(
    events: list[tuple[datetime, int]],
    settings: Settings,
    now: datetime,
) -> dict:
    """近30天日均；近15天无销时用末次销售日前30天日均。"""
    window_days = max(settings.demand_window_days, 1)
    recent_days = max(settings.recent_zero_sales_days, 1)
    window_start = now - timedelta(days=window_days)
    recent_start = now - timedelta(days=recent_days)

    sold_window = _sum_sales_in_window(events, window_start, now)
    sold_recent = _sum_sales_in_window(events, recent_start, now)
    daily_avg = sold_window / window_days
    note: str | None = None
    using_fallback = False

    if sold_recent == 0 and events:
        last_ts = max(ts for ts, _ in events)
        fb_end = last_ts
        fb_start = last_ts - timedelta(days=window_days)
        sold_fb = _sum_sales_in_window(events, fb_start, fb_end)
        if sold_fb > 0:
            daily_avg = sold_fb / window_days
            using_fallback = True
            note = (
                f"近{recent_days}天无销，参考末次销售日 {last_ts.date()} "
                f"前{window_days}天日均"
            )

    return {
        "daily_sales_avg": round(daily_avg, 2),
        "sales_last_15d": sold_recent,
        "daily_sales_note": note,
        "using_fallback_demand": using_fallback,
    }


def _evaluate_alert(
    *,
    settings: Settings,
    sellable: int,
    daily_sales: float,
    days_cover: float | None,
    next_eta: date | None,
    has_sales_history: bool,
) -> tuple[str, str]:
    messages: list[str] = []
    level_score = 0  # 0 green, 1 yellow, 2 red

    if sellable < settings.alert_min_sellable:
        messages.append(f"可售仅{sellable}件，低于{settings.alert_min_sellable}件")
        level_score = max(level_score, 2)

    if daily_sales <= 0 and sellable <= 0:
        messages.append("无销量且库存为0")
        level_score = max(level_score, 1)
    elif days_cover is not None:
        if days_cover < settings.alert_red_days:
            if next_eta and (next_eta - date.today()).days <= settings.alert_red_days:
                messages.append(
                    f"可售仅{days_cover}天，但{next_eta}有补货到仓"
                )
                level_score = max(level_score, 1)
            else:
                messages.append(
                    f"可售仅{days_cover}天，低于{settings.alert_red_days}天红线"
                )
                level_score = max(level_score, 2)
        elif days_cover < settings.alert_yellow_days:
            messages.append(
                f"可售{days_cover}天，低于{settings.alert_yellow_days}天黄线"
            )
            level_score = max(level_score, 1)
    elif not has_sales_history and sellable > 0:
        messages.append("暂无销量数据")
        level_score = max(level_score, 0)

    if level_score >= 2:
        return "red", "；".join(messages) if messages else "需立即关注"
    if level_score >= 1:
        return "yellow", "；".join(messages) if messages else "建议提前备货"
    return "green", "库存充足"


def compute_stock_plans(
    db: Session,
    settings: Settings | None = None,
    *,
    merge_sku: bool = False,
) -> list[dict]:
    settings = settings or get_settings()
    now = _utcnow()

    inv_rows = db.scalars(select(SkuInventory)).all()
    manual_rows = db.scalars(select(ManualProductionPlan).where(ManualProductionPlan.is_active.is_(True))).all()
    inbound_rows = db.scalars(
        select(InboundPlanLine).where(InboundPlanLine.inbound_stage.in_(("scheduled", "in_transit")))
    ).all()
    order_lines = db.scalars(select(SaleOrderLine)).all()
    shipped_history = _build_shipped_history(order_lines)

    keys: set[tuple[str | None, str]] = set()
    for r in inv_rows:
        if not is_sku_excluded(r.sku):
            keys.add((r.warehouse_code, r.sku))
    for r in manual_rows:
        if not is_sku_excluded(r.sku):
            keys.add((r.warehouse_code, r.sku))
    for r in inbound_rows:
        if not is_sku_excluded(r.sku):
            keys.add((r.warehouse_code, r.sku))
    for r in order_lines:
        if not is_sku_excluded(r.sku):
            keys.add((r.warehouse_code, r.sku))

    inv_map: dict[tuple[str | None, str], SkuInventory] = {
        (r.warehouse_code, r.sku): r for r in inv_rows
    }

    def sum_orders(filter_fn) -> dict[tuple[str | None, str], int]:
        out: dict[tuple[str | None, str], int] = {}
        for line in order_lines:
            if is_sku_excluded(line.sku) or not filter_fn(line):
                continue
            key = (line.warehouse_code, line.sku)
            out[key] = out.get(key, 0) + line.quantity
        return out

    reserved = sum_orders(lambda l: _is_unshipped(l.order_status))
    customer_in_transit = sum_orders(lambda l: _is_shipped_not_delivered(l.order_status))

    inbound_scheduled: dict[tuple[str | None, str], int] = {}
    inbound_transit: dict[tuple[str | None, str], int] = {}
    next_arrival: dict[tuple[str | None, str], date | None] = {}

    for row in inbound_rows:
        key = (row.warehouse_code, row.sku)
        qty = max(row.quantity - row.qty_received, 0)
        if row.inbound_stage == "scheduled":
            inbound_scheduled[key] = inbound_scheduled.get(key, 0) + qty
        else:
            inbound_transit[key] = inbound_transit.get(key, 0) + qty
        if row.estimate_arrive_at:
            eta = row.estimate_arrive_at.date()
            prev = next_arrival.get(key)
            if prev is None or eta < prev:
                next_arrival[key] = eta

    manual_production: dict[tuple[str | None, str], int] = {}
    manual_arrival: dict[tuple[str | None, str], date | None] = {}
    ship_days = settings.shipping_lead_days
    for row in manual_rows:
        key = (row.warehouse_code, row.sku)
        manual_production[key] = manual_production.get(key, 0) + row.quantity
        if row.expected_ship_date:
            eta = row.expected_ship_date + timedelta(days=ship_days)
            prev = manual_arrival.get(key)
            if prev is None or eta < prev:
                manual_arrival[key] = eta

    results: list[dict] = []
    for wh, sku in sorted(keys, key=lambda x: (re.sub(r"^(SZ|MBS|YQN)-", "", x[1] or "", flags=re.I), x[0] or "")):
        inv = inv_map.get((wh, sku))
        on_hand = inv.qty_on_hand if inv else 0
        available = inv.qty_available if inv else 0
        product_name = inv.product_name if inv else sku

        key = (wh, sku)
        res_qty = reserved.get(key, 0)
        sellable = max(available - res_qty, 0)

        events = shipped_history.get(key, [])
        demand = _compute_demand_metrics(events, settings, now)
        daily_sales = demand["daily_sales_avg"]
        days_cover = round(sellable / daily_sales, 1) if daily_sales > 0 else None

        sched = inbound_scheduled.get(key, 0)
        transit = inbound_transit.get(key, 0)
        production = manual_production.get(key, 0)

        arrival_candidates = [d for d in (next_arrival.get(key), manual_arrival.get(key)) if d]
        next_eta = min(arrival_candidates) if arrival_candidates else None

        stockout_date = None
        if daily_sales > 0 and sellable >= 0:
            stockout_date = (date.today() + timedelta(days=int(sellable / daily_sales))).isoformat()

        alert, alert_msg = _evaluate_alert(
            settings=settings,
            sellable=sellable,
            daily_sales=daily_sales,
            days_cover=days_cover,
            next_eta=next_eta,
            has_sales_history=bool(events),
        )

        results.append(
            {
                "warehouse_code": wh,
                "sku": sku,
                "product_name": product_name,
                "qty_on_hand": on_hand,
                "qty_available": available,
                "qty_reserved_unshipped": res_qty,
                "qty_sellable": sellable,
                "qty_inbound_scheduled": sched,
                "qty_inbound_in_transit": transit,
                "qty_in_production_manual": production,
                "qty_customer_in_transit": customer_in_transit.get(key, 0),
                "daily_sales_avg": daily_sales,
                "sales_last_15d": demand["sales_last_15d"],
                "daily_sales_note": demand["daily_sales_note"],
                "using_fallback_demand": demand["using_fallback_demand"],
                "days_of_cover": days_cover,
                "next_arrival_date": next_eta.isoformat() if next_eta else None,
                "estimated_stockout_date": stockout_date,
                "alert_level": alert,
                "alert_message": alert_msg,
                "is_merged": False,
                "merge_key": None,
                "component_skus": None,
            }
        )

    if merge_sku:
        results = merge_stock_plans(results)
        # 合并后基于均值重算预警（date 在模块顶已 import）
        for p in results:
            if p.get("alert_level") is not None:
                continue
            eta_raw = p.get("next_arrival_date")
            next_eta = date.fromisoformat(eta_raw) if isinstance(eta_raw, str) else None
            alert, alert_msg = _evaluate_alert(
                settings=settings,
                sellable=p["qty_sellable"],
                daily_sales=p["daily_sales_avg"],
                days_cover=p["days_of_cover"],
                next_eta=next_eta,
                has_sales_history=p["daily_sales_avg"] > 0,
            )
            p["alert_level"] = alert
            p["alert_message"] = alert_msg
    return results


def stock_plan_summary(
    db: Session,
    settings: Settings | None = None,
    *,
    merge_sku: bool = False,
) -> dict:
    plans = compute_stock_plans(db, settings, merge_sku=merge_sku)
    return {
        "total_skus": len(plans),
        "red_count": sum(1 for p in plans if p["alert_level"] == "red"),
        "yellow_count": sum(1 for p in plans if p["alert_level"] == "yellow"),
        "green_count": sum(1 for p in plans if p["alert_level"] == "green"),
        "total_on_hand": sum(p["qty_on_hand"] for p in plans),
        "total_sellable": sum(p["qty_sellable"] for p in plans),
        "total_in_transit": sum(
            (p["qty_inbound_scheduled"] or 0) + (p["qty_inbound_in_transit"] or 0) for p in plans
        ),
        "total_inbound_transit": sum(p["qty_inbound_in_transit"] for p in plans),
        "total_in_production_manual": sum(p["qty_in_production_manual"] for p in plans),
    }


def aggregate_by_sku(db: Session, settings: Settings | None = None) -> list[dict]:
    """跨仓按 SKU 汇总（预留）。"""
    settings = settings or get_settings()
    plans = compute_stock_plans(db, settings)
    grouped: dict[str, dict] = {}
    for p in plans:
        sku = p["sku"]
        if sku not in grouped:
            grouped[sku] = {**p, "warehouse_code": "ALL", "warehouses": []}
        bucket = grouped[sku]
        bucket["warehouses"].append(p["warehouse_code"])
        for field in (
            "qty_on_hand", "qty_available", "qty_reserved_unshipped", "qty_sellable",
            "qty_inbound_scheduled", "qty_inbound_in_transit", "qty_in_production_manual",
            "qty_customer_in_transit",
        ):
            bucket[field] = bucket.get(field, 0) + p[field]
        if p["alert_level"] == "red" or (p["alert_level"] == "yellow" and bucket.get("alert_level") != "red"):
            bucket["alert_level"] = p["alert_level"]
            bucket["alert_message"] = p["alert_message"]
    return list(grouped.values())
