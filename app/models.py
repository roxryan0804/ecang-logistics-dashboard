from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, Index, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

JsonType = JSON().with_variant(JSONB, "postgresql")


class Shipment(Base):
    """销售订单物流视图（由运去哪订单同步）。"""

    __tablename__ = "shipments"
    __table_args__ = (
        UniqueConstraint("order_no", "tracking_no", name="uq_shipments_order_tracking"),
        Index("ix_shipments_warehouse", "warehouse"),
        Index("ix_shipments_status", "logistics_status"),
        Index("ix_shipments_abnormal", "is_abnormal"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_no: Mapped[str] = mapped_column(String(64), nullable=False)
    platform_order_no: Mapped[str | None] = mapped_column(String(128))
    tracking_no: Mapped[str | None] = mapped_column(String(128))
    country: Mapped[str | None] = mapped_column(String(64))
    channel: Mapped[str | None] = mapped_column(String(128))
    warehouse: Mapped[str | None] = mapped_column(String(128))
    logistics_status: Mapped[str | None] = mapped_column(String(128))
    latest_track_content: Mapped[str | None] = mapped_column(Text)
    latest_track_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_abnormal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    abnormal_reasons: Mapped[list | None] = mapped_column(JsonType, default=list)
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SaleOrderLine(Base):
    """订单 SKU 明细，用于占用与销量统计。"""

    __tablename__ = "sale_order_lines"
    __table_args__ = (
        UniqueConstraint("order_no", "sku", name="uq_order_lines_order_sku"),
        Index("ix_order_lines_sku", "sku"),
        Index("ix_order_lines_warehouse", "warehouse_code"),
        Index("ix_order_lines_status", "order_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_no: Mapped[str] = mapped_column(String(64), nullable=False)
    sku: Mapped[str] = mapped_column(String(128), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    warehouse_code: Mapped[str | None] = mapped_column(String(128))
    order_status: Mapped[str | None] = mapped_column(String(64))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    country: Mapped[str | None] = mapped_column(String(16))
    product_name: Mapped[str | None] = mapped_column(String(256))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SkuInventory(Base):
    """各仓 SKU 现有库存。"""

    __tablename__ = "sku_inventory"
    __table_args__ = (
        UniqueConstraint("warehouse_code", "sku", name="uq_inventory_wh_sku"),
        Index("ix_inventory_sku", "sku"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    warehouse_code: Mapped[str] = mapped_column(String(128), nullable=False)
    sku: Mapped[str] = mapped_column(String(128), nullable=False)
    qty_on_hand: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    qty_available: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    product_name: Mapped[str | None] = mapped_column(String(256))
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class InboundPlanLine(Base):
    """补货入库：装柜计划 / 海运在途（运去哪 API）。"""

    __tablename__ = "inbound_plan_lines"
    __table_args__ = (
        UniqueConstraint("plan_no", "sku", name="uq_inbound_plan_sku"),
        Index("ix_inbound_sku", "sku"),
        Index("ix_inbound_warehouse", "warehouse_code"),
        Index("ix_inbound_stage", "inbound_stage"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_no: Mapped[str] = mapped_column(String(128), nullable=False)
    sku: Mapped[str] = mapped_column(String(128), nullable=False)
    warehouse_code: Mapped[str | None] = mapped_column(String(128))
    quantity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    qty_received: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    inbound_stage: Mapped[str] = mapped_column(String(32), default="scheduled")
    estimate_arrive_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ship_date: Mapped[date | None] = mapped_column(Date)
    container_no: Mapped[str | None] = mapped_column(String(128))
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ManualProductionPlan(Base):
    """看板手工维护：生产中（API 抓不到）。"""

    __tablename__ = "manual_production_plans"
    __table_args__ = (Index("ix_manual_prod_sku", "sku"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku: Mapped[str] = mapped_column(String(128), nullable=False)
    warehouse_code: Mapped[str | None] = mapped_column(String(128))
    quantity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expected_ship_date: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SyncLog(Base):
    __tablename__ = "sync_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), default="running")
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    inserted: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str | None] = mapped_column(Text)


class DailyReport(Base):
    """DeepSeek 每日备货 / 异常摘要。"""

    __tablename__ = "daily_reports"
    __table_args__ = (Index("ix_daily_reports_report_date", "report_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_date: Mapped[date] = mapped_column(Date, nullable=False)
    abnormal_count: Mapped[int] = mapped_column(Integer, default=0)
    summary_input: Mapped[list | None] = mapped_column(JsonType, default=list)
    report_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="pending")
    model: Mapped[str | None] = mapped_column(String(64))
    tokens_used: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AppSetting(Base):
    """运行时配置（网页保存，覆盖 .env）。"""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict | None] = mapped_column(JsonType, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
