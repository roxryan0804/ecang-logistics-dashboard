from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg2://logistics:logistics@localhost:5432/logistics"

    # Yunquna (运去哪) HWC Open API
    yqn_api_base: str = "https://hwc-open-api.yqn.com"
    yqn_api_key: str = ""
    yqn_warehouses: str = "BCF_CA_US,CMP_GA_US"
    yqn_page_size: int = 100
    yqn_mock: bool = True
    yqn_sync_lookback_days: int = 90

    # Stock planning
    demand_window_days: int = 30
    alert_red_days: int = 85
    alert_yellow_days: int = 100
    alert_min_sellable: int = 6
    recent_zero_sales_days: int = 15
    production_lead_days: int = 20
    shipping_lead_days: int = 15

    rule_no_update_days: int = 7
    rule_customs_stale_days: int = 5
    rule_unsigned_ship_days: int = 15

    # Scheduler — once per 24h (Asia/Beijing)
    sync_cron_hour: int = 0
    sync_cron_minute: int = 0
    ai_report_cron_hour: int = 8
    ai_report_cron_minute: int = 0
    tz: str = "Asia/Shanghai"

    app_host: str = "0.0.0.0"
    app_port: int = 8000

    deepseek_api_key: str = ""
    deepseek_api_url: str = "https://api.deepseek.com/chat/completions"
    deepseek_model: str = "deepseek-chat"
    deepseek_max_tokens: int = 2000
    deepseek_enabled: bool = True

    def warehouse_codes(self) -> list[str]:
        from app.services.yqn_client import resolve_warehouse_code

        return [resolve_warehouse_code(w.strip()) for w in self.yqn_warehouses.split(",") if w.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
