from datetime import date, datetime

from pydantic import BaseModel, Field


class ShipmentOut(BaseModel):
    id: int
    order_no: str
    platform_order_no: str | None = None
    tracking_no: str | None = None
    country: str | None = None
    channel: str | None = None
    warehouse: str | None = None
    logistics_status: str | None = None
    latest_track_content: str | None = None
    latest_track_at: datetime | None = None
    shipped_at: datetime | None = None
    is_abnormal: bool = False
    abnormal_reasons: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class DashboardStats(BaseModel):
    total: int
    in_transit: int
    delivered: int
    abnormal: int
    stale_over_7d: int
    synced_at: datetime | None = None
    stock_red: int = 0
    stock_yellow: int = 0
    stock_total_skus: int = 0
    stock_sellable: int = 0
    stock_in_transit: int = 0


class StockPlanOut(BaseModel):
    warehouse_code: str | None = None
    sku: str
    product_name: str | None = None
    qty_on_hand: int = 0
    qty_available: int = 0
    qty_reserved_unshipped: int = 0
    qty_sellable: int = 0
    qty_inbound_scheduled: int = 0
    qty_inbound_in_transit: int = 0
    qty_in_production_manual: int = 0
    qty_customer_in_transit: int = 0
    daily_sales_avg: float = 0
    sales_last_15d: int = 0
    daily_sales_note: str | None = None
    using_fallback_demand: bool = False
    days_of_cover: float | None = None
    next_arrival_date: str | None = None
    estimated_stockout_date: str | None = None
    alert_level: str = "green"
    alert_message: str = ""
    is_merged: bool = False
    merge_key: str | None = None
    component_skus: list[str] | None = None


class ManualProductionIn(BaseModel):
    sku: str
    warehouse_code: str | None = None
    quantity: int = Field(ge=1)
    expected_ship_date: date | None = None
    note: str | None = None


class ManualProductionOut(ManualProductionIn):
    id: int
    is_active: bool = True
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class SyncResult(BaseModel):
    status: str
    fetched: int
    inserted: int
    updated: int
    message: str | None = None


class SyncStatusOut(BaseModel):
    last_sync_at: datetime | None = None
    next_sync_hint: str = "每天 00:00 自动同步（24 小时一次）"
    sync_interval_hours: int = 24
    yqn_mock: bool = True
    yqn_warehouses: list[str] = Field(default_factory=list)
    data_source: str = "mock"


class DailyReportOut(BaseModel):
    id: int
    report_date: date
    abnormal_count: int
    report_text: str | None = None
    status: str
    model: str | None = None
    tokens_used: int | None = None
    error_message: str | None = None
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class DailyReportGenerateResult(BaseModel):
    status: str
    abnormal_count: int
    report_date: date
    message: str | None = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class ChatResponse(BaseModel):
    reply: str
    model: str | None = None


class DeepSeekSettingsIn(BaseModel):
    api_key: str | None = None
    api_url: str | None = None
    model: str | None = None
    max_tokens: int | None = Field(default=None, ge=100, le=8000)
    enabled: bool | None = None


class ApiEndpointDoc(BaseModel):
    method: str
    path: str
    description: str
    body_example: dict | None = None
    query: str | None = None


class DeepSeekSettingsOut(BaseModel):
    configured: bool
    api_key_masked: str
    api_url: str
    model: str
    max_tokens: int
    enabled: bool
    source: str
    endpoints: list[ApiEndpointDoc] = Field(default_factory=list)


class DeepSeekTestResult(BaseModel):
    status: str
    message: str
    model: str | None = None


class ChatCompletionMessage(BaseModel):
    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    messages: list[ChatCompletionMessage]
    model: str | None = None
    max_tokens: int | None = Field(default=None, ge=1, le=8000)
    temperature: float | None = Field(default=0.3, ge=0, le=2)


class ChatCompletionResponse(BaseModel):
    content: str
    model: str | None = None
    tokens_used: int | None = None
