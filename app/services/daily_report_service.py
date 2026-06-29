"""Generate daily stock planning report via DeepSeek."""

from __future__ import annotations

import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import DailyReport
from app.services.deepseek_config_service import get_deepseek_config
from app.services.deepseek_service import generate_stock_report_text
from app.services.report_summary_service import build_stock_alert_summaries
from app.services.stock_planning_service import stock_plan_summary

logger = logging.getLogger(__name__)


def _beijing_today(settings: Settings) -> date:
    return datetime.now(ZoneInfo(settings.tz)).date()


def run_daily_report(db: Session, settings: Settings | None = None, force: bool = False) -> DailyReport:
    settings = settings or get_settings()
    report_date = _beijing_today(settings)
    date_str = report_date.isoformat()

    existing = db.scalar(
        select(DailyReport).where(DailyReport.report_date == report_date).order_by(DailyReport.id.desc()).limit(1)
    )
    if existing and existing.status == "success" and not force:
        return existing

    summaries = build_stock_alert_summaries(db)
    summary_stats = stock_plan_summary(db, settings)
    report = DailyReport(
        report_date=report_date,
        abnormal_count=len(summaries),
        summary_input=summaries,
        status="running",
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    if not summaries:
        report.report_text = (
            f"## {date_str} 备货计划日报\n\n"
            f"共 {summary_stats['total_skus']} 个 SKU，当前无红/黄预警。"
        )
        report.status = "success"
        db.commit()
        return report

    if not settings.deepseek_enabled or not get_deepseek_config(db).api_key:
        lines = [f"## {date_str} 备货计划日报", "", f"预警 SKU：{len(summaries)}（未配置 DeepSeek，以下为规则摘要）", ""]
        for s in summaries[:15]:
            lines.append(
                f"- [{s['alert'].upper()}] {s['sku']} @ {s['warehouse']} "
                f"可售{s['sellable']} 可售天数{s['days_cover']}"
            )
        report.report_text = "\n".join(lines)
        report.status = "skipped"
        db.commit()
        return report

    try:
        cfg = get_deepseek_config(db)
        text, meta = generate_stock_report_text(cfg, summaries, date_str)
        report.report_text = text
        report.status = "success"
        report.model = meta.get("model")
        report.tokens_used = meta.get("tokens_used")
        report.error_message = None
        db.commit()
    except Exception as exc:
        report.status = "failed"
        report.error_message = str(exc)
        db.commit()
        logger.exception("Daily report failed")
        raise

    return report
