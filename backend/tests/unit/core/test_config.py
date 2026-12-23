"""Tests for how app/core/config.py normalises settings."""

import pytest

from app.core.config import Settings


@pytest.mark.parametrize(
    "given, expected",
    [
        ("postgresql://u:p@db:5432/app", "postgresql+psycopg2://u:p@db:5432/app"),
        # A URL that already names a driver, or another database, is left alone.
        ("postgresql+asyncpg://u:p@db/app", "postgresql+asyncpg://u:p@db/app"),
        ("sqlite:///./app.db", "sqlite:///./app.db"),
    ],
)
def test_database_url_names_the_installed_driver(given, expected):
    assert Settings(DATABASE_URL=given, SECRET_KEY="test").DATABASE_URL == expected
