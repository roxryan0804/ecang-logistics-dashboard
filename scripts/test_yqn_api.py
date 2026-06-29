"""Quick test: verify YQN API key + endpoints return real data."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.services.yqn_client import YqnClient


def main() -> int:
    settings = get_settings()
    if settings.yqn_mock:
        print("ERROR: YQN_MOCK is still true — set YQN_MOCK=false in .env")
        return 1
    if not settings.yqn_api_key:
        print("ERROR: YQN_API_KEY not set")
        return 1

    client = YqnClient(settings)
    wh = settings.warehouse_codes()[0]
    print(f"Testing warehouse: {wh}")
    print(f"API base: {settings.yqn_api_base}")

    inv_count = 0
    for row in client.fetch_inventory(wh):
        inv_count += 1
        if inv_count <= 3:
            print("INVENTORY sample:", json.dumps(row, ensure_ascii=False, default=str))
    print(f"Inventory rows: {inv_count}")

    end = datetime.now(timezone.utc)
    begin = end - timedelta(days=7)
    order_count = 0
    for row in client.fetch_orders(warehouse_code=wh, begin=begin, end=end):
        order_count += 1
        if order_count <= 2:
            print("ORDER sample:", json.dumps({k: v for k, v in row.items() if k != "lines"}, ensure_ascii=False, default=str))
    print(f"Orders (last 7 days): {order_count}")

    inbound_count = 0
    for row in client.fetch_inbound_plans(wh):
        inbound_count += 1
        if inbound_count <= 2:
            print("INBOUND sample:", json.dumps(row, ensure_ascii=False, default=str))
    print(f"Inbound plan rows: {inbound_count}")

    if inv_count == 0 and order_count == 0:
        print("WARN: no data returned — check warehouse code or API permissions")
        return 2
    print("OK: YQN real API connected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
