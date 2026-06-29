import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.config import get_settings
from app.database import SessionLocal
from app.services.daily_report_service import run_daily_report
from app.services.sync_service import run_sync

logger = logging.getLogger(__name__)


def _scheduled_sync():
    settings = get_settings()
    db = SessionLocal()
    try:
        run_sync(db, settings)
    except Exception:
        logger.exception("Scheduled sync failed")
    finally:
        db.close()


def _scheduled_daily_report():
    settings = get_settings()
    db = SessionLocal()
    try:
        run_daily_report(db, settings)
    except Exception:
        logger.exception("Scheduled daily report failed")
    finally:
        db.close()


def start_scheduler() -> BackgroundScheduler:
    settings = get_settings()
    scheduler = BackgroundScheduler(timezone=settings.tz)

    scheduler.add_job(
        _scheduled_sync,
        IntervalTrigger(minutes=15),
        id="auto_sync",
        replace_existing=True,
    )
    scheduler.add_job(
        _scheduled_daily_report,
        CronTrigger(hour=settings.ai_report_cron_hour, minute=settings.ai_report_cron_minute, timezone=settings.tz),
        id="morning_ai_report",
        replace_existing=True,
    )
    scheduler.start()
    logger.info(
        "Scheduler started (24h sync): sync %02d:%02d %s | DeepSeek report %02d:%02d %s",
        settings.sync_cron_hour,
        settings.sync_cron_minute,
        settings.tz,
        settings.ai_report_cron_hour,
        settings.ai_report_cron_minute,
        settings.tz,
    )
    return scheduler
