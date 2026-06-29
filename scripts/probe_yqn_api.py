"""Deep probe YQN API — print raw responses for troubleshooting."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402

settings = get_settings()
BASE = settings.yqn_api_base.rstrip("/")
KEY = settings.yqn_api_key
HEADERS = {"x-api-key": KEY, "Content-Type": "application/json"}


def pp(label: str, payload: dict) -> None:
    print(f"\n=== {label} ===")
    print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])


def main() -> int:
    if not KEY:
        print("ERROR: YQN_API_KEY not set")
        return 1

    with httpx.Client(timeout=90.0) as client:
        # 1. List warehouses (official way to get correct codes)
        for method in ("GET", "POST"):
            try:
                r = client.request(method, f"{BASE}/v1/warehouse/findAll", headers=HEADERS)
                pp(f"warehouse/findAll [{method}] status={r.status_code}", r.json())
            except Exception as exc:
                print(f"warehouse/findAll [{method}] error: {exc}")

        wh_list = settings.warehouse_codes()
        wh = wh_list[0] if wh_list else ""

        # 2. Inventory — try page 0 and page 1, with/without warehouse filter
        inv_bodies = [
            {"page": 0, "size": 10},
            {"page": 1, "size": 10},
            {"page": 1, "size": 10, "orgWarehouseCode": wh},
            {"pageNum": 1, "pageSize": 10, "orgWarehouseCode": wh},
            {"page": 1, "size": 10, "warehouseCode": wh},
        ]
        for body in inv_bodies:
            try:
                r = client.post(f"{BASE}/v1/inventory/batchList", headers=HEADERS, json=body)
                data = r.json()
                content = (data.get("data") or {}).get("content") or []
                pp(
                    f"inventory/batchList body={body} status={r.status_code} "
                    f"code={data.get('code')} msg={data.get('message')} rows={len(content)}",
                    data,
                )
            except Exception as exc:
                print(f"inventory error body={body}: {exc}")

        # 3. Orders — GET form vs POST form vs POST json
        end = datetime.now(timezone.utc)
        begin = end - timedelta(days=30)
        form = {
            "page": "1",
            "rows": "10",
            "warehouseCode": wh,
            "beginDateTime": begin.strftime("%Y-%m-%d %H:%M:%S"),
            "endDateTime": end.strftime("%Y-%m-%d %H:%M:%S"),
        }
        for label, kwargs in [
            ("GET+form", {"method": "GET", "data": form, "headers": {"x-api-key": KEY}}),
            ("POST+form", {"method": "POST", "data": form, "headers": {"x-api-key": KEY}}),
            ("POST+json", {"method": "POST", "json": {**form, "page": 1, "rows": 10}, "headers": HEADERS}),
        ]:
            try:
                r = client.request(f"{BASE}/v1/saleOrder/findByPage", **kwargs)
                data = r.json()
                content = data.get("data") or data.get("content") or []
                if isinstance(content, dict):
                    content = content.get("content") or content.get("list") or []
                pp(
                    f"saleOrder/findByPage [{label}] status={r.status_code} "
                    f"code={data.get('code')} msg={data.get('message')} rows={len(content) if isinstance(content, list) else '?'}",
                    data if isinstance(data, dict) else {"raw": str(data)},
                )
            except Exception as exc:
                print(f"orders [{label}] error: {exc}")

        # 4. Orders without warehouse filter
        form_no_wh = {k: v for k, v in form.items() if k != "warehouseCode"}
        try:
            r = client.request("GET", f"{BASE}/v1/saleOrder/findByPage", headers={"x-api-key": KEY}, data=form_no_wh)
            data = r.json()
            pp(f"saleOrder/findByPage [no warehouse] status={r.status_code}", data)
        except Exception as exc:
            print(f"orders no-wh error: {exc}")

        # 5. Inbound plans
        for path in ("/v1/inbound/findByPage", "/v1/inboundPlan/findByPage"):
            body = {"page": 1, "size": 10, "orgWarehouseCode": wh, "warehouseCode": wh}
            try:
                r = client.post(f"{BASE}{path}", headers=HEADERS, json=body)
                data = r.json()
                pp(f"{path} status={r.status_code} code={data.get('code')} msg={data.get('message')}", data)
            except Exception as exc:
                print(f"{path} error: {exc}")

        # 6. Product list (sanity check — does key have any data permission?)
        try:
            r = client.post(
                f"{BASE}/v1/product/findPage",
                headers=HEADERS,
                json={"pageNum": 1, "pageSize": 10},
            )
            data = r.json()
            content = (data.get("data") or {}).get("content") or []
            pp(
                f"product/findPage status={r.status_code} code={data.get('code')} rows={len(content)}",
                data,
            )
        except Exception as exc:
            print(f"product error: {exc}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
