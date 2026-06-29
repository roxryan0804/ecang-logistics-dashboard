from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import ManualProductionPlan, Shipment, SyncLog
from app.schemas import (
    DashboardStats,
    ManualProductionIn,
    ManualProductionOut,
    ShipmentOut,
    StockPlanOut,
    SyncResult,
    SyncStatusOut,
)
from app.services.exception_service import is_delivered, is_in_transit
from app.services.stock_planning_service import compute_stock_plans, stock_plan_summary
from app.services.sync_service import run_sync
from app.services.yqn_client import YqnClient

router = APIRouter(prefix="/api")


def _apply_filters(q, country, channel, warehouse, status, abnormal_only, stale_over_7d):
    if country:
        q = q.where(Shipment.country == country)
    if channel:
        q = q.where(Shipment.channel == channel)
    if warehouse:
        q = q.where(Shipment.warehouse == warehouse)
    if status:
        q = q.where(Shipment.logistics_status.ilike(f"%{status}%"))
    if abnormal_only:
        q = q.where(Shipment.is_abnormal.is_(True))
    if stale_over_7d:
        cutoff = datetime.now(timezone.utc) - timedelta(days=get_settings().rule_no_update_days)
        q = q.where(Shipment.latest_track_at.is_not(None), Shipment.latest_track_at < cutoff)
    return q


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/sync/diagnose")
def sync_diagnose(db: Session = Depends(get_db)):
    """检测运去哪 API 连通性与各接口返回条数。"""
    settings = get_settings()
    if settings.yqn_mock:
        return {"mode": "mock", "hint": "YQN_MOCK=true，请改为 false"}
    client = YqnClient(settings)
    end = datetime.now(timezone.utc)
    begin = end - timedelta(days=29)
    api_wh = client.list_api_warehouses()
    report = []
    for wh in settings.warehouse_codes():
        inv = sum(1 for _ in client.fetch_inventory(wh))
        orders = sum(1 for _ in client.fetch_orders(warehouse_code=wh, begin=begin, end=end))
        inbound = sum(1 for _ in client.fetch_inbound_plans(wh))
        report.append({"warehouse": wh, "inventory_rows": inv, "order_rows": orders, "inbound_rows": inbound})
    return {
        "data_source": "yqn_live",
        "configured_warehouses": settings.warehouse_codes(),
        "api_warehouses": [w.get("warehouseCode") for w in api_wh if w.get("warehouseCode")],
        "warehouses": report,
    }


@router.get("/sync/status", response_model=SyncStatusOut)
def sync_status(db: Session = Depends(get_db)):
    settings = get_settings()
    last = db.scalar(select(func.max(SyncLog.finished_at)).where(SyncLog.status == "success"))
    return SyncStatusOut(
        last_sync_at=last,
        yqn_mock=settings.yqn_mock,
        yqn_warehouses=settings.warehouse_codes(),
        data_source="mock" if settings.yqn_mock else "yqn_live",
    )


@router.get("/dashboard/stats", response_model=DashboardStats)
def dashboard_stats(
    merge_sku: bool = True,
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(Shipment)).all()
    settings = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.rule_no_update_days)
    stock = stock_plan_summary(db, settings, merge_sku=merge_sku)

    total = len(rows)
    delivered = sum(1 for r in rows if is_delivered(r.logistics_status))
    abnormal = sum(1 for r in rows if r.is_abnormal)
    in_transit = sum(1 for r in rows if is_in_transit(r.logistics_status))
    stale = sum(
        1
        for r in rows
        if r.latest_track_at and r.latest_track_at < cutoff and not is_delivered(r.logistics_status)
    )
    last_sync = db.scalar(select(func.max(SyncLog.finished_at)).where(SyncLog.status == "success"))

    return DashboardStats(
        total=total,
        in_transit=in_transit,
        delivered=delivered,
        abnormal=abnormal,
        stale_over_7d=stale,
        synced_at=last_sync,
        stock_red=stock["red_count"],
        stock_yellow=stock["yellow_count"],
        stock_total_skus=stock["total_skus"],
        stock_sellable=stock["total_sellable"],
        stock_in_transit=stock["total_in_transit"],
    )


@router.get("/stock/plans", response_model=list[StockPlanOut])
def list_stock_plans(
    warehouse: str | None = None,
    alert_only: bool = False,
    sku: str | None = None,
    merge_sku: bool = True,
    db: Session = Depends(get_db),
):
    plans = compute_stock_plans(db, merge_sku=merge_sku)
    if warehouse:
        plans = [p for p in plans if p.get("warehouse_code") == warehouse]
    if sku:
        plans = [p for p in plans if sku.lower() in p["sku"].lower()]
    if alert_only:
        plans = [p for p in plans if p["alert_level"] in ("red", "yellow")]
    return plans


@router.get("/stock/plans/export.csv")
def export_stock_plans(merge_sku: bool = True, db: Session = Depends(get_db)):
    """导出备货计划 CSV（仅含对外字段）。"""
    plans = compute_stock_plans(db, merge_sku=merge_sku)

    export_fields = [
        ("warehouse_code", "仓库"),
        ("sku", "SKU"),
        ("product_name", "产品名"),
        ("qty_sellable", "可售数量"),
        ("qty_inbound_scheduled", "在途（装柜）"),
        ("qty_inbound_in_transit", "在途（海运）"),
        ("qty_in_production_manual", "生产中"),
        ("daily_sales_avg", "日均销"),
        ("sales_last_15d", "近15天销"),
        ("days_of_cover", "可售天数"),
        ("next_arrival_date", "下次到货"),
        ("estimated_stockout_date", "预计缺货日"),
        ("alert_level", "预警"),
        ("alert_message", "说明"),
    ]

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([label for _, label in export_fields])
    for p in plans:
        writer.writerow([p.get(key, "") for key, _ in export_fields])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=stock_plans.csv"},
    )


@router.get("/production/manual", response_model=list[ManualProductionOut])
def list_manual_production(db: Session = Depends(get_db)):
    rows = db.scalars(
        select(ManualProductionPlan)
        .where(ManualProductionPlan.is_active.is_(True))
        .order_by(ManualProductionPlan.expected_ship_date.asc().nullslast())
    ).all()
    return rows


@router.post("/production/manual", response_model=ManualProductionOut)
def create_manual_production(body: ManualProductionIn, db: Session = Depends(get_db)):
    row = ManualProductionPlan(**body.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/production/manual/{item_id}")
def delete_manual_production(item_id: int, db: Session = Depends(get_db)):
    row = db.get(ManualProductionPlan, item_id)
    if not row:
        raise HTTPException(status_code=404, detail="Not found")
    row.is_active = False
    db.commit()
    return {"status": "ok"}


@router.get("/shipments", response_model=list[ShipmentOut])
def list_shipments(
    db: Session = Depends(get_db),
    country: str | None = None,
    channel: str | None = None,
    warehouse: str | None = None,
    status: str | None = None,
    abnormal_only: bool = False,
    stale_over_7d: bool = False,
    limit: int = Query(200, le=2000),
    offset: int = 0,
):
    q = select(Shipment).order_by(Shipment.updated_at.desc())
    q = _apply_filters(q, country, channel, warehouse, status, abnormal_only, stale_over_7d)
    rows = db.scalars(q.offset(offset).limit(limit)).all()
    return rows


@router.get("/shipments/export.csv")
def export_csv(
    db: Session = Depends(get_db),
    country: str | None = None,
    channel: str | None = None,
    warehouse: str | None = None,
    status: str | None = None,
    abnormal_only: bool = False,
):
    q = select(Shipment).order_by(Shipment.order_no)
    q = _apply_filters(q, country, channel, warehouse, status, abnormal_only, False)
    rows = db.scalars(q).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "order_no", "platform_order_no", "tracking_no", "country", "channel", "warehouse",
        "logistics_status", "latest_track_content", "latest_track_at", "shipped_at",
        "is_abnormal", "abnormal_reasons",
    ])
    for r in rows:
        writer.writerow([
            r.order_no,
            r.platform_order_no or "",
            r.tracking_no or "",
            r.country or "",
            r.channel or "",
            r.warehouse or "",
            r.logistics_status or "",
            (r.latest_track_content or "").replace("\n", " "),
            r.latest_track_at.isoformat() if r.latest_track_at else "",
            r.shipped_at.isoformat() if r.shipped_at else "",
            r.is_abnormal,
            "; ".join(r.abnormal_reasons or []),
        ])

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=shipments.csv"},
    )


@router.post("/sync/run", response_model=SyncResult)
def trigger_sync(force_full: bool = False, db: Session = Depends(get_db)):
    log = run_sync(db, force_full=force_full)
    return SyncResult(
        status=log.status,
        fetched=log.fetched,
        inserted=log.inserted,
        updated=log.updated,
        message=log.message,
    )
