# 0056. Budget alerts come at the levels an instance sets, at most once a day

- Status: Accepted
- Date: 2026-12-13
- Origin: alerts at 20, 40, 60, 80 and 100% of each budget, without one alert for every budget that crosses a level the same day
- Amends: [0041](0041-in-app-notifications.md), [0051](0051-web-push-notifications.md)

## Context

ADR 0041 tells of a budget at 80% and at 100%, one notification per budget and level. Some people want to hear earlier and more often: every 20%, say. With five levels and a dozen budgets, one notification each would mean several pushes on a busy day, and most of them say the same thing: spending moved.

## Decision

- **Levels are a setting.** `BUDGET_ALERT_LEVELS` (`80,100` by default) lists whole percentages of a month's budget, as before by what was spent and never by the projection (`notification_service._level`). Settings refuse to start with anything else.
- **One notification per person a month for all budgets**, `dedup_key` `budget_threshold:<month>`. Its `data` says the budgets that moved the last time it asked for attention (`budgets`: name, level, spent and limit of each, the fullest first) and keeps the highest level told for each budget this month (`told`).
- **It asks at most once a day.** A budget that reaches a level above what was told for it is news. News asks for attention if a day has passed since the last time; otherwise it waits, and whatever moves meanwhile is told together once the day has passed: a day counted from the last time, not the calendar, so it never comes at midnight. Between alerts what it says follows the spending without asking again.
- **Each budget and level is told once a month**, as before: back under a level and over it again is not news. Every budget under every level resolves the notification; next month starts again.
- **Texts.** One budget reads as before; several read as how many crossed a level, with a line of names and percentages, in the app and on the lock screen alike (no amounts there, ADR 0051).
- The rows of one notification per budget and level kept from before are resolved on the first check.

## Consequences

- An instance that upgrades gets one budget alert per person the first time it checks, for whatever is past a level.
- A level crossed and told a while ago keeps its place in the notification until something else moves.
- Levels are per instance, not per person or workspace.

## Enforced by

`backend/tests/test_notifications.py` (budgets told together within a day, told once per level, old rows resolved, levels setting), `backend/tests/test_web_push.py` (texts for several budgets), `frontend/src/lib/notification-text.test.ts`.
