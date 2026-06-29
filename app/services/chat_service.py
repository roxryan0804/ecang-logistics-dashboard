"""AI chat assistant — answers questions using synced dashboard data."""

from __future__ import annotations

import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import SyncLog
from app.services.deepseek_config_service import get_deepseek_config
from app.services.deepseek_service import generate_chat_reply
from app.services.stock_planning_service import compute_stock_plans, stock_plan_summary


def build_chat_context(db: Session) -> str:
    summary = stock_plan_summary(db)
    last_sync = db.scalar(select(func.max(SyncLog.finished_at)).where(SyncLog.status == "success"))
    plans = compute_stock_plans(db)

    all_red = sorted(
        [p for p in plans if p["alert_level"] == "red"],
        key=lambda x: (x.get("days_of_cover") or 999),
    )
    all_yellow = [p for p in plans if p["alert_level"] == "yellow"]

    wh_red = {}
    wh_yellow = {}
    wh_green = {}
    wh_total = {}
    for p in plans:
        wh = p.get("warehouse_code") or "?"
        wh_total[wh] = wh_total.get(wh, 0) + 1
        key = p["alert_level"]
        bucket = {"red": wh_red, "yellow": wh_yellow, "green": wh_green}[p["alert_level"]]
        bucket[wh] = bucket.get(wh, 0) + 1

    # 自然语言格式的上下文（比 JSON 更省 token，AI 更好理解）
    lines = [
        f"【同步信息】最后同步 {last_sync}。每24小时自动同步（00:00北京）。数据源：运去哪实时API。",
        "",
        f"【概览】共{summary['total_skus']}个SKU，红{summary['red_count']}黄{summary['yellow_count']}绿{summary['green_count']}",
        f"可售{summary['total_sellable']}件，在途{summary['total_in_transit']}件，生产中{summary['total_in_production_manual']}件",
        "",
        "【仓库分布】",
    ]
    for wh in sorted(wh_total.keys()):
        lines.append(
            f"  {wh}: 共{wh_total[wh]}SKU 红{wh_red.get(wh,0)}黄{wh_yellow.get(wh,0)}绿{wh_green.get(wh,0)}"
        )
    lines.append("")

    if all_red:
        lines.append(f"【红色预警 SKU 列表（按紧迫排序）】共{len(all_red)}个")
        for p in all_red[:30]:  # 只给前30个最紧急的
            cover = p.get("days_of_cover")
            cover_str = f"可售天数={cover}" if cover is not None else "无销量历史"
            inbound = (p.get("qty_inbound_scheduled") or 0) + (p.get("qty_inbound_in_transit") or 0)
            prod = p.get("qty_in_production_manual") or 0
            extra = []
            if inbound: extra.append(f"在途{inbound}")
            if prod: extra.append(f"生产中{prod}")
            if p.get("next_arrival_date"): extra.append(f"到货{p['next_arrival_date']}")
            extra_str = f" ({', '.join(extra)})" if extra else ""
            lines.append(
                f"  {p['sku']} @ {p.get('warehouse_code','?')} 可售{p['qty_sellable']} 日均销{p['daily_sales_avg']} {cover_str}{extra_str}"
            )
        lines.append(f"  ... 还有{len(all_red)-30}个红色预警SKU未列出")
        lines.append("")

    if all_yellow:
        lines.append(f"【黄色预警 SKU】共{len(all_yellow)}个")
        for p in all_yellow:
            cover = p.get("days_of_cover")
            cover_str = f"可售天数={cover}" if cover is not None else "无销量历史"
            lines.append(f"  {p['sku']} @ {p.get('warehouse_code','?')} 可售{p['qty_sellable']} {cover_str}")
        lines.append("")

    lines.append("【预警规则】")
    lines.append("  红色警戒：可售<85天 或 可售<6件")
    lines.append("  黄色警戒：可售<100天")
    lines.append("  安全周期：生产20天+海运15天=35天")

    return "\n".join(lines)


def run_chat(db: Session, user_message: str) -> tuple[str, dict]:
    config = get_deepseek_config(db)
    if not config.enabled or not config.api_key:
        return (
            "AI 小助手尚未配置 DeepSeek API Key。请点击右上角「API 接口」填写并保存。",
            {},
        )
    return generate_chat_reply(config, build_chat_context(db), user_message)
