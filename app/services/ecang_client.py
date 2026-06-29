"""Ecang ERP Open API client with mock mode for local development."""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

# Common response field aliases from Ecang / logistics APIs
FIELD_MAP = {
    "order_no": ("order_no", "order_code", "orderCode", "refrence_no", "reference_no"),
    "platform_order_no": ("platform_order_no", "platformOrderNo", "sale_order_code", "platform_no"),
    "tracking_no": ("tracking_no", "tracking_number", "trackingNumber", "shipping_method_no"),
    "country": ("country", "country_code", "countryCode", "consignee_country"),
    "channel": ("channel", "shipping_method", "shippingMethod", "carrier_name", "logistics_channel"),
    "warehouse": ("warehouse", "warehouse_code", "warehouseCode", "warehouse_name"),
    "logistics_status": ("logistics_status", "order_status", "status", "track_status", "shipping_status"),
    "latest_track_content": ("latest_track_content", "track_content", "last_track", "track_last_event"),
    "latest_track_at": ("latest_track_at", "track_update_time", "last_track_time", "updated_at"),
    "shipped_at": ("shipped_at", "date_shipping", "ship_time", "shipping_time"),
    "ecang_updated_at": ("updated_at", "update_time", "modify_time"),
}


def _pick(row: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def normalize_row(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for target, aliases in FIELD_MAP.items():
        out[target] = _pick(row, *aliases)
    return out


def _parse_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(text[:19], fmt[: len(text) if len(text) < 19 else 19])
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


class EcangClient:
    def __init__(self, settings: Settings):
        self.settings = settings

    def _sign(self, payload: dict[str, str]) -> str:
        ordered_keys = [
            "app_key",
            "biz_content",
            "charset",
            "interface_method",
            "nonce_str",
            "service_id",
            "sign_type",
            "timestamp",
            "version",
        ]
        secret = self.settings.ecang_app_secret
        raw = secret + "".join(f"{k}{payload[k]}" for k in ordered_keys if k in payload) + secret
        return hashlib.md5(raw.encode("utf-8")).hexdigest().upper()

    def _build_request(self, biz_content: dict[str, Any]) -> dict[str, str]:
        biz_json = json.dumps(biz_content, ensure_ascii=False, separators=(",", ":"))
        payload = {
            "app_key": self.settings.ecang_app_key,
            "service_id": self.settings.ecang_service_id,
            "interface_method": self.settings.ecang_interface_method,
            "biz_content": biz_json,
            "charset": "UTF-8",
            "sign_type": "MD5",
            "timestamp": str(int(datetime.now(timezone.utc).timestamp() * 1000)),
            "nonce_str": uuid.uuid4().hex,
            "version": "1.0.0",
        }
        payload["sign"] = self._sign(payload)
        return payload

    def fetch_logistics_pages(
        self,
        *,
        updated_since: datetime | None = None,
    ) -> Iterator[list[dict[str, Any]]]:
        if self.settings.ecang_mock:
            yield from self._mock_pages(updated_since)
            return

        page = 1
        page_size = self.settings.ecang_page_size
        while True:
            biz: dict[str, Any] = {"page": page, "page_size": page_size}
            if updated_since:
                biz["update_time_from"] = updated_since.strftime("%Y-%m-%d %H:%M:%S")
            body = self._build_request(biz)
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(self.settings.ecang_api_url, data=body)
                resp.raise_for_status()
                payload = resp.json()

            data = payload.get("data") or payload.get("biz_content") or payload.get("result") or []
            if isinstance(data, str):
                data = json.loads(data)
            if isinstance(data, dict):
                data = data.get("data") or data.get("list") or data.get("rows") or []

            rows = [normalize_row(row) for row in data if isinstance(row, dict)]
            if not rows:
                break
            yield rows

            total = payload.get("total") or payload.get("total_count")
            if total is not None and page * page_size >= int(total):
                break
            if len(rows) < page_size:
                break
            page += 1

    def _mock_pages(self, updated_since: datetime | None) -> Iterator[list[dict[str, Any]]]:
        now = datetime.now(timezone.utc)
        base = [
            {
                "order_no": "EC-20260624-001",
                "platform_order_no": "AMZ-111-222",
                "tracking_no": "TRK10001",
                "country": "UK",
                "channel": "DX",
                "warehouse": "UKFQ2",
                "logistics_status": "In Transit",
                "latest_track_content": "Arrived at hub",
                "latest_track_at": (now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S"),
                "shipped_at": (now - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S"),
            },
            {
                "order_no": "EC-20260624-002",
                "platform_order_no": "AMZ-333-444",
                "tracking_no": "TRK10002",
                "country": "DE",
                "channel": "DHL",
                "warehouse": "DEFRA1",
                "logistics_status": "Delivered",
                "latest_track_content": "Delivered",
                "latest_track_at": now.strftime("%Y-%m-%d %H:%M:%S"),
                "shipped_at": (now - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S"),
            },
            {
                "order_no": "EC-20260624-003",
                "platform_order_no": "AMZ-555-666",
                "tracking_no": "TRK10003",
                "country": "US",
                "channel": "USPS",
                "warehouse": "USLAX1",
                "logistics_status": "Customs Clearance",
                "latest_track_content": "Held in customs",
                "latest_track_at": (now - timedelta(days=6)).strftime("%Y-%m-%d %H:%M:%S"),
                "shipped_at": (now - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S"),
            },
            {
                "order_no": "EC-20260624-004",
                "platform_order_no": "AMZ-777-888",
                "tracking_no": "TRK10004",
                "country": "FR",
                "channel": "Colissimo",
                "warehouse": "FRPAR1",
                "logistics_status": "Exception",
                "latest_track_content": "Delivery failed",
                "latest_track_at": (now - timedelta(days=8)).strftime("%Y-%m-%d %H:%M:%S"),
                "shipped_at": (now - timedelta(days=16)).strftime("%Y-%m-%d %H:%M:%S"),
            },
            {
                "order_no": "EC-20260624-005",
                "platform_order_no": "AMZ-999-000",
                "tracking_no": "TRK10005",
                "country": "UK",
                "channel": "Evri",
                "warehouse": "UKFQ2",
                "logistics_status": "Returned",
                "latest_track_content": "Returned to sender",
                "latest_track_at": (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S"),
                "shipped_at": (now - timedelta(days=20)).strftime("%Y-%m-%d %H:%M:%S"),
            },
        ]
        parsed = []
        for row in base:
            item = normalize_row(row)
            for key in ("latest_track_at", "shipped_at", "ecang_updated_at"):
                item[key] = _parse_dt(item.get(key))
            if updated_since and item.get("latest_track_at") and item["latest_track_at"] < updated_since:
                continue
            parsed.append(item)
        yield parsed


def parse_datetimes(row: dict[str, Any]) -> dict[str, Any]:
    for key in ("latest_track_at", "shipped_at", "ecang_updated_at"):
        row[key] = _parse_dt(row.get(key))
    return row
