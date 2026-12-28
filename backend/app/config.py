from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    openrouter_api_key: str = ""
    openrouter_model: str = "openai/gpt-4o-mini"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_database: str = "swing_agent"
    capital_inr: float = 100000
    max_recommendations: int = 4
    holding_days: int = 4
    strategy: str = "momentum"  # momentum | pullback | breakout
    backtest_round_trip_cost_bps: float = Field(default=50, ge=0)
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
