"""DeepSeek daily report + AI chat + completions proxy."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import DailyReport
from app.schemas import (
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatRequest,
    ChatResponse,
    DailyReportGenerateResult,
    DailyReportOut,
)
from app.services.chat_service import run_chat
from app.services.daily_report_service import run_daily_report
from app.services.deepseek_config_service import get_deepseek_config
from app.services.deepseek_service import chat_completion

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/daily-report/latest", response_model=DailyReportOut)
def get_latest_daily_report(db: Session = Depends(get_db)):
    report = db.scalar(select(DailyReport).order_by(DailyReport.report_date.desc(), DailyReport.id.desc()).limit(1))
    if not report:
        raise HTTPException(status_code=404, detail="No daily report yet")
    return report


@router.get("/daily-report/by-date", response_model=DailyReportOut)
def get_daily_report_by_date(report_date: date = Query(...), db: Session = Depends(get_db)):
    report = db.scalar(
        select(DailyReport)
        .where(DailyReport.report_date == report_date)
        .order_by(DailyReport.id.desc())
        .limit(1)
    )
    if not report:
        raise HTTPException(status_code=404, detail="Report not found for date")
    return report


@router.post("/daily-report/generate", response_model=DailyReportGenerateResult)
def trigger_daily_report(force: bool = False, db: Session = Depends(get_db)):
    settings = get_settings()
    report = run_daily_report(db, settings, force=force)
    return DailyReportGenerateResult(
        status=report.status,
        abnormal_count=report.abnormal_count,
        report_date=report.report_date,
        message=report.error_message or "ok",
    )


@router.post("/chat", response_model=ChatResponse)
def chat_assistant(body: ChatRequest, db: Session = Depends(get_db)):
    reply, meta = run_chat(db, body.message.strip())
    return ChatResponse(reply=reply, model=meta.get("model"))


@router.post("/completions", response_model=ChatCompletionResponse)
def completions_proxy(body: ChatCompletionRequest, db: Session = Depends(get_db)):
    """OpenAI 兼容 Chat Completions — 使用已保存的 DeepSeek 配置转发请求。"""
    config = get_deepseek_config(db)
    if body.model:
        config = type(config)(**{**config.__dict__, "model": body.model})
    try:
        messages = [m.model_dump() for m in body.messages]
        content, meta = chat_completion(
            config,
            messages=messages,
            max_tokens=body.max_tokens,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ChatCompletionResponse(
        content=content,
        model=meta.get("model"),
        tokens_used=meta.get("tokens_used"),
    )
