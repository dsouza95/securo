# 0051. Push notifications reach a person's devices, from the server, behind one switch

- Status: Accepted
- Date: 2026-12-01
- Origin: dsouza95/securo#6 (budget alerts on an iPhone with the app closed)
- Extends: [0004](0004-optional-capabilities.md), [0016](0016-outbound-calls-and-no-telemetry.md), [0041](0041-in-app-notifications.md)

## Context

ADR 0041 decided what is worth telling and kept it inside the app, opening a place for channels outside it. A budget crossing 80% is news someone wants on their phone, not the next time they open Securo. Web push reaches browsers and, since iOS 16.4, the app added to an iPhone's Home Screen, with no app store and no account at a vendor: the instance signs its own requests with a VAPID key. iOS has its own terms: it asks for permission only from a tap, revokes a page that receives a push and shows nothing, and drops subscriptions without telling the page.

## Decision

- **One switch.** `WEB_PUSH_ENABLED` (off), with `VAPID_PRIVATE_KEY` (base64url of the raw P-256 key, printed by `python -m app.cli generate-vapid-keys`; the public half is derived in `backend/app/core/vapid.py`) and `VAPID_SUBJECT` (`mailto:` or `https://`). Settings refuse to start with the switch on and either missing or invalid. Off, `backend/app/services/web_push.py`, its router `backend/app/api/web_push.py` and `pywebpush` are never imported, and with no channel registered the delivery job is not scheduled (`backend/app/worker.py`).
- **A channel like any other.** `WebPushChannel` is registered by `notification_channels._register_configured`. `notification_service` is unchanged: a notification that asks for attention is queued as a `notification_deliveries` row and sent by `deliver_notifications`, with its retries, lease and skips.
- **Devices belong to a person.** `push_subscriptions` holds one row per browser or installed app: endpoint, its encryption keys, `user_id`, and when the device last confirmed it. Not in a workspace (ADR 0002): which workspace speaks is in the notification. The endpoint is unique, so a device signed in as someone else moves to them. The routes under `/api/notifications/push` read the public key, keep a device and forget one, for the requester only; viewers included, access tokens never.
- **Only push services.** The server posts to the endpoint a browser hands it, so it keeps only `https` endpoints on the hosts browsers use (FCM, Mozilla, Apple, Windows) and checks again before sending: never a request to a host someone typed.
- **What reaches it.** A channel can now carry some kinds by default (`Channel.default_kinds`) for someone it reaches. Reaching needs a device the person turned push on in, which is asking for it, so web push carries `budget_threshold` from the start and every other kind once turned on in the preferences, per workspace as for the app. Turning a kind off there, or push off on the device, stops what is queued too: a delivery checks again before it is sent.
- **The texts are written on the server**, as 0041 foresaw: `web_push.render` writes a short title and line in the person's language (English and Portuguese, English for the rest), and never an amount: a lock screen is read by whoever holds the phone. A tap opens where the in-app notification leads. The `tag` is the notification's id, so a reminder replaces what is still on screen.
- **Sending.** A message goes to every device of the person. A device the push service calls gone (404, 410) is deleted; one it refuses (other 4xx) is skipped; a timeout, 429 or 5xx is tried again, unless another device already got it, so nobody gets it twice. No device left fails the delivery.
- **The browser side.** `frontend/public/push-sw.js`, imported by the generated service worker, shows each push and opens the app on a tap. `frontend/src/lib/web-push.ts` asks for permission from the switch in the notification preferences, subscribes with the instance's key and tells the server; a device with push on subscribes again on every open, and replaces a subscription made with another key. Signing out drops the device's subscription in the browser, and the server forgets it on the next push. On an iPhone in Safari the switch says to add the app to the Home Screen first. Notifications stay in the app either way.

## Consequences

- A new outbound call: the push service of each device someone turned push on in, when one of their notifications asks for attention. It carries the title and line above, encrypted for the device (RFC 8291).
- Changing `VAPID_PRIVATE_KEY` orphans every device; each subscribes again with the new key the next time the app opens on it.
- Texts in languages other than English and Portuguese are a table in `web_push.py`, not the frontend's locale files: the service worker has no translations to use.
- A tap opens the right page, in whichever workspace the app last had open.

## Enforced by

`backend/tests/test_web_push.py` (a budget at 80% sent to a device, turned off in the preferences and on the device, other kinds when asked for, gone and failing devices, known hosts only, settings, texts in every language), `backend/tests/test_notification_channels.py`, `backend/tests/test_workspace_boundary_schema.py`, `backend/tests/test_write_permission_coverage.py`, `backend/tests/api_contract/`, `frontend/src/lib/web-push.test.ts`, `frontend/src/components/notification-preferences.test.tsx`. The tests run with the switch on; nothing checks that the off path imports nothing (as for every switch, ADR 0004).
