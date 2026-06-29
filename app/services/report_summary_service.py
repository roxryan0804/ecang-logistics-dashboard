"""Build compressed summaries for DeepSeek daily report."""

from sqlalchemy.orm import Session

from app.services.stock_planning_service import compute_stock_plans


def build_stock_alert_summaries(db: Session, limit: int = 30) -> list[dict]:
    plans = compute_stock_plans(db)
    alerts = [p for p in plans if p["alert_level"] in ("red", "yellow")]
    alerts.sort(key=lambda x: (0 if x["alert_level"] == "red" else 1, x.get("days_of_cover") or 999))
    summaries = []
    for p in alerts[:limit]:
        summaries.append(
            {
                "sku": p["sku"],
                "warehouse": p["warehouse_code"],
                "alert": p["alert_level"],
                "sellable": p["qty_sellable"],
                "days_cover": p["days_of_cover"],
                "daily_sales": p["daily_sales_avg"],
                "inbound_scheduled": p["qty_inbound_scheduled"],
                "inbound_transit": p["qty_inbound_in_transit"],
                "in_production_manual": p["qty_in_production_manual"],
                "next_arrival": p["next_arrival_date"],
                "stockout_date": p["estimated_stockout_date"],
            }
        )
    return summaries
