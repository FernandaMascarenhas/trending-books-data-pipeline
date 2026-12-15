import pytest
from pydantic import ValidationError

from trending_books_data_pipeline.common.config import PostgresSettings


def test_postgres_url_format(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_HOST", "localhost")
    monkeypatch.setenv("POSTGRES_DB", "books_test")
    monkeypatch.setenv("POSTGRES_USER", "user_test")
    monkeypatch.setenv("POSTGRES_PASSWORD", "secret123")
    monkeypatch.setenv("POSTGRES_PORT", "5433")

    cfg = PostgresSettings(_env_file=None)

    assert cfg.url == "postgresql://user_test:secret123@localhost:5433/books_test"


def test_postgres_password_is_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_HOST", "localhost")
    monkeypatch.setenv("POSTGRES_DB", "books_test")
    monkeypatch.setenv("POSTGRES_USER", "user_test")
    monkeypatch.setenv("POSTGRES_PASSWORD", "secret123")
    monkeypatch.setenv("POSTGRES_PORT", "5433")

    cfg = PostgresSettings(_env_file=None)

    assert "secret123" not in str(cfg)


def test_postgres_rejects_non_positive_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_HOST", "localhost")
    monkeypatch.setenv("POSTGRES_DB", "books_test")
    monkeypatch.setenv("POSTGRES_USER", "user_test")
    monkeypatch.setenv("POSTGRES_PASSWORD", "secret123")
    monkeypatch.setenv("POSTGRES_PORT", "-1010")

    with pytest.raises(ValidationError, match="POSTGRES.PORT must be > 0"):
        PostgresSettings(_env_file=None)
