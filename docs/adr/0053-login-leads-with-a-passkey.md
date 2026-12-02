# 0053. The login screen leads with a passkey on a device that uses one

- Status: Accepted
- Date: 2026-12-01
- Origin: signing in again on an iPhone took typing a password or finding the passkey button
- Extends: [0012](0012-authentication.md)

## Context

Passkeys sign in with a glance on a phone (Face ID) or a touch on a laptop, but the login screen led with the password and offered the passkey as a second button. A passkey can't be used silently: the browser always shows its own sheet, and Safari may refuse a request no tap started.

## Decision

- **The device remembers how it last signed in** (`frontend/src/lib/sign-in-method.ts`, in `localStorage`): `passkey` after a passkey sign-in, `password` after a password one, with or without a second factor. OIDC leaves it as it was. Nothing about it reaches the server.
- **A device that last used a passkey gets the passkey button first**, as the primary action, with the password form still there.
- **After a session ran out, the login screen asks for the passkey straight away**, once per visit to the page (`frontend/src/pages/login.tsx`). A refusal, whether cancelled or because the browser wants a tap first, shows no error and leaves the button. While it asks, the autofill offer (conditional UI) waits.
- **Signing out on purpose stops the ask** (`frontend/src/contexts/auth-provider.tsx`), so signing out doesn't sign the person straight back in. The passkey still comes first, and the next sign-in clears it.

## Consequences

- On a phone that signs in with Face ID, an expired session is one glance and at most a tap, not a typed password.
- Browsers that require a tap before a passkey request show the button first instead; the ask on open is a convenience, never the only way in.
- Someone else using the same browser sees the passkey first too; the passkey sheet lists only passkeys stored on the device, and the password form is still there.

## Enforced by

`frontend/src/lib/sign-in-method.test.ts`, `frontend/src/pages/login.test.tsx`.
