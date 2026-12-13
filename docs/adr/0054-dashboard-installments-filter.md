# 0054. The dashboard can count spending with or without installments

- Status: Accepted
- Date: 2026-12-03
- Origin: telling what a month really cost apart from what was already committed in installments

## Context

A purchase in installments lands as one row per month, so a month's spending mixes what was decided that month with what was decided months ago. People want to see each part on its own: day-to-day spending without the installments, or only what is financed.

## Decision

- **One definition of an installment.** A row with `total_installments > 1` and an `installment_number`, the same test the installments widget uses: `is_installment`, `installment_scope_filter` and `in_installment_scope` in `backend/app/services/_query_filters.py`.
- **One filter, three values:** `all` (default), `without`, `only`, as the `installments` query parameter on `/api/dashboard/summary`, `/api/dashboard/spending-by-category`, `/api/dashboard/monthly-trend`, `/api/transactions` and `/api/transactions/calendar`.
- **It narrows what adds up spending and income, never balances.** The summary's balances, the calendar's daily balances and the projected balance keep every row.
- **Recurring rules are never installments**, so `only` leaves their projections out and `without` keeps them.
- **Raw amounts while it is on**, as under a collection (issue #105): the share-of-split adjustments read every row of a month, so they stay off and the numbers stay consistent with each other.
- **On the dashboard** it is a select in the header (`frontend/src/pages/dashboard.tsx`, values in `frontend/src/lib/installment-scope.ts`), kept in the URL as `installments` like the month and the view, and handed to every widget and to the drill-down panel.

- **Amended 2026-12-03: the transactions page too.** The same filter is in its filter menu (desktop and phone, `frontend/src/components/transactions-filter-bar.tsx`, `frontend/src/components/mobile-transactions-filter-menu.tsx`), kept in the URL as `installments`, and applied to the list, the calendar and `/api/transactions/export`, so an export holds what the list shows.
- **Amended 2026-12-13: budgets too.** `/api/budgets/comparison` takes `installments` (`budget_service.get_budget_vs_actual`), with the same rules as the dashboard (no share-of-split adjustments, no recurring projections under `only`). The dashboard's category rows read their budget, last month and pace (ADR 0055) from it under the filter.

## Consequences

- "Without installments" shows what the month's own decisions cost; "Installments only" shows what is financed, month by month.
- With the filter on, a shared expense counts in full, not as the viewer's share.
- The installments widget itself ignores the filter: it is about installments either way.

## Enforced by

`backend/tests/test_dashboard_installments_filter.py`, `frontend/src/lib/installment-scope.test.ts`, `frontend/src/pages/dashboard.test.tsx`, `frontend/src/pages/transactions-installments.test.tsx`.
