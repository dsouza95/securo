from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import current_session_user, get_jwt_strategy, get_user_manager
from app.core.auth_policy import require_local_auth_enabled
from app.core.database import get_async_session
from app.models.user import User
from app.services.session_service import issue_session

router = APIRouter()


@router.post("/login", dependencies=[Depends(require_local_auth_enabled)])
async def login(
    credentials: OAuth2PasswordRequestForm = Depends(),
    user_manager=Depends(get_user_manager),
    session: AsyncSession = Depends(get_async_session),
):
    user = await user_manager.authenticate(credentials)
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail="LOGIN_BAD_CREDENTIALS")
    return await issue_session(user, session)


@router.post("/logout")
async def logout():
    return {"detail": "Logged out"}


@router.post("/renew")
async def renew(user: User = Depends(current_session_user)):
    """A new session token for the one presented, so a session in use stays signed in (ADR 0113).

    Only a valid session renews: an expired one, an access token or a
    deactivated user answers 401. Not gated on local sign-in, as sessions from
    OIDC and passkeys renew too.
    """
    token = await get_jwt_strategy().write_token(user)
    return {"access_token": token, "token_type": "bearer"}
