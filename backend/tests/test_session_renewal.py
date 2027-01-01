"""A session in use renews itself (ADR 0113)."""
import time
from datetime import datetime, timezone

import jwt
import pytest
from fastapi_users.jwt import generate_jwt
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import PASSWORD_STAMP_CLAIM, get_jwt_strategy, password_stamp
from app.core.config import get_settings
from app.models.user import User


def _claims(token: str) -> dict:
    return jwt.decode(token, options={"verify_signature": False})


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_session_tokens_say_when_they_were_issued(test_user: User):
    claims = _claims(await get_jwt_strategy().write_token(test_user))
    lifetime = get_settings().access_token_expire_minutes * 60
    assert abs(claims["iat"] - time.time()) < 5
    assert claims["exp"] - claims["iat"] == lifetime


@pytest.mark.asyncio
async def test_renew_gives_a_working_token_that_lasts_longer(client: AsyncClient, test_user: User):
    old = generate_jwt(
        {"sub": str(test_user.id), "aud": ["fastapi-users:auth"], PASSWORD_STAMP_CLAIM: password_stamp(test_user), "iat": int(time.time()) - 3600},
        get_settings().secret_key.get_secret_value(),
        get_settings().access_token_expire_minutes * 60 - 3600,
    )
    response = await client.post("/api/auth/renew", headers=_bearer(old))
    assert response.status_code == 200
    new = response.json()["access_token"]
    assert response.json()["token_type"] == "bearer"
    assert _claims(new)["exp"] > _claims(old)["exp"]
    assert _claims(new)["sub"] == str(test_user.id)
    me = await client.get("/api/users/me", headers=_bearer(new))
    assert me.status_code == 200


@pytest.mark.asyncio
async def test_a_token_without_iat_renews(client: AsyncClient, test_user: User):
    """Sessions signed where tokens carry no `iat` move over on their next renewal."""
    old = generate_jwt(
        {"sub": str(test_user.id), "aud": ["fastapi-users:auth"], PASSWORD_STAMP_CLAIM: password_stamp(test_user)},
        get_settings().secret_key.get_secret_value(),
        3600,
    )
    response = await client.post("/api/auth/renew", headers=_bearer(old))
    assert response.status_code == 200
    assert "iat" in _claims(response.json()["access_token"])


@pytest.mark.asyncio
async def test_a_session_from_before_a_new_password_does_not_renew(
    client: AsyncClient, session: AsyncSession, test_user: User
):
    """Renewing must not carry an older session past a password change (ADR 0063)."""
    old = await get_jwt_strategy().write_token(test_user)
    test_user.password_set_at = datetime.now(timezone.utc)
    session.add(test_user)
    await session.commit()
    response = await client.post("/api/auth/renew", headers=_bearer(old))
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_an_expired_session_does_not_renew(client: AsyncClient, test_user: User):
    expired = generate_jwt(
        {"sub": str(test_user.id), "aud": ["fastapi-users:auth"], PASSWORD_STAMP_CLAIM: password_stamp(test_user), "iat": int(time.time()) - 7200},
        get_settings().secret_key.get_secret_value(),
        -60,
    )
    response = await client.post("/api/auth/renew", headers=_bearer(expired))
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_renew_needs_a_session(client: AsyncClient, clean_db):
    assert (await client.post("/api/auth/renew")).status_code == 401


@pytest.mark.asyncio
async def test_a_deactivated_user_does_not_renew(
    client: AsyncClient, session: AsyncSession, test_user: User, auth_headers: dict
):
    test_user.is_active = False
    session.add(test_user)
    await session.commit()
    response = await client.post("/api/auth/renew", headers=auth_headers)
    assert response.status_code == 401
