from functools import lru_cache

from pydantic import (
    BaseModel,
    Field,
    SecretStr,
    field_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


class PostgresSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="POSTGRES_",
        extra="ignore",
    )

    host: str
    db: str
    user: str
    password: SecretStr
    port: int = 5432

    @property
    def url(self) -> str:
        return (
            f"postgresql://{self.user}:{self.password.get_secret_value()}"
            f"@{self.host}:{self.port}/{self.db}"
        )

    @field_validator("port")
    @classmethod
    def _port_positive(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("POSTGRES.PORT must be > 0")
        return value


class SiloSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="SILO_",
        extra="ignore",
    )

    root_user: str
    root_password: SecretStr
    endpoint_url: str | None = "http://localhost:9100"
    bucket: str = "books-lakehouse"


class OpenLibrarySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="OPEN_LIBRARY_",
        extra="ignore",
    )

    user_agent: str
    base_url: str = "https://openlibrary.org"
    rate_limit_sleep: float = 0.4


class GoogleBooksSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="GOOGLE_BOOKS_",
        extra="ignore",
    )

    api_key: SecretStr
    base_url: str = "https://www.googleapis.com/books/v1"
    country: str = "BR"
    max_results: int = 10
    rate_limit_sleep: float = 0.2


class Settings(BaseModel):
    postgres: PostgresSettings = Field(default_factory=PostgresSettings)
    silo: SiloSettings = Field(default_factory=SiloSettings)
    open_library: OpenLibrarySettings = Field(default_factory=OpenLibrarySettings)
    google_books: GoogleBooksSettings = Field(default_factory=GoogleBooksSettings)


@lru_cache
def get_settings() -> Settings:
    return Settings()
