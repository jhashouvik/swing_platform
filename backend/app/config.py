from pydantic import Field, field_validator, model_validator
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
    admin_username: str = "admin"
    admin_password: str = ""  # creates the first admin; never commit a real value
    frontend_origins: str = ""  # comma-separated web addresses allowed to call the API, besides localhost
    learning_mode: str = "off"  # off | shadow | on (learn from live trades too)
    learning_enabled: bool = True  # rank live picks with the learned model once it has proven itself
    intelligence_filter: bool = True  # leave out stocks with bad news or results due
    analysis_mode: str = "python"  # python | shadow | llm (AI second opinion on picks)
    strategy: str = "momentum"  # momentum | pullback | breakout
    backtest_round_trip_cost_bps: float = Field(default=50, ge=0)
    docker_mongodb_uri: str = ""  # set by docker-compose to the bundled MongoDB service
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("learning_mode")
    @classmethod
    def known_learning_mode(cls, value):
        mode = value.strip().lower() or "off"
        if mode not in ("off", "shadow", "on"):
            print(f"Unknown LEARNING_MODE '{value}'; using 'off'.")
            return "off"
        return mode

    @field_validator("analysis_mode")
    @classmethod
    def known_analysis_mode(cls, value):
        mode = value.strip().lower() or "python"
        if mode not in ("python", "shadow", "llm"):
            print(f"Unknown ANALYSIS_MODE '{value}'; using 'python'.")
            return "python"
        return mode

    @model_validator(mode="after")
    def use_bundled_mongo_for_localhost(self):
        # Inside a container "localhost" is the container itself, not the MongoDB service.
        local = not self.mongodb_uri or "//localhost" in self.mongodb_uri or "//127.0.0.1" in self.mongodb_uri
        if self.docker_mongodb_uri and local:
            self.mongodb_uri = self.docker_mongodb_uri
        return self

settings = Settings()
