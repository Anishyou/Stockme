from decimal import Decimal
from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url


class Settings(BaseSettings):
    """Everything configurable, read from the environment."""

    model_config = SettingsConfigDict(extra="ignore")

    # DATABASE_URL wins. Without it, the URL is built from the DB_* parts, so a
    # password with special characters needs no escaping.
    database_url: SecretStr | None = None
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "stockme"
    db_user: str = "stockme"
    db_password: SecretStr = SecretStr("")

    # Names this API answers to. With no login, this stops a hostile website
    # from reaching the API through a domain that it points at 127.0.0.1.
    # Set as JSON, such as ["localhost","127.0.0.1"].
    allowed_hosts: list[str] = ["localhost", "127.0.0.1"]
    frontend_origin: str = "http://localhost:5173"

    anthropic_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    finnhub_api_key: SecretStr | None = None
    eodhd_api_key: SecretStr | None = None
    # The free plan has 20 calls a day. Half are for prices, half for news.
    eodhd_daily_calls: int = Field(default=20, ge=0)
    # What one request for news counts. EODHD's documentation says 5 in one place, 10 in another.
    eodhd_news_calls: int = Field(default=10, ge=1)
    run_budget_usd: Decimal = Field(default=Decimal("2.00"), gt=0, max_digits=8, decimal_places=2)
    # Shared by all runs, because the limits of a provider are shared too.
    max_parallel_calls: int = Field(default=8, ge=1)

    # What the chat puts into a new draft. The judges take the models of their
    # list in turn. Fake ones cost nothing and make their answers up.
    default_model: str = "fake:steady"
    judge_models: list[str] = Field(
        default=["fake:one", "fake:two", "fake:three", "fake:four", "fake:five"], min_length=1
    )

    # Off unless switched on, so that no test and no second copy of the service
    # starts to use the network by itself. Docker Compose switches it on.
    collect_daily: bool = False
    # Whether the market price of a question is saved when a forecast locks. Off for the
    # same reason, and also switched on by Docker Compose.
    save_market_prices: bool = False

    def sqlalchemy_url(self) -> URL:
        if self.database_url is not None:
            return make_url(self.database_url.get_secret_value())
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value() or None,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
