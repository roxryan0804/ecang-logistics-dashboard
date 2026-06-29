"""Yunquna (运去哪) HWC Open API client."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterator

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

UNSHIPPED_STATUSES = {"unshipped", "pending", "processing", "allocated"}
SHIPPED_STATUSES = {"shipped", "in_transit", "delivering"}
DELIVERED_STATUSES = {"delivered", "completed", "signed"}
INBOUND_ACTIVE_STATUSES = {5, 6, 8, 10, 16, 17, 20, 25}
INBOUND_SCHEDULED_STATUSES = {8, 10}
INBOUND_DONE_STATUSES = {70, 100}

# 易仓 ERP 仓库名 → 运去哪 API orgWarehouseCode
WAREHOUSE_ALIASES = {
    "YUNQUNAWEST_BCF_CA_US": "BCF_CA_US",
    "YQNEAST_TJ_CMP_GA_US": "CMP_GA_US",
}


def resolve_warehouse_code(code: str) -> str:
    code = (code or "").strip()
    if not code:
        return code
    if code in WAREHOUSE_ALIASES:
        return WAREHOUSE_ALIASES[code]
    upper = code.upper()
    if upper.endswith("_BCF_CA_US") or upper == "BCF_CA_US":
        return "BCF_CA_US"
    if upper.endswith("_CMP_GA_US") or upper == "CMP_GA_US":
        return "CMP_GA_US"
    return code


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _date_windows(begin: datetime, end: datetime, max_days: int = 29) -> list[tuple[datetime, datetime]]:
    """YQN 订单/入库列表单次查询最多 30 天。"""
    begin = _ensure_utc(begin)
    end = _ensure_utc(end)
    windows: list[tuple[datetime, datetime]] = []
    cursor = begin
    while cursor < end:
        window_end = min(cursor + timedelta(days=max_days), end)
        windows.append((cursor, window_end))
        cursor = window_end + timedelta(seconds=1)
    return windows or [(begin, end)]


def _parse_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(text[:19], fmt[: len(text) if len(text) < 19 else 19])
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _parse_date(value: Any) -> date | None:
    dt = _parse_dt(value)
    return dt.date() if dt else None


def _content_list(payload: dict[str, Any]) -> list[dict[str, Any]]:
    code = payload.get("code")
    if code not in (None, 0, 200, "200") and payload.get("status") not in (None, 0):
        msg = payload.get("message") or payload.get("msg") or str(payload)
        logger.warning("YQN API business error: code=%s message=%s", code, msg)
    data = payload.get("data") or payload
    if isinstance(data, str):
        return []
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ("content", "list", "rows", "data"):
            block = data.get(key)
            if isinstance(block, list):
                return [x for x in block if isinstance(x, dict)]
    return []


class YqnClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.base = settings.yqn_api_base.rstrip("/")
        self.headers = {
            "x-api-key": settings.yqn_api_key,
            "Content-Type": "application/json",
        }

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base}{path}"
        with httpx.Client(timeout=90.0) as client:
            resp = client.post(url, headers=self.headers, json=body)
            resp.raise_for_status()
            payload = resp.json()
        logger.debug("YQN POST %s body=%s", path, {k: body.get(k) for k in ("page", "pageNum", "size")})
        return payload

    def _get_query(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        """运去哪列表类接口：GET + query params，日期格式 YYYY-MM-DD。"""
        url = f"{self.base}{path}"
        headers = {"x-api-key": self.settings.yqn_api_key}
        with httpx.Client(timeout=90.0) as client:
            resp = client.get(url, headers=headers, params=params)
            resp.raise_for_status()
            payload = resp.json()
        logger.debug("YQN GET %s params=%s code=%s", path, params, payload.get("code"))
        return payload

    def list_api_warehouses(self) -> list[dict[str, Any]]:
        if self.settings.yqn_mock:
            return [{"warehouseCode": c} for c in self.settings.warehouse_codes()]
        payload = self._get_query("/v1/warehouse/findAll", {})
        data = payload.get("data")
        return data if isinstance(data, list) else []

    def _inventory_payload(self, page: int, size: int, warehouse_code: str) -> dict[str, Any]:
        body = {"page": page, "size": size, "orgWarehouseCode": warehouse_code}
        payload = self._post("/v1/inventory/batchList", body)
        if payload.get("code") not in (None, 0, 200, "200") and payload.get("status") not in (None, 0):
            logger.warning("YQN inventory error wh=%s: %s", warehouse_code, payload.get("message"))
        return payload

    def fetch_orders(
        self,
        *,
        warehouse_code: str,
        begin: datetime,
        end: datetime,
    ) -> Iterator[dict[str, Any]]:
        if self.settings.yqn_mock:
            yield from self._mock_orders(warehouse_code)
            return

        warehouse_code = resolve_warehouse_code(warehouse_code)
        size = self.settings.yqn_page_size
        seen_orders: set[str] = set()

        for win_begin, win_end in _date_windows(begin, end):
            page = 1
            while True:
                params = {
                    "page": str(page),
                    "rows": str(size),
                    "warehouseCode": warehouse_code,
                    "beginDateTime": win_begin.strftime("%Y-%m-%d"),
                    "endDateTime": win_end.strftime("%Y-%m-%d"),
                }
                try:
                    payload = self._get_query("/v1/saleOrder/findByPage", params)
                except Exception as exc:
                    logger.warning("YQN findByPage failed wh=%s page=%s: %s", warehouse_code, page, exc)
                    break

                rows = _content_list(payload)
                if not rows:
                    if payload.get("message") and page == 1:
                        logger.warning("YQN orders empty wh=%s: %s", warehouse_code, payload.get("message"))
                    break

                for row in rows:
                    normalized = self._normalize_order(row, warehouse_code)
                    order_no = normalized.get("order_no")
                    if not order_no or order_no in seen_orders:
                        continue
                    wh = resolve_warehouse_code(normalized.get("warehouse_code") or warehouse_code)
                    if wh != warehouse_code:
                        continue
                    seen_orders.add(order_no)
                    yield normalized

                if len(rows) < size:
                    break
                page += 1

    def fetch_inventory(self, warehouse_code: str) -> Iterator[dict[str, Any]]:
        if self.settings.yqn_mock:
            yield from self._mock_inventory(warehouse_code)
            return

        warehouse_code = resolve_warehouse_code(warehouse_code)
        size = self.settings.yqn_page_size
        aggregated: dict[tuple[str, str], dict[str, Any]] = {}
        page = 1

        while True:
            try:
                payload = self._inventory_payload(page, size, warehouse_code)
            except Exception:
                logger.exception("YQN inventory failed wh=%s page=%s", warehouse_code, page)
                break

            rows = _content_list(payload)
            if not rows:
                if payload.get("message") and page == 1:
                    logger.warning("YQN inventory empty wh=%s: %s", warehouse_code, payload.get("message"))
                break

            for row in rows:
                sku = row.get("sku")
                if not sku:
                    continue
                wh = resolve_warehouse_code(row.get("orgWarehouseCode") or warehouse_code)
                if wh != warehouse_code:
                    continue
                qty_current = int(row.get("qtyCurrent") or 0)
                qty = int(row.get("qty") or qty_current or 0)
                key = (wh, str(sku))
                bucket = aggregated.get(key)
                if not bucket:
                    bucket = {
                        "warehouse_code": wh,
                        "sku": str(sku),
                        "qty_on_hand": 0,
                        "qty_available": 0,
                        "product_name": (row.get("productInfo") or {}).get("productName"),
                    }
                    aggregated[key] = bucket
                bucket["qty_on_hand"] += qty
                bucket["qty_available"] += qty_current

            if len(rows) < size:
                break
            page += 1

        yield from aggregated.values()

    def fetch_inbound_plans(self, warehouse_code: str) -> Iterator[dict[str, Any]]:
        if self.settings.yqn_mock:
            yield from self._mock_inbound(warehouse_code)
            return

        warehouse_code = resolve_warehouse_code(warehouse_code)
        size = min(self.settings.yqn_page_size, 20)
        end = datetime.now(timezone.utc)
        begin = end - timedelta(days=self.settings.yqn_sync_lookback_days)
        seen_plans: set[str] = set()

        for win_begin, win_end in _date_windows(begin, end):
            page = 1
            while True:
                params = {
                    "page": str(page),
                    "rows": str(size),
                    "warehouseCode": warehouse_code,
                    "beginDateTime": win_begin.strftime("%Y-%m-%d"),
                    "endDateTime": win_end.strftime("%Y-%m-%d"),
                }
                try:
                    payload = self._get_query("/v1/inbound/findByPage", params)
                except Exception as exc:
                    logger.warning("YQN inbound findByPage failed wh=%s: %s", warehouse_code, exc)
                    break

                rows = _content_list(payload)
                if not rows:
                    break

                for row in rows:
                    wh = resolve_warehouse_code(row.get("orgWarehouseCode") or warehouse_code)
                    if wh != warehouse_code:
                        continue
                    status_code = row.get("inboundPlanOrderStatus")
                    if isinstance(status_code, int) and status_code in INBOUND_DONE_STATUSES:
                        continue
                    plan_no = str(row.get("inboundPlanOrderNo") or row.get("orderNo") or "")
                    if not plan_no or plan_no in seen_plans:
                        continue
                    seen_plans.add(plan_no)
                    yield from self._fetch_inbound_detail(plan_no, warehouse_code, status_code)

                if len(rows) < size:
                    break
                page += 1

    def _fetch_inbound_detail(
        self, plan_no: str, warehouse_code: str, list_status: Any = None
    ) -> Iterator[dict[str, Any]]:
        try:
            payload = self._post("/v1/inbound/getInboundPlanInfo", {"orderNo": plan_no})
        except Exception:
            logger.exception("YQN inbound detail failed plan=%s", plan_no)
            return

        if payload.get("code") not in (None, 0, 200, "200") and payload.get("status") not in (None, 0):
            logger.warning("YQN inbound detail plan=%s: %s", plan_no, payload.get("message"))
            return

        data = payload.get("data")
        if not isinstance(data, dict):
            return
        yield from self._normalize_inbound_detail(data, warehouse_code, list_status)

    def _inbound_stage(self, status_code: Any, ship_date: date | None) -> str:
        if isinstance(status_code, int):
            if status_code in INBOUND_DONE_STATUSES:
                return "received"
            if status_code in INBOUND_SCHEDULED_STATUSES:
                return "scheduled"
            if status_code in INBOUND_ACTIVE_STATUSES:
                return "in_transit" if ship_date else "scheduled"
        status_raw = str(status_code or "").lower()
        if any(k in status_raw for k in ("完成", "取消", "completed", "cancel", "closed")):
            return "received"
        if ship_date or any(k in status_raw for k in ("ship", "transit", "在途", "入库")):
            return "in_transit"
        return "scheduled"

    def _normalize_inbound_detail(
        self, data: dict[str, Any], warehouse_code: str, list_status: Any = None
    ) -> Iterator[dict[str, Any]]:
        plan_no = str(data.get("inboundPlanOrderNo") or data.get("orderNo") or "")
        if not plan_no:
            return

        wh = resolve_warehouse_code(data.get("orgWarehouseCode") or warehouse_code)
        ship_date = _parse_date(data.get("actualShipDate"))
        stage = self._inbound_stage(data.get("inboundPlanOrderStatus") or list_status, ship_date)
        if stage == "received":
            return

        estimate = _parse_dt(data.get("estimateArriveTime") or data.get("estimateDeliveryDate"))
        container = (
            data.get("gp40Containerno")
            or data.get("gp20Containerno")
            or data.get("hq40Containerno")
        )

        items = data.get("planProductDetailParamList") or []
        for item in items:
            if not isinstance(item, dict):
                continue
            sku = item.get("sku")
            if not sku:
                continue
            plan_qty = int(item.get("qty") or item.get("planQty") or 0)
            received = int(item.get("qtyReceived") or 0)
            remaining = max(plan_qty - received, 0)
            if remaining <= 0:
                continue
            yield {
                "plan_no": plan_no,
                "sku": str(sku),
                "warehouse_code": wh,
                "quantity": remaining,
                "qty_received": received,
                "inbound_stage": stage,
                "estimate_arrive_at": estimate,
                "ship_date": ship_date,
                "container_no": container,
            }

    def _normalize_order(self, row: dict[str, Any], warehouse_code: str) -> dict[str, Any]:
        status = str(row.get("orderStatusEnum") or row.get("orderStatus") or "unknown").lower()
        packages = row.get("shipPackages") or []
        tracking = ""
        if packages and isinstance(packages[0], dict):
            tracking = packages[0].get("trackingNo") or packages[0].get("trackingNumber") or ""

        lines = []
        line_qty: dict[str, dict[str, Any]] = {}
        for item in row.get("productItems") or []:
            if not isinstance(item, dict):
                continue
            sku = item.get("sku")
            if not sku:
                continue
            sku = str(sku)
            qty = int(item.get("quantity") or 0)
            if sku in line_qty:
                line_qty[sku]["quantity"] += qty
            else:
                line_qty[sku] = {
                    "sku": sku,
                    "quantity": qty,
                    "product_name": item.get("productName") or item.get("name"),
                }
        lines = list(line_qty.values())

        return {
            "order_no": str(row.get("orderNo") or row.get("order_no") or ""),
            "platform_order_no": row.get("channelAccount") or row.get("platformOrderNo"),
            "tracking_no": tracking,
            "country": row.get("shipToCountry"),
            "channel": row.get("carrierCode") or row.get("shipServiceLevel"),
            "warehouse_code": resolve_warehouse_code(row.get("warehouseCode") or warehouse_code),
            "order_status": status,
            "paid_at": _parse_dt(row.get("paidAt")),
            "shipped_at": _parse_dt(row.get("shippedAt") or row.get("shipDate")),
            "lines": lines,
        }

    def _normalize_inbound_row(self, row: dict[str, Any], warehouse_code: str) -> Iterator[dict[str, Any]]:
        plan_no = str(row.get("orderNo") or row.get("inboundPlanOrderNo") or row.get("planNo") or "")
        if not plan_no:
            return

        status_raw = str(row.get("status") or row.get("orderStatus") or row.get("state") or "").lower()
        if any(k in status_raw for k in ("receive", "completed", "done", "closed")):
            stage = "received"
        elif any(k in status_raw for k in ("ship", "transit", "onway", "在途")):
            stage = "in_transit"
        else:
            stage = "scheduled"

        estimate = _parse_dt(
            row.get("estimateDeliveryDate")
            or row.get("estimateArriveTime")
            or row.get("estimateArriveDate")
        )
        ship_date = _parse_date(row.get("actualShipDate") or row.get("shipDate"))
        container = row.get("gp40Containerno") or row.get("gp20Containerno") or row.get("containerNo")

        items = row.get("planBatchItems") or row.get("items") or row.get("skuItems") or []
        if not items and row.get("sku"):
            items = [row]

        for item in items:
            if not isinstance(item, dict):
                continue
            sku = item.get("sku")
            if not sku:
                continue
            plan_qty = int(item.get("planQty") or item.get("qty") or item.get("quantity") or 0)
            received = int(item.get("qtyReceived") or item.get("receivedQty") or 0)
            remaining = max(plan_qty - received, 0)
            if remaining <= 0 and stage == "received":
                continue
            yield {
                "plan_no": plan_no,
                "sku": str(sku),
                "warehouse_code": row.get("orgWarehouseCode") or row.get("warehouseCode") or warehouse_code,
                "quantity": remaining or plan_qty,
                "qty_received": received,
                "inbound_stage": stage if remaining > 0 else "received",
                "estimate_arrive_at": estimate,
                "ship_date": ship_date,
                "container_no": container,
            }

    def _mock_orders(self, warehouse_code: str) -> Iterator[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        samples = [
            ("ORD-1001", "unshipped", "SKU-A", 3),
            ("ORD-1002", "shipped", "SKU-A", 2),
            ("ORD-1003", "delivered", "SKU-A", 5),
            ("ORD-1004", "unshipped", "SKU-B", 1),
            ("ORD-1005", "shipped", "SKU-B", 4),
        ]
        for order_no, status, sku, qty in samples:
            yield {
                "order_no": f"{warehouse_code}-{order_no}",
                "platform_order_no": f"AMZ-{order_no}",
                "tracking_no": f"TRK-{order_no}" if status != "unshipped" else "",
                "country": "US",
                "channel": "FEDEX",
                "warehouse_code": warehouse_code,
                "order_status": status,
                "paid_at": now - timedelta(days=10),
                "shipped_at": now - timedelta(days=3) if status != "unshipped" else None,
                "lines": [{"sku": sku, "quantity": qty, "product_name": sku}],
            }

    def _mock_inventory(self, warehouse_code: str) -> Iterator[dict[str, Any]]:
        data = [
            ("SKU-A", 120, 115),
            ("SKU-B", 40, 38),
            ("SKU-C", 8, 8),
        ]
        for sku, on_hand, avail in data:
            yield {
                "warehouse_code": warehouse_code,
                "sku": sku,
                "qty_on_hand": on_hand,
                "qty_available": avail,
                "product_name": sku,
            }

    def _mock_inbound(self, warehouse_code: str) -> Iterator[dict[str, Any]]:
        today = date.today()
        rows = [
            ("INB-001", "SKU-A", 200, "scheduled", today + timedelta(days=25)),
            ("INB-002", "SKU-B", 100, "in_transit", today + timedelta(days=12)),
            ("INB-003", "SKU-C", 50, "in_transit", today + timedelta(days=8)),
        ]
        for plan_no, sku, qty, stage, eta in rows:
            yield {
                "plan_no": f"{warehouse_code}-{plan_no}",
                "sku": sku,
                "warehouse_code": warehouse_code,
                "quantity": qty,
                "qty_received": 0,
                "inbound_stage": stage,
                "estimate_arrive_at": datetime.combine(eta, datetime.min.time(), tzinfo=timezone.utc),
                "ship_date": today - timedelta(days=5) if stage == "in_transit" else None,
                "container_no": "CONT123",
            }
