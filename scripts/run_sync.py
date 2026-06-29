from app.database import Base, SessionLocal, engine
from app.services.sync_service import run_sync


def main():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        log = run_sync(db)
        print(f"sync {log.status}: fetched={log.fetched} inserted={log.inserted} updated={log.updated}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
