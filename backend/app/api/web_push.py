"""The requester's devices that receive push notifications (ADR 0051).

Mounted only with WEB_PUSH_ENABLED. Personal, like the rest of notifications:
a device belongs to a person, not to a workspace, and which kinds reach it is
chosen per workspace in `/api/notifications/preferences`. Access tokens can't
reach these routes.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import current_active_user
from app.core.database import get_async_session
from app.models.user import User
from app.schemas.web_push import PushSubscriptionCreate, PushSubscriptionDelete, WebPushConfig
from app.services import web_push

router = APIRouter(prefix="/api/notifications/push", tags=["notifications"])


@router.get("", response_model=WebPushConfig)
async def get_config(_user: User = Depends(current_active_user)):
    return WebPushConfig(public_key=web_push.public_key())


@router.put("/subscription", status_code=status.HTTP_204_NO_CONTENT)
async def subscribe(
    body: PushSubscriptionCreate,
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session),
):
    try:
        await web_push.subscribe(session, user, body.endpoint, body.keys.p256dh, body.keys.auth)
    except web_push.InvalidSubscription:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Unknown push service")


@router.delete("/subscription", status_code=status.HTTP_204_NO_CONTENT)
async def unsubscribe(
    body: PushSubscriptionDelete,
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session),
):
    await web_push.unsubscribe(session, user, body.endpoint)
