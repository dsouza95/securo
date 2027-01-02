# 0120. A budget says whether it is on track for the month

- Status: Accepted
- Date: 2026-12-07
- Origin: seeing during the month that a budget (food, say) is heading over, not only once it is

## Context

A budget bar compares the month's spending with its limit. Half a budget used on the 25th is fine; half used on the 5th is not, and the bar looks the same. People want to know, while there is time to change course, whether a budget is on track.

## Decision

- **One verdict per budget, computed on the server.** `budget_pace` in `backend/app/services/budget_service.py` is a pure function; `get_budget_vs_actual` adds `spent_to_date`, `expected_to_date` and `pace` to each row, so the Budgets page, the dashboard and the MCP tool `get_budget_vs_actual` say the same thing.
- **Spent to date** is posted spending plus pending charges dated up to today: a card purchase is spent the day it is made, not when it posts.
- **Expected to date** is a steady pace: the budget times the days gone by, today included, over the days in the month. The month is the workspace's financial month (ADR 0105).
- **At this pace** (`month_end_at_pace`): what the month ends at if spending keeps the pace it has had so far, spent to date × days in the month ÷ days gone by. Only while the month is under way.
- **The verdict**, first that applies:
  - `over`: spent more than the budget.
  - `will_exceed`: not yet, but the month's projection (pending charges, recurring items) goes over it.
  - `ahead`: spent more than `PACE_TOLERANCE` (110%) of a steady pace, so one purchase early in the month doesn't flag a budget on its own.
  - `on_track`: none of those.
- **Only a month that has started has a pace.** A month that has ended is `over` or `on_track`; one that hasn't started has none.
- **On screen**, a badge beside the category (`frontend/src/components/budget-pace.tsx`) and a tick on the bar where a steady pace would be today (`frontend/src/components/budget-spending-progress.tsx`). The badge's tooltip is three short rows in whole units: spent, budget to date (the expected-to-date figure, named after the budget so it reads without context), at this pace.
  - The Budgets page shows it for saved limits, not while one is being edited.
  - It's hidden under a collection, because the verdict counts every account.
  - On the dashboard it follows the installments filter (ADR 0119): `/api/budgets/comparison` takes `installments` and computes spending and pace through it (amended 2026-12-13; it was hidden under the filter before).

## Consequences

- A steady pace suits spending spread through the month (food, transport). A budget paid in one go, like rent or a card bill in accrual mode (ADR 0018), looks ahead of pace before its due date or behind after it. The projection catches part of that through `will_exceed`, but the badge is a hint, not a forecast.

## Enforced by

`backend/tests/test_budget_pace.py`, `frontend/src/pages/budgets.test.tsx`, `frontend/src/pages/dashboard.test.tsx`.
