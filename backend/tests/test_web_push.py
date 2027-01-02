"""Push notifications to devices (ADR 0116): who gets them, what they say, and dead devices."""
import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from pydantic import SecretStr, ValidationError
from pywebpush import WebPushException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access_token_scopes import required_scope
from app.core.app_clock import app_today
from app.core.config import Settings, get_settings
from app.core.vapid import generate, public_key
from app.models.account import Account
from app.models.bank_connection import BankConnection
from app.models.budget import Budget
from app.models.notification import Notification, NotificationDelivery
from app.models.push_subscription import PushSubscription
from app.models.transaction import Transaction
from app.models.user import User
from app.models.workspace import Workspace
from app.services import notification_channels as channels
from app.services import notification_service, web_push

pytestmark = pytest.mark.asyncio

PHONE = "https://web.push.apple.com/QGuQyavXutnMH0"
LAPTOP = "https://fcm.googleapis.com/fcm/send/abc:def"


def _gone(status: int) -> WebPushException:
    return WebPushException("Push failed", response=SimpleNamespace(status=status))


@pytest.fixture
def push():
    with patch.object(web_push, "webpush_async", new=AsyncMock()) as sender:
        yield sender


def _sent_to(sender: AsyncMock) -> list[str]:
    return [call.args[0]["endpoint"] for call in sender.await_args_list]


async def _device(session: AsyncSession, user: User, endpoint: str = PHONE) -> None:
    await web_push.subscribe(session, user, endpoint, "p256dh-key", "auth-secret")


async def _deliveries(session: AsyncSession) -> list[NotificationDelivery]:
    query = select(NotificationDelivery).execution_options(populate_existing=True)
    return list((await session.execute(query)).scalars())


async def _due(session: AsyncSession) -> None:
    for row in await _deliveries(session):
        row.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await session.commit()


async def _spend_80_percent(
    session: AsyncSession, user: User, workspace: Workspace, account: Account, category_id
) -> None:
    month = app_today().replace(day=1)
    currency = user.primary_currency
    session.add(
        Budget(
            user_id=user.id, workspace_id=workspace.id, category_id=category_id,
            amount=Decimal("100"), month=month, currency=currency,
        )
    )
    session.add(
        Transaction(
            user_id=user.id, workspace_id=workspace.id, account_id=account.id, category_id=category_id,
            description="Shop", amount=Decimal("82"), amount_primary=Decimal("82"), currency=currency,
            date=month, effective_date=month, type="debit", source="manual", status="posted",
        )
    )
    await session.commit()
    await notification_service.evaluate_workspace(session, workspace.id)


async def test_the_channel_is_registered_when_switched_on():
    assert channels.external() == ["web_push"]


async def test_a_budget_crossing_80_percent_reaches_the_phone(
    session: AsyncSession, test_user: User, test_workspace: Workspace, test_account: Account, test_categories, push
):
    name, user_id, workspace_id = test_categories[0].name, test_user.id, test_workspace.id
    await _device(session, test_user)
    await _spend_80_percent(session, test_user, test_workspace, test_account, test_categories[0].id)
    # Only the person with a device: the viewer of the workspace has none.
    [delivery] = await _deliveries(session)
    assert delivery.channel == "web_push"

    assert await channels.deliver(session) == 1
    [call] = push.await_args_list
    assert call.args[0] == {"endpoint": PHONE, "keys": {"p256dh": "p256dh-key", "auth": "auth-secret"}}
    assert call.kwargs["vapid_claims"] == {"sub": get_settings().vapid_subject}
    assert call.kwargs["ttl"] > 0
    payload = json.loads(call.kwargs["data"])
    row = await session.scalar(select(Notification).where(Notification.user_id == user_id))
    assert row is not None
    # The test user reads Portuguese; no amount goes to a lock screen.
    assert payload == {
        "title": f"{name}: 82% do orçamento",
        "body": f"82% do orçamento do mês para {name} já foi gasto.",
        "url": "/budgets",
        "tag": str(row.id),
        "workspace_id": str(workspace_id),
    }
    assert "82,00" not in payload["body"] and "82.00" not in payload["body"]
    # Once.
    await notification_service.evaluate_workspace(session, workspace_id)
    assert await channels.deliver(session) == 0


async def test_turned_off_in_settings_it_stops(
    client: AsyncClient, session: AsyncSession, auth_headers, test_user: User, test_workspace: Workspace,
    test_account: Account, test_categories, push,
):
    headers = {**auth_headers, "X-Workspace-Id": str(test_workspace.id)}
    await _device(session, test_user)
    body = (await client.get("/api/notifications/preferences", headers=headers)).json()
    pushed = {item["kind"]: item["channels"]["web_push"] for item in body}
    # Budgets come at once; the rest only when asked for.
    assert pushed["budget_threshold"] is True and pushed["connection_error"] is False

    response = await client.put(
        "/api/notifications/preferences/budget_threshold/web_push", json={"enabled": False}, headers=headers
    )
    assert response.status_code == 204
    await _spend_80_percent(session, test_user, test_workspace, test_account, test_categories[0].id)
    assert await _deliveries(session) == []
    # Still in the app.
    assert await session.scalar(select(Notification).where(Notification.kind == "budget_threshold"))


async def test_turned_off_on_the_device_after_it_was_queued_it_is_not_sent(
    client: AsyncClient, session: AsyncSession, auth_headers, test_user: User, test_workspace: Workspace,
    test_account: Account, test_categories, push,
):
    await _device(session, test_user)
    await _spend_80_percent(session, test_user, test_workspace, test_account, test_categories[0].id)
    response = await client.request(
        "DELETE", "/api/notifications/push/subscription", json={"endpoint": PHONE}, headers=auth_headers
    )
    assert response.status_code == 204
    assert await channels.deliver(session) == 0
    push.assert_not_awaited()
    [delivery] = await _deliveries(session)
    assert delivery.status == "skipped"


async def test_other_kinds_are_pushed_when_asked_for(
    session: AsyncSession, test_user: User, test_workspace: Workspace, test_connection: BankConnection, push
):
    await _device(session, test_user)
    test_connection.settings = {
        "last_sync_failure": {"code": "consent_expired", "at": datetime.now(timezone.utc).isoformat(), "detail": None}
    }
    await session.commit()
    await notification_service.evaluate_workspace(session, test_workspace.id)
    assert await _deliveries(session) == []

    await channels.set_preference(session, test_workspace.id, test_user.id, "connection_error", "web_push", enabled=True)
    row = await session.scalar(select(Notification).where(Notification.kind == "connection_error"))
    assert row is not None
    row.notified_at = datetime.now(timezone.utc) - timedelta(days=8)
    await session.commit()
    await notification_service.evaluate_workspace(session, test_workspace.id)
    assert await channels.deliver(session) == 1
    payload = json.loads(push.await_args.kwargs["data"])
    assert payload["url"] == "/accounts" and "parou de sincronizar" in payload["title"]


async def test_a_device_the_service_calls_gone_is_forgotten(
    session: AsyncSession, test_user: User, test_workspace: Workspace, test_account: Account, test_categories, push
):
    await _device(session, test_user, PHONE)
    await _device(session, test_user, LAPTOP)
    push.side_effect = _raise_for
    await _spend_80_percent(session, test_user, test_workspace, test_account, test_categories[0].id)
    # The laptop got it: sent, and the phone that is gone is deleted.
    assert await channels.deliver(session) == 1
    endpoints = (await session.execute(select(PushSubscription.endpoint))).scalars().all()
    assert endpoints == [LAPTOP]


async def _raise_for(info: dict, **_) -> None:
    if info["endpoint"] == PHONE:
        raise _gone(410)


async def test_with_every_device_gone_it_gives_up(
    session: AsyncSession, test_user: User, test_workspace: Workspace, test_account: Account, test_categories, push
):
    await _device(session, test_user)
    push.side_effect = _gone(404)
    await _spend_80_percent(session, test_user, test_workspace, test_account, test_categories[0].id)
    assert await channels.deliver(session) == 0
    [delivery] = await _deliveries(session)
    assert (delivery.status, delivery.error) == ("failed", "no_device_left")
    assert await session.scalar(select(PushSubscription.id)) is None
    assert not await web_push.WebPushChannel().reaches(session, test_user)


@pytest.mark.parametrize("failure", [_gone(503), _gone(429), TimeoutError()])
async def test_a_push_service_that_fails_is_tried_again(
    session: AsyncSession, test_user: User, test_workspace: Workspace, test_account: Account, test_categories,
    push, failure,
):
    await _device(session, test_user)
    push.side_effect = failure
    await _spend_80_percent(session, test_user, test_workspace, test_account, test_categories[0].id)
    assert await channels.deliver(session) == 0
    [delivery] = await _deliveries(session)
    assert (delivery.status, delivery.attempts) == ("pending", 1)
    push.side_effect = None
    await _due(session)
    assert await channels.deliver(session) == 1
    # The device stays.
    assert await session.scalar(select(PushSubscription.id)) is not None


async def test_a_refused_push_is_not_tried_again(
    session: AsyncSession, test_user: User, test_workspace: Workspace, test_account: Account, test_categories, push
):
    await _device(session, test_user)
    push.side_effect = _gone(413)
    await _spend_80_percent(session, test_user, test_workspace, test_account, test_categories[0].id)
    await channels.deliver(session)
    [delivery] = await _deliveries(session)
    assert (delivery.status, delivery.error) == ("failed", "refused")


# --- Devices ----------------------------------------------------------------


async def test_a_device_is_kept_once_and_follows_who_signs_in(
    client: AsyncClient, session: AsyncSession, auth_headers, viewer_auth_headers, test_user: User
):
    subscription = {"endpoint": PHONE, "keys": {"p256dh": "one", "auth": "a"}}
    assert (await client.put("/api/notifications/push/subscription", json=subscription, headers=auth_headers)).status_code == 204
    subscription["keys"] = {"p256dh": "two", "auth": "b"}
    assert (await client.put("/api/notifications/push/subscription", json=subscription, headers=auth_headers)).status_code == 204
    [row] = (await session.execute(select(PushSubscription))).scalars().all()
    assert (row.user_id, row.p256dh, row.auth) == (test_user.id, "two", "b")

    # Someone else signs in on the same phone: it is theirs now.
    assert (await client.put("/api/notifications/push/subscription", json=subscription, headers=viewer_auth_headers)).status_code == 204
    [row] = (await session.execute(select(PushSubscription).execution_options(populate_existing=True))).scalars().all()
    assert row.user_id != test_user.id
    # And the first can't remove it.
    await client.request("DELETE", "/api/notifications/push/subscription", json={"endpoint": PHONE}, headers=auth_headers)
    assert await session.scalar(select(PushSubscription.id)) is not None


@pytest.mark.parametrize(
    "endpoint",
    ["http://fcm.googleapis.com/fcm/send/x", "https://localhost/push", "https://evil.example/fcm.googleapis.com", "https://notfcm.googleapis.com.evil/x"],
)
async def test_only_known_push_services_are_kept(client: AsyncClient, auth_headers, endpoint: str):
    response = await client.put(
        "/api/notifications/push/subscription",
        json={"endpoint": endpoint, "keys": {"p256dh": "k", "auth": "a"}},
        headers=auth_headers,
    )
    assert response.status_code == 422


async def test_the_public_key_is_the_instance_one(client: AsyncClient, auth_headers):
    response = await client.get("/api/notifications/push", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == {"public_key": public_key(get_settings().vapid_private_key.get_secret_value())}
    assert (await client.get("/api/notifications/push")).status_code == 401


async def test_access_tokens_cannot_reach_the_devices():
    for method, path in [
        ("GET", "/api/notifications/push"),
        ("PUT", "/api/notifications/push/subscription"),
        ("DELETE", "/api/notifications/push/subscription"),
    ]:
        assert required_scope(method, path) is None


async def test_info_says_push_is_on(client: AsyncClient):
    assert (await client.get("/api/info")).json()["features"]["web_push"] is True


# --- Texts and settings -----------------------------------------------------


def _message(kind: str, data: dict, locale: str | None = "en") -> channels.Message:
    return channels.Message(
        user=User(email="x@example.com"), workspace_id=uuid.uuid4(), kind=kind, data=data, locale=locale
    )


async def test_texts_fall_back_to_english_and_say_a_full_budget():
    rendered = web_push.render(
        _message("budget_threshold", {"name": "Food", "threshold": 100, "actual": "120.00", "budget": "100.00"}, "ja")
    )
    assert rendered["title"] == "Food: budget reached"
    assert rendered["body"] == "This month's budget for Food is used up (120%)."


async def test_budgets_told_together_are_one_line_with_no_amounts():
    budgets = [
        {"name": "Lazer", "threshold": 100, "actual": "120.00", "budget": "100.00"},
        {"name": "Mercado", "threshold": 20, "actual": "450.00", "budget": "2000.00"},
    ]
    rendered = web_push.render(_message("budget_threshold", {"budgets": budgets, "currency": "BRL"}, "pt-BR"))
    assert rendered["title"] == "2 orçamentos passaram de um nível"
    assert rendered["body"] == "Lazer 120% · Mercado 22%"
    one = web_push.render(_message("budget_threshold", {"budgets": budgets[1:], "currency": "BRL"}, "en"))
    assert one["title"] == "Mercado: 22% of the budget"


async def test_a_kind_without_words_still_shows_something():
    rendered = web_push.render(_message("something_new", {}, None))
    assert (rendered["title"], rendered["url"]) == ("Securo", "/notifications")


async def test_a_routine_or_a_plugin_never_puts_its_own_words_on_the_lock_screen():
    routine = web_push.render(_message(
        "agent_routine", {"routine": "Savings", "title": "You spent 900", "agent_id": "a", "run_id": "r"}, "en"))
    assert (routine["title"], routine["url"]) == ("Savings: new report", "/agents/a?tab=routines&run=r")
    plugin = web_push.render(_message(
        "plugin:acme/wise:review", {"plugin_id": "acme/wise", "text": {"en": "900 due"}, "transaction_id": "t1"}, "en"))
    assert (plugin["title"], plugin["url"]) == ("Securo", "/transactions?open=t1")
    assert "900" not in str(routine) + str(plugin)


async def test_every_kind_has_words_in_every_language():
    from typing import get_args

    from app.schemas.notification import NotificationKind

    for kind in get_args(NotificationKind):
        for locale in ("en", "pt-BR"):
            data = {"name": "N", "actor": "A", "group": "G", "count": 2, "date": "2026-11-30", "threshold": 80,
                    "actual": "80", "budget": "100", "group_id": "g", "invoice_id": "i",
                    "routine": "R", "title": "Spent 900", "agent_id": "a", "run_id": "r", "closing_on": "2026-11-30"}
            assert web_push.render(_message(kind, data, locale))["title"] != "Securo", (kind, locale)
    assert web_push._TEXTS["en"].keys() == web_push._TEXTS["pt"].keys()


async def test_settings_need_a_valid_key_and_a_subject(monkeypatch):
    for name in ("WEB_PUSH_ENABLED", "VAPID_PRIVATE_KEY", "VAPID_SUBJECT"):
        monkeypatch.delenv(name, raising=False)
    private, public = generate()
    assert public_key(private) == public and len(public) == 87

    def settings(key: str = "", subject: str = "", enabled: bool = True) -> Settings:
        return Settings(
            secret_key="x" * 32, web_push_enabled=enabled, vapid_private_key=SecretStr(key), vapid_subject=subject
        )

    settings(private, "mailto:me@example.com")
    with pytest.raises(ValidationError, match="VAPID_PRIVATE_KEY is required"):
        settings("", "mailto:me@example.com")
    with pytest.raises(ValidationError, match="VAPID_SUBJECT"):
        settings(private, "me@example.com")
    with pytest.raises(ValidationError, match="not a valid key"):
        settings("c2hvcnQ", "mailto:me@example.com")
    # Off, nothing is asked for.
    settings(enabled=False)
