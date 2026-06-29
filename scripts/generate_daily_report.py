"""CLI: python -m scripts.generate_daily_report"""

from app.database import Base, SessionLocal, engine
from app.services.daily_report_service import run_daily_report


def main():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        report = run_daily_report(db)
        print(f"report {report.report_date} status={report.status} abnormal={report.abnormal_count}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
