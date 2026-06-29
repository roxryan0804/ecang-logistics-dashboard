"""Merge multi-part SKUs (e.g. PREFIX-1/4 ... PREFIX-4/4, PREFIX-1-2 ... PREFIX-2-2) into one logical SKU.



合并后各数量字段 = 分件之和 / 子SKU数（均值聚合），而非 min。

"""



from __future__ import annotations



import re



_PART_SLASH = re.compile(r"-(\d+)/(\d+)(?:-(.+))?$")

_PART_DASH = re.compile(r"-(\d)-(\d)(?:-(US|L-US|R-US))?$")





def _merge_key_from_match(sku: str, m: re.Match) -> tuple[str, int] | None:

    part, total = int(m.group(1)), int(m.group(2))

    if total < 2 or part < 1 or part > total:

        return None

    prefix = sku[: m.start()]

    tail = (m.group(3) or "").strip()

    variant = ""

    if tail:

        if tail.upper() == "US":

            variant = ""

        elif tail.upper().endswith("-US"):

            mid = tail[:-3]

            variant = mid if mid else ""

        else:

            variant = tail

    merge_key = f"{prefix}-{variant}" if variant else prefix

    return merge_key, total





def _parse_part_suffix(sku: str) -> tuple[str, int] | None:

    text = sku.strip()

    m = _PART_SLASH.search(text)

    if m:

        parsed = _merge_key_from_match(text, m)

        if parsed:

            return parsed

    m = _PART_DASH.search(text)

    if m:

        return _merge_key_from_match(text, m)

    return None





def sku_merge_key(sku: str) -> str | None:

    parsed = _parse_part_suffix(sku)

    return parsed[0] if parsed else None





def merge_display_sku(merge_key: str, parts: list[str]) -> str:

    totals: set[int] = set()

    for p in parts:

        parsed = _parse_part_suffix(p)

        if parsed:

            totals.add(parsed[1])

    n = max(totals) if totals else len(parts)

    return f"{merge_key}（{n}件套装）"





def _avg_field(items: list[dict], field: str, n: int) -> int:

    values = [i.get(field, 0) or 0 for i in items]

    total = sum(values)

    return int(round(total / n)) if n > 0 and total > 0 else 0





def merge_stock_plans(plans: list[dict]) -> list[dict]:

    standalone: list[dict] = []

    groups: dict[tuple[str | None, str], list[dict]] = {}



    for p in plans:

        key = sku_merge_key(p["sku"])

        if not key:

            standalone.append(p)

            continue

        gk = (p.get("warehouse_code"), key)

        groups.setdefault(gk, []).append(p)



    merged: list[dict] = []

    avg_fields = (

        "qty_on_hand",

        "qty_available",

        "qty_reserved_unshipped",

        "qty_sellable",

        "qty_inbound_scheduled",

        "qty_inbound_in_transit",

        "qty_in_production_manual",

        "qty_customer_in_transit",

    )



    for (wh, merge_key), items in groups.items():

        if len(items) == 1:

            item = {**items[0], "is_merged": False, "merge_key": merge_key, "component_skus": [items[0]["sku"]]}

            merged.append(item)

            continue



        items = sorted(items, key=lambda x: x["sku"])

        base = {**items[0]}

        base["sku"] = merge_display_sku(merge_key, [i["sku"] for i in items])

        base["merge_key"] = merge_key

        base["is_merged"] = True

        base["component_skus"] = [i["sku"] for i in items]

        n = len(items)



        for field in avg_fields:

            base[field] = _avg_field(items, field, n)



        base["daily_sales_avg"] = round(max(i.get("daily_sales_avg", 0) or 0 for i in items), 2)

        base["sales_last_15d"] = max(i.get("sales_last_15d", 0) or 0 for i in items)



        notes = [i["daily_sales_note"] for i in items if i.get("daily_sales_note")]

        if notes:

            base["daily_sales_note"] = "；".join(dict.fromkeys(notes))



        sellable = base["qty_sellable"]

        daily = base["daily_sales_avg"]

        base["days_of_cover"] = round(sellable / daily, 1) if daily > 0 else None



        if daily > 0 and sellable >= 0:

            from datetime import date, timedelta

            base["estimated_stockout_date"] = (date.today() + timedelta(days=int(sellable / daily))).isoformat()

        else:

            base["estimated_stockout_date"] = None



        dates = [i.get("next_arrival_date") for i in items if i.get("next_arrival_date")]

        base["next_arrival_date"] = min(dates) if dates else None



        base["alert_level"] = None

        base["alert_message"] = None



        merged.append(base)



    return sorted(standalone + merged, key=lambda x: (re.sub(r"^(SZ|MBS|YQN)-", "", str(x["sku"] or ""), flags=re.I), str(x.get("warehouse_code") or "")))

