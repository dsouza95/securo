"""`alembic upgrade head` on a database that ran push_subscriptions as 136.

This fork shipped that migration as revision 136, which upstream gave to
user_quotas; it is 184 now. Such a database is stamped 136 with
push_subscriptions and no user_quotas, and must still reach head with both
tables and the devices it already had.
"""
import asyncio
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

BACKEND = Path(__file__).resolve().parent.parent

#: What this fork's own 136 left behind, with a device in it.
FORK_136 = (
    "CREATE TABLE push_subscriptions (id uuid PRIMARY KEY,"
    " user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
    " endpoint varchar(2048) NOT NULL, p256dh varchar(128) NOT NULL,"
    " auth varchar(64) NOT NULL, created_at timestamptz NOT NULL,"
    " last_seen_at timestamptz NOT NULL,"
    " CONSTRAINT uq_push_subscriptions_endpoint UNIQUE (endpoint))",
    "CREATE INDEX ix_push_subscriptions_user_id ON push_subscriptions (user_id)",
    "INSERT INTO users (id, email, hashed_password, is_active, is_superuser, is_verified)"
    " VALUES ('00000000-0000-0000-0000-000000000001', 'device@example.com', 'x', true, false, true)",
    "INSERT INTO push_subscriptions VALUES (gen_random_uuid(),"
    " '00000000-0000-0000-0000-000000000001', 'https://fcm.googleapis.com/x', 'k', 'a', now(), now())",
    "UPDATE alembic_version SET version_num = '136'",
)


async def _run(url: str, *statements: str, autocommit: bool = False) -> list:
    """Run each statement and return the rows of the last one."""
    options = {"isolation_level": "AUTOCOMMIT"} if autocommit else {}
    engine = create_async_engine(url, **options)
    try:
        async with engine.begin() as conn:
            rows: list = []
            for statement in statements:
                result = await conn.execute(text(statement))
                rows = list(result) if result.returns_rows else []
            return rows
    finally:
        await engine.dispose()


def _alembic(url: str, *args: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": url},
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stderr[-4000:]


@pytest.fixture
def database_url():
    url = os.environ.get("POSTGRES_TEST_URL")
    if not url:
        if os.environ.get("CI"):
            pytest.fail("CI must supply POSTGRES_TEST_URL for PostgreSQL tests")
        pytest.skip("isolated PostgreSQL not configured")
    name = f"renumbering_{uuid.uuid4().hex}"
    asyncio.run(_run(url, f'CREATE DATABASE "{name}"', autocommit=True))
    try:
        yield make_url(url).set(database=name).render_as_string(hide_password=False)
    finally:
        asyncio.run(_run(url, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)', autocommit=True))


def test_a_database_stamped_136_by_this_fork_reaches_head(database_url):
    _alembic(database_url, "upgrade", "135")
    asyncio.run(_run(database_url, *FORK_136))

    _alembic(database_url, "upgrade", "head")
    _alembic(database_url, "current", "--check-heads")

    assert asyncio.run(_run(database_url, "SELECT endpoint FROM push_subscriptions")) == [
        ("https://fcm.googleapis.com/x",)
    ]
    columns = {name for (name,) in asyncio.run(_run(
        database_url,
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'user_quotas'",
    ))}
    # 140 and 141 add to the table 137 had to create.
    assert {"user_id", "max_bank_connections", "updated_at"} < columns
