"""DeepSeek settings + integration API catalog."""

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import (
    ApiEndpointDoc,
    ChatCompletionRequest,
    ChatCompletionResponse,
    DeepSeekSettingsIn,
    DeepSeekSettingsOut,
    DeepSeekTestResult,
)
from app.services.deepseek_config_service import (
    deepseek_config_public,
    get_deepseek_config,
    save_deepseek_config,
)
from app.services.deepseek_service import chat_completion, test_connection

router = APIRouter(prefix="/api/settings", tags=["settings"])

INTEGRATION_ENDPOINTS = [
    ApiEndpointDoc(
        method="POST",
        path="/api/ai/chat",
        description="网页 AI 小助手：基于看板数据回答问题",
        body_example={"message": "哪些 SKU 需要马上生产？"},
    ),
    ApiEndpointDoc(
        method="POST",
        path="/api/ai/completions",
        description="OpenAI 兼容接口：转发至 DeepSeek（供外部脚本/工具接入）",
        body_example={
            "messages": [{"role": "user", "content": "分析今日备货风险"}],
            "max_tokens": 1000,
        },
    ),
    ApiEndpointDoc(
        method="POST",
        path="/api/ai/daily-report/generate",
        description="手动触发 DeepSeek 备货日报",
        body_example=None,
        query="?force=true",
    ),
    ApiEndpointDoc(
        method="GET",
        path="/api/ai/daily-report/latest",
        description="获取最新 DeepSeek 日报",
        body_example=None,
    ),
    ApiEndpointDoc(
        method="GET",
        path="/api/stock/plans",
        description="备货计划数据（SKU×仓，含红/黄预警）",
        body_example=None,
        query="?alert_only=true",
    ),
    ApiEndpointDoc(
        method="POST",
        path="/api/sync/run",
        description="手动触发运去哪 24h 同步",
        body_example=None,
    ),
]


@router.get("/deepseek", response_model=DeepSeekSettingsOut)
def get_deepseek_settings(db: Session = Depends(get_db)):
    pub = deepseek_config_public(db)
    return DeepSeekSettingsOut(**pub, endpoints=INTEGRATION_ENDPOINTS)


@router.put("/deepseek", response_model=DeepSeekSettingsOut)
def update_deepseek_settings(body: DeepSeekSettingsIn, db: Session = Depends(get_db)):
    payload = body.model_dump(exclude_unset=True)
    if "api_key" in payload and not payload["api_key"]:
        payload.pop("api_key")
    save_deepseek_config(db, payload)
    pub = deepseek_config_public(db)
    return DeepSeekSettingsOut(**pub, endpoints=INTEGRATION_ENDPOINTS)


@router.post("/deepseek/test", response_model=DeepSeekTestResult)
def test_deepseek_settings(body: DeepSeekSettingsIn | None = Body(default=None), db: Session = Depends(get_db)):
    if body:
        cfg = get_deepseek_config(db)
        data = body.model_dump(exclude_unset=True)
        if data.get("api_key"):
            cfg = type(cfg)(
                api_key=data["api_key"],
                api_url=data.get("api_url") or cfg.api_url,
                model=data.get("model") or cfg.model,
                max_tokens=int(data.get("max_tokens") or cfg.max_tokens),
                enabled=data.get("enabled") if data.get("enabled") is not None else cfg.enabled,
                source="test",
            )
    else:
        cfg = get_deepseek_config(db)

    try:
        result = test_connection(cfg)
        return DeepSeekTestResult(status="ok", message=result.get("reply", "OK"), model=result.get("model"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/endpoints", response_model=list[ApiEndpointDoc])
def list_integration_endpoints():
    return INTEGRATION_ENDPOINTS
