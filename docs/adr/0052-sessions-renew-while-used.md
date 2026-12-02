# 0052. A session in use renews itself; one left idle runs out

- Status: Accepted
- Date: 2026-12-01
- Origin: people using the app every day were signed out every day
- Extends: [0012](0012-authentication.md)

## Context

A session is a JWT that lasts `ACCESS_TOKEN_EXPIRE_MINUTES` (a day by default) from sign-in, and nothing extended it: whoever used the app daily signed in daily, and on an iPhone's Home Screen app that is nearly every open. Making the lifetime long fixes that, but a token can't be revoked on its own (only a new `SECRET_KEY` ends every session), so a long one on a lost device keeps working for as long.

## Decision

- **Session tokens say when they were issued.** `SessionJWTStrategy` (`backend/app/core/auth.py`) adds `iat` to fastapi-users' token, so the browser can tell how far along a session is without knowing the configured lifetime.
- **`POST /api/auth/renew` swaps a valid session for a new one** with a full lifetime. It takes a session only (`current_session_user`): an access token, an expired session or a deactivated user answers 401. It is not gated on local sign-in, so sessions from OIDC and passkeys renew too.
- **The app renews past half the life** (`frontend/src/lib/session-renewal.ts`, called by `frontend/src/contexts/auth-provider.tsx`): when it starts, when it comes back into view, and every 15 minutes while it stays open. A token without `iat` renews at once, which moves sessions from before this change over. A failure is quiet; the next check tries again, and a session the server rejects ends through the usual 401.
- **`ACCESS_TOKEN_EXPIRE_MINUTES` now means how long an idle device stays signed in.** The default stays a day.

## Consequences

- Someone who opens the app at least once per lifetime is never signed out by time.
- A stolen session can be renewed for as long as the thief keeps using it, as before it could be used until it ran out. Ending it still takes a new `SECRET_KEY`, which signs everyone out; a list of sessions to revoke one by one would be a later decision.
- A tab renews the shared token in `localStorage`, and other tabs pick it up through the `storage` event.

## Enforced by

`backend/tests/test_session_renewal.py`, `backend/tests/test_access_tokens.py` (an access token can't renew), `backend/tests/test_write_permission_coverage.py`, `backend/tests/api_contract/`, `frontend/src/lib/session-renewal.test.ts`.
