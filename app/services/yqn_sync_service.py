"""Full daily sync from Yunquna: orders, inventory, inbound plans."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import InboundPlanLine, ManualProductionPlan, SaleOrderLine, Shipment, SkuInventory, SyncLog
from app.services.exception_service import evaluate_abnormal
from app.services.sku_exclude import is_sku_excluded
from app.services.yqn_client import DELIVERED_STATUSES, SHIPPED_STATUSES, UNSHIPPED_STATUSES, YqnClient

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _last_successful_sync(db: Session) -> datetime | None:
    row = db.scalar(
        select(SyncLog)
        .where(SyncLog.status == "success")
        .order_by(SyncLog.finished_at.desc())
        .limit(1)
    )
    return row.finished_at if row else None


def _status_label(status: str) -> str:
    s = (status or "").lower()
    if s in DELIVERED_STATUSES:
        return "delivered"
    if s in SHIPPED_STATUSES or s in {"picked", "shipped", "in_transit", "delivering"}:
        return "shipped"
    if s in UNSHIPPED_STATUSES or s in {"unshipped", "pending", "processing", "allocated", "picking"}:
        return "unshipped"
    return status or "unknown"


def _purge_excluded_skus(db: Session) -> int:
    """删除已剔除 SKU 的库存、在途、订单行与手工生产记录。"""
    removed = 0
    for model, sku_col in (
        (SkuInventory, SkuInventory.sku),
        (InboundPlanLine, InboundPlanLine.sku),
        (SaleOrderLine, SaleOrderLine.sku),
        (ManualProductionPlan, ManualProductionPlan.sku),
    ):
        rows = db.scalars(select(model)).all()
        for row in rows:
            if is_sku_excluded(getattr(row, sku_col.key)):
                db.delete(row)
                removed += 1
    if removed:
        db.commit()
    return removed


def run_sync(db: Session, settings: Settings | None = None, *, force_full: bool = False) -> SyncLog:
    settings = settings or get_settings()
    if not settings.yqn_mock and not settings.yqn_api_key:
        raise ValueError("YQN_MOCK=false 但未配置 YQN_API_KEY，请在 .env 填写运去哪 x-api-key")

    client = YqnClient(settings)
    log = SyncLog(started_at=_utcnow(), status="running")
    db.add(log)
    db.commit()
    db.refresh(log)

    fetched = inserted = updated = 0
    now = _utcnow()
    last_sync = None if force_full else _last_successful_sync(db)
    if last_sync:
        last_sync = last_sync if last_sync.tzinfo else last_sync.replace(tzinfo=timezone.utc)
        order_begin = last_sync - timedelta(hours=2)
    else:
        order_begin = now - timedelta(days=settings.yqn_sync_lookback_days)

    try:
        synced_at = now
        warehouses = settings.warehouse_codes()

        seen_orders: set[str] = set()
        for wh in warehouses:
            db.execute(delete(SkuInventory).where(SkuInventory.warehouse_code == wh))
            for inv in client.fetch_inventory(wh):
                if is_sku_excluded(inv["sku"]):
                    continue
                db.add(
                    SkuInventory(
                        warehouse_code=inv["warehouse_code"],
                        sku=inv["sku"],
                        qty_on_hand=inv["qty_on_hand"],
                        qty_available=inv["qty_available"],
                        product_name=inv.get("product_name"),
                        synced_at=synced_at,
                    )
                )
                fetched += 1

            db.execute(delete(InboundPlanLine).where(InboundPlanLine.warehouse_code == wh))
            for inbound in client.fetch_inbound_plans(wh):
                if is_sku_excluded(inbound["sku"]):
                    continue
                if inbound.get("inbound_stage") == "received":
                    continue
                db.add(
                    InboundPlanLine(
                        plan_no=inbound["plan_no"],
                        sku=inbound["sku"],
                        warehouse_code=inbound.get("warehouse_code") or wh,
                        quantity=inbound["quantity"],
                        qty_received=inbound.get("qty_received") or 0,
                        inbound_stage=inbound.get("inbound_stage") or "scheduled",
                        estimate_arrive_at=inbound.get("estimate_arrive_at"),
                        ship_date=inbound.get("ship_date"),
                        container_no=inbound.get("container_no"),
                        synced_at=synced_at,
                    )
                )
                fetched += 1

            for order in client.fetch_orders(warehouse_code=wh, begin=order_begin, end=now):
                order_no = order.get("order_no")
                if not order_no or order_no in seen_orders:
                    continue
                seen_orders.add(order_no)
                fetched += 1
                status = _status_label(order.get("order_status", ""))

                for line in order.get("lines") or []:
                    sku = line.get("sku")
                    qty = int(line.get("quantity") or 0)
                    if not sku or qty <= 0 or is_sku_excluded(sku):
                        continue

                    existing_line = db.scalar(
                        select(SaleOrderLine).where(
                            SaleOrderLine.order_no == order_no,
                            SaleOrderLine.sku == sku,
                        )
                    )
                    if existing_line:
                        existing_line.quantity = qty
                        existing_line.warehouse_code = order.get("warehouse_code") or wh
                        existing_line.order_status = status
                        existing_line.paid_at = order.get("paid_at")
                        existing_line.shipped_at = order.get("shipped_at")
                        existing_line.country = order.get("country")
                        existing_line.product_name = line.get("product_name")
                        updated += 1
                    else:
                        db.add(
                            SaleOrderLine(
                                order_no=order_no,
                                sku=sku,
                                quantity=qty,
                                warehouse_code=order.get("warehouse_code") or wh,
                                order_status=status,
                                paid_at=order.get("paid_at"),
                                shipped_at=order.get("shipped_at"),
                                country=order.get("country"),
                                product_name=line.get("product_name"),
                            )
                        )
                        inserted += 1

                tracking_no = order.get("tracking_no") or ""
                abnormal, reasons = evaluate_abnormal(
                    settings=settings,
                    logistics_status=status,
                    latest_track_content=status,
                    latest_track_at=order.get("shipped_at"),
                    shipped_at=order.get("shipped_at"),
                )
                existing_ship = db.scalar(
                    select(Shipment).where(
                        Shipment.order_no == order_no,
                        Shipment.tracking_no == tracking_no,
                    )
                )
                ship_fields = {
                    "platform_order_no": order.get("platform_order_no"),
                    "country": order.get("country"),
                    "channel": order.get("channel"),
                    "warehouse": order.get("warehouse_code") or wh,
                    "logistics_status": status,
                    "latest_track_content": status,
                    "latest_track_at": order.get("shipped_at"),
                    "shipped_at": order.get("shipped_at"),
                    "source_updated_at": now,
                    "is_abnormal": abnormal,
                    "abnormal_reasons": reasons,
                }
                if existing_ship:
                    for k, v in ship_fields.items():
                        setattr(existing_ship, k, v)
                    updated += 1
                else:
                    db.add(Shipment(order_no=order_no, tracking_no=tracking_no or None, **ship_fields))
                    inserted += 1

        purged = _purge_excluded_skus(db)
        db.commit()
        log.status = "success"
        log.fetched = fetched
        log.inserted = inserted
        log.updated = updated
        log.finished_at = _utcnow()
        log.message = (
            f"YQN sync warehouses={len(warehouses)} orders_from={order_begin.isoformat()} "
            f"next_sync_in=24h"
        )
        if purged:
            log.message += f" | purged_excluded={purged}"
        if fetched == 0:
            log.message += " | 运去哪返回0条：请核对仓库代码与API权限，或联系运去哪确认 x-api-key 是否开通库存/订单接口"
        db.commit()
        logger.info("YQN sync done fetched=%s inserted=%s updated=%s", fetched, inserted, updated)
    except Exception as exc:
        db.rollback()
        log.status = "failed"
        log.finished_at = _utcnow()
        log.message = str(exc)
        db.commit()
        logger.exception("YQN sync failed")
        raise

    return log
