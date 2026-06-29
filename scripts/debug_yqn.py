"""Debug YQN API request formats (reads key from .env)."""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
KEY = os.getenv("YQN_API_KEY", "")
BASE = os.getenv("YQN_API_BASE", "https://hwc-open-api.yqn.com").rstrip("/")
WH = os.getenv("YQN_WAREHOUSES", "YUNQUNAWEST_BCF_CA_US").split(",")[0].strip()

if not KEY:
    print("YQN_API_KEY not set")
    sys.exit(1)

end = datetime.now(timezone.utc)
begin = end - timedelta(days=7)


def try_call(name, method, path, **kwargs):
    url = BASE + path
    headers = kwargs.pop("headers", {"x-api-key": KEY})
    try:
        with httpx.Client(timeout=30) as c:
            r = c.request(method, url, headers=headers, **kwargs)
        body = r.text[:600].replace(KEY, "***")
        print(f"\n=== {name} {method} {path} => {r.status_code} ===")
        print(body)
    except Exception as e:
        print(f"\n=== {name} FAILED: {e} ===")


try_call("inv page1", "POST", "/v1/inventory/batchList", json={"page": 1, "size": 5, "orgWarehouseCode": WH})
try_call("inv pageNum", "POST", "/v1/inventory/batchList", json={"pageNum": 1, "pageSize": 5, "orgWarehouseCode": WH})

form = {
    "page": "1",
    "rows": "10",
    "warehouseCode": WH,
    "beginDateTime": begin.strftime("%Y-%m-%d %H:%M:%S"),
    "endDateTime": end.strftime("%Y-%m-%d %H:%M:%S"),
}
try_call("orders GET params", "GET", "/v1/saleOrder/findByPage", params=form)
try_call("orders POST form", "POST", "/v1/saleOrder/findByPage", data=form)
try_call(
    "orders POST json",
    "POST",
    "/v1/saleOrder/findByPage",
    json={
        "page": 1,
        "rows": 10,
        "warehouseCode": WH,
        "beginDateTime": form["beginDateTime"],
        "endDateTime": form["endDateTime"],
    },
    headers={"x-api-key": KEY, "Content-Type": "application/json"},
)
