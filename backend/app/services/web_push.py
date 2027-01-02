"""Push notifications to browsers and the installed app (ADR 0116).

A channel of `notification_channels`, registered only with WEB_PUSH_ENABLED:
this module, and the push library it imports, are never loaded otherwise.

A person reaches it by turning push on in a browser or the Home Screen app,
which subscribes that device. Each notification goes to every device they
have; one the push service says is gone (404, 410) is deleted, as iOS drops
subscriptions without telling the page. The texts are written here, short,
in the person's language and without amounts: a lock screen is read by
whoever holds the phone.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional
from urllib.parse import quote, urlsplit

import aiohttp
from pywebpush import WebPushException, webpush_async
from sqlalchemy import delete, exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.vapid import public_key as _public_key
from app.models.push_subscription import PushSubscription
from app.models.user import User
from app.services.notification_channels import Channel, Message, Refused

logger = logging.getLogger(__name__)

NAME = "web_push"
#: The push services browsers subscribe with. A subscription names the URL the
#: server posts to, so anything else is refused: never a request to a host
#: someone typed (ADR 0016).
_PUSH_HOSTS = (
    "fcm.googleapis.com",
    "push.services.mozilla.com",
    "push.apple.com",
    "notify.windows.com",
)
#: How long a push service keeps trying a device that is off.
_TTL = 24 * 60 * 60
_TIMEOUT = 20


class InvalidSubscription(ValueError):
    pass


def public_key() -> str:
    return _public_key(get_settings().vapid_private_key.get_secret_value())


def _check_endpoint(endpoint: str) -> None:
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not any(host == known or host.endswith("." + known) for known in _PUSH_HOSTS):
        raise InvalidSubscription("not a known push service")


# --- Devices ----------------------------------------------------------------


async def subscribe(session: AsyncSession, user: User, endpoint: str, p256dh: str, auth: str) -> None:
    """Keep this device for the person, as the app does on every open.

    The same endpoint is the same device: its keys are refreshed, and it moves
    to whoever is signed in on it now."""
    _check_endpoint(endpoint)
    now = datetime.now(timezone.utc)
    row = await session.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    if row is None:
        try:
            async with session.begin_nested():
                session.add(
                    PushSubscription(
                        user_id=user.id, endpoint=endpoint, p256dh=p256dh, auth=auth, created_at=now, last_seen_at=now
                    )
                )
        except IntegrityError:
            # The same device, from another request just before.
            row = await session.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    if row is not None:
        row.user_id, row.p256dh, row.auth, row.last_seen_at = user.id, p256dh, auth, now
    await session.commit()


async def unsubscribe(session: AsyncSession, user: User, endpoint: str) -> None:
    """Forget this device, if it is the person's."""
    await session.execute(
        delete(PushSubscription).where(PushSubscription.user_id == user.id, PushSubscription.endpoint == endpoint)
    )
    await session.commit()


# --- Texts ------------------------------------------------------------------

_TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "budget_close.title": "{name}: {percent}% of the budget",
        "budget_close.body": "{percent}% of this month's budget for {name} is spent.",
        "budget_reached.title": "{name}: budget reached",
        "budget_reached.body": "This month's budget for {name} is used up ({percent}%).",
        "budget_several.title": "{count} budgets passed a level",
        "budget_several.body": "{list}",
        "connection_error.title": "{name} stopped syncing",
        "connection_error.body": "Open Securo to reconnect it.",
        "recurring_failed.title": "{name} was not created",
        "recurring_failed.body": "A recurring transaction due on {date} is missing.",
        "flag_overdue.title": "Flagged transactions past their reminder: {count}",
        "reconciliation_pending.title": "Matches waiting for you: {count}",
        "invoice_overdue.title": "Invoice to {name} is overdue",
        "invoice_overdue.body": "It was due on {date}.",
        "group_expense.title": "{actor} shared an expense with you",
        "group_expense.body": "{name} · {group}",
        "group_expense_batch.title": "{actor} shared {count} expenses with you",
        "group_expense_batch.body": "{group}",
        "group_settlement.title": "{actor} recorded a payment",
        "group_settlement.body": "{group}",
        "backup_failed.title": "The scheduled backup failed",
        "category_suggestions.title": "Categories to review: {count}",
        "quota_excess.title": "Your account is above its limits",
        "account_closing.title": "Your account closes on {date}",
        "account_closing.body": "Open Securo to download a backup.",
        "agent_routine.title": "{routine}: new report",
        "recurring_detected.title": "Recurring items created: {count}",
        "recurring_detected.body": "Open Securo to check them.",
        "default.title": "Securo",
        "default.body": "Open Securo to see it.",
    },
    "pt": {
        "budget_close.title": "{name}: {percent}% do orçamento",
        "budget_close.body": "{percent}% do orçamento do mês para {name} já foi gasto.",
        "budget_reached.title": "{name}: orçamento atingido",
        "budget_reached.body": "O orçamento do mês para {name} acabou ({percent}%).",
        "budget_several.title": "{count} orçamentos passaram de um nível",
        "budget_several.body": "{list}",
        "connection_error.title": "{name} parou de sincronizar",
        "connection_error.body": "Abra o Securo para reconectar.",
        "recurring_failed.title": "{name} não foi criada",
        "recurring_failed.body": "Falta uma transação recorrente com vencimento em {date}.",
        "flag_overdue.title": "Transações marcadas com lembrete vencido: {count}",
        "reconciliation_pending.title": "Conciliações esperando por você: {count}",
        "invoice_overdue.title": "A fatura para {name} está vencida",
        "invoice_overdue.body": "Venceu em {date}.",
        "group_expense.title": "{actor} dividiu uma despesa com você",
        "group_expense.body": "{name} · {group}",
        "group_expense_batch.title": "{actor} dividiu {count} despesas com você",
        "group_expense_batch.body": "{group}",
        "group_settlement.title": "{actor} registrou um pagamento",
        "group_settlement.body": "{group}",
        "backup_failed.title": "O backup agendado falhou",
        "category_suggestions.title": "Categorias para revisar: {count}",
        "quota_excess.title": "Sua conta está acima dos limites",
        "account_closing.title": "Sua conta será encerrada em {date}",
        "account_closing.body": "Abra o Securo para baixar um backup.",
        "agent_routine.title": "{routine}: novo relatório",
        "recurring_detected.title": "Recorrências criadas: {count}",
        "recurring_detected.body": "Abra o Securo para conferir.",
        "default.title": "Securo",
        "default.body": "Abra o Securo para ver.",
    },
}


def _language(locale: Optional[str]) -> str:
    base = (locale or "en").split("-")[0].lower()
    return base if base in _TEXTS else "en"


def _percent(data: dict[str, Any]) -> int:
    try:
        actual, budget = Decimal(str(data["actual"])), Decimal(str(data["budget"]))
        return math.floor(actual / budget * 100) if budget > 0 else int(data.get("threshold") or 0)
    except (KeyError, InvalidOperation, TypeError):
        return int(data.get("threshold") or 0)


def _date(value: Any, language: str) -> str:
    try:
        day = datetime.fromisoformat(str(value)).date()
    except ValueError:
        return str(value)
    return day.strftime("%d/%m/%Y") if language == "pt" else day.isoformat()


def _budgets(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The budgets one alert says (ADR 0121); one budget for rows from before it."""
    budgets = data.get("budgets")
    return budgets if isinstance(budgets, list) else [data]


def _key(kind: str, data: dict[str, Any]) -> str:
    if kind == "budget_threshold":
        budgets = _budgets(data)
        if len(budgets) > 1:
            return "budget_several"
        data = budgets[0] if budgets else data
        return "budget_reached" if int(data.get("threshold") or 0) >= 100 else "budget_close"
    if kind == "group_expense" and "count" in data:
        return "group_expense_batch"
    return kind


def _target(kind: str, data: dict[str, Any]) -> str:
    """Where it gets fixed, as `notificationTarget` in the frontend."""
    if kind == "connection_error":
        return f"/plugins/{data['plugin_id']}" if data.get("plugin_id") else "/accounts"
    if kind == "invoice_overdue" and data.get("invoice_id"):
        return f"/invoices/{data['invoice_id']}"
    if kind in ("group_expense", "group_settlement") and data.get("group_id"):
        return f"/groups/{data['group_id']}"
    if kind == "agent_routine" and data.get("agent_id") and data.get("run_id"):
        return f"/agents/{data['agent_id']}?tab=routines&run={data['run_id']}"
    if kind.startswith("plugin:"):
        # Its words are the plugin's own and may hold amounts, so the lock
        # screen gets the default text; a tap leads to what it is about.
        if data.get("transaction_id"):
            return f"/transactions?open={quote(str(data['transaction_id']), safe='')}"
        if data.get("account_id"):
            return f"/accounts/{data['account_id']}"
        if data.get("plugin_id"):
            return f"/plugins/{data['plugin_id']}"
    return {
        "recurring_failed": "/recurring",
        "budget_threshold": "/budgets",
        "flag_overdue": "/transactions?flagged=overdue",
        "reconciliation_pending": "/rules?tab=queue",
        "category_suggestions": "/rules?tab=queue",
        "account_closing": "/backups",
        "recurring_detected": "/recurring?source=detected",
        "backup_failed": "/backups",
    }.get(kind, "/notifications")


def render(message: Message) -> dict[str, Any]:
    """What the service worker shows: a title, a line, where a tap leads."""
    language = _language(message.locale)
    texts = _TEXTS[language]
    data = message.data
    budget: dict[str, Any] = {}
    if message.kind == "budget_threshold":
        budgets = _budgets(data)
        budget = budgets[0] if budgets else {}
        data = {
            **data,
            "count": len(budgets),
            "list": " · ".join(f"{item.get('name', '')} {_percent(item)}%" for item in budgets),
        }
    values = {
        "name": budget.get("name", data.get("name", "")),
        "actor": data.get("actor", ""),
        "group": data.get("group", ""),
        "count": data.get("count", ""),
        "list": data.get("list", ""),
        "percent": _percent(budget) if message.kind == "budget_threshold" else "",
        # The routine's name, never the report's title: the agent writes that, amounts included.
        "routine": data.get("routine", ""),
        "date": _date(data.get("date") or data.get("closing_on") or "", language),
    }
    key = _key(message.kind, data)
    title = texts.get(f"{key}.title")
    if title is None:
        key, title = "default", texts["default.title"]
    body = texts.get(f"{key}.body", texts["default.body"])
    return {
        "title": title.format(**values),
        "body": body.format(**values),
        "url": _target(message.kind, data),
        # A later push about the same notification replaces this one on screen.
        "tag": str(message.notification_id or message.kind),
        "workspace_id": str(message.workspace_id),
    }


# --- Channel ----------------------------------------------------------------


class WebPushChannel(Channel):
    name = NAME
    # Turning push on in a device is asking for it: budget alerts come at once,
    # the rest when turned on in the preferences.
    default_kinds = frozenset({"budget_threshold"})

    async def reaches(self, session: AsyncSession, user: User) -> bool:
        return bool(await session.scalar(select(exists().where(PushSubscription.user_id == user.id))))

    async def send(self, session: AsyncSession, message: Message) -> None:
        devices = list(
            (
                await session.execute(
                    select(PushSubscription).where(PushSubscription.user_id == message.user.id)
                )
            ).scalars()
        )
        if not devices:
            raise Refused("no_device")
        payload = json.dumps(render(message))
        settings = get_settings()
        delivered, retry, gone = False, None, []
        for device in devices:
            try:
                _check_endpoint(device.endpoint)
                await asyncio.wait_for(
                    webpush_async(
                        {"endpoint": device.endpoint, "keys": {"p256dh": device.p256dh, "auth": device.auth}},
                        data=payload,
                        vapid_private_key=settings.vapid_private_key.get_secret_value(),
                        vapid_claims={"sub": settings.vapid_subject},
                        ttl=_TTL,
                        headers={"Urgency": "normal"},
                    ),
                    timeout=_TIMEOUT,
                )
                delivered = True
            except InvalidSubscription:
                gone.append(device.id)
            except WebPushException as exc:
                status = getattr(exc.response, "status", None)
                if status in (404, 410):
                    gone.append(device.id)
                elif status is not None and 400 <= status < 500 and status != 429:
                    # The service refuses this one (bad keys, too large): trying again won't help.
                    logger.warning("Push to a device of user %s refused with %s", message.user.id, status)
                else:
                    retry = exc
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
                retry = exc
        if gone:
            await session.execute(delete(PushSubscription).where(PushSubscription.id.in_(gone)))
            await session.commit()
        # One device that got it is enough: trying again would repeat it there.
        if delivered:
            return
        if retry is not None:
            raise retry
        raise Refused("no_device_left" if len(gone) == len(devices) else "refused")
