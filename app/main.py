import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.ai_routes import router as ai_router
from app.api.routes import router as api_router
from app.api.settings_routes import router as settings_router
from app.config import get_settings
from app.database import Base, engine
from app.scheduler import start_scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    s = get_settings()
    mode = "MOCK" if s.yqn_mock else "YQN LIVE"
    logging.getLogger(__name__).info(
        "Data source: %s | warehouses=%s | DeepSeek=%s",
        mode,
        s.yqn_warehouses,
        "on" if s.deepseek_api_key else "off",
    )
    start_scheduler()
    yield


app = FastAPI(title="深圳探匠备货计划看板 · 运去哪", version="0.2.0", lifespan=lifespan)
app.include_router(api_router)
app.include_router(ai_router)
app.include_router(settings_router)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")
