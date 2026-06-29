"""Daily sync entrypoint — delegates to Yunquna client."""

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import SyncLog
from app.services.yqn_sync_service import run_sync as run_yqn_sync


def run_sync(db: Session, settings: Settings | None = None, *, force_full: bool = False) -> SyncLog:
    return run_yqn_sync(db, settings or get_settings(), force_full=force_full)
