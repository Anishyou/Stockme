from functools import lru_cache

from pydantic import SecretStr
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
