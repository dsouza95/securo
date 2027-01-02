"""Whether a budget is on track for the month (ADR 0120)."""
from datetime import date
from decimal import Decimal

import pytest

from app.core.app_clock import app_today
from app.models.budget import Budget
from app.models.transaction import Transaction
from app.services.budget_service import budget_pace, month_end_at_pace

DEC = date(2026, 12, 1)
D = Decimal


def test_steady_spending_is_on_track():
    # Day 10 of 31: a steady pace has used 10/31 of R$ 1.000, R$ 322,58.
    pace, expected = budget_pace(D("1000"), D("330"), D("330"), DEC, date(2026, 12, 10))
    assert (pace, expected) == ("on_track", D("322.58"))


def test_spending_well_above_a_steady_pace_is_ahead():
    assert budget_pace(D("1000"), D("400"), D("400"), DEC, date(2026, 12, 10))[0] == "ahead"


def test_a_tolerance_keeps_small_overshoots_on_track():
    # 10% above R$ 322,58 is R$ 354,84.
    assert budget_pace(D("1000"), D("354"), D("354"), DEC, date(2026, 12, 10))[0] == "on_track"
    assert budget_pace(D("1000"), D("356"), D("356"), DEC, date(2026, 12, 10))[0] == "ahead"


def test_what_is_known_to_come_can_take_it_over():
    assert budget_pace(D("1000"), D("200"), D("1200"), DEC, date(2026, 12, 10))[0] == "will_exceed"


def test_spent_more_than_the_budget_is_over():
    assert budget_pace(D("1000"), D("1001"), D("1001"), DEC, date(2026, 12, 10))[0] == "over"


def test_an_ended_month_is_over_or_on_track():
    assert budget_pace(D("1000"), D("999"), D("999"), DEC, date(2027, 1, 3)) == ("on_track", D("1000"))
    assert budget_pace(D("1000"), D("1001"), D("1001"), DEC, date(2027, 1, 3))[0] == "over"


def test_no_pace_without_a_budget_or_before_the_month():
    assert budget_pace(None, D("10"), D("10"), DEC, date(2026, 12, 10)) == (None, None)
    assert budget_pace(D("0"), D("10"), D("10"), DEC, date(2026, 12, 10)) == (None, None)
    assert budget_pace(D("1000"), D("0"), D("0"), DEC, date(2026, 11, 20)) == (None, None)


def test_the_last_day_expects_the_whole_budget():
    assert budget_pace(D("1000"), D("990"), D("990"), DEC, date(2026, 12, 31)) == ("on_track", D("1000.00"))


def test_the_month_end_at_the_current_pace():
    # R$ 480 in 7 days of a 31-day month: R$ 2.125,71 by its end.
    assert month_end_at_pace(D("480"), DEC, date(2026, 12, 7)) == D("2125.71")
    assert month_end_at_pace(D("480"), DEC, date(2026, 12, 31)) == D("480.00")


def test_no_month_end_at_pace_outside_the_month():
    assert month_end_at_pace(D("480"), DEC, date(2026, 11, 30)) is None
    assert month_end_at_pace(D("480"), DEC, date(2027, 1, 1)) is None


def test_a_financial_month_paces_over_its_own_days():
    """21 Dec to 20 Jan (ADR 0105): 31 days, over on the 21st, not 31 days after a 1st."""
    start, end = date(2026, 12, 21), date(2027, 1, 21)
    assert budget_pace(D("1000"), D("300"), D("300"), start, date(2026, 12, 30), end) == ("on_track", D("322.58"))
    # 21 Jan to 20 Feb: still running on a day the calendar month would have ended.
    start, end = date(2027, 1, 21), date(2027, 2, 21)
    assert budget_pace(D("1000"), D("990"), D("990"), start, date(2027, 2, 20), end) == ("on_track", D("1000.00"))
    assert month_end_at_pace(D("310"), start, date(2027, 2, 20), end) == D("310.00")
    assert month_end_at_pace(D("310"), start, end, end) is None


@pytest.mark.asyncio
async def test_the_comparison_says_where_each_budget_stands(
    client, auth_headers, session, test_user, test_workspace, test_account, test_categories,
):
    today = app_today()
    month = today.replace(day=1)
    food = test_categories[0]
    session.add(Budget(
        user_id=test_user.id, workspace_id=test_workspace.id, category_id=food.id,
        month=month, amount=D("100.00"), currency="BRL",
    ))
    # More than the whole budget already, posted and pending together.
    for status, amount in (("posted", D("80.00")), ("pending", D("30.00"))):
        session.add(Transaction(
            user_id=test_user.id, workspace_id=test_workspace.id, account_id=test_account.id,
            category_id=food.id, description=f"Food {status}", amount=amount, currency="BRL",
            date=today, effective_date=today, type="debit", source="manual", status=status,
        ))
    await session.commit()

    response = await client.get(
        "/api/budgets/comparison", params={"month": month.isoformat()}, headers=auth_headers,
    )
    assert response.status_code == 200
    row = next(r for r in response.json() if r["category_id"] == str(food.id))
    assert D(row["spent_to_date"]) == D("110.00")
    assert row["pace"] == "over"
    assert row["expected_to_date"] is not None
    assert row["month_end_at_pace"] is not None


@pytest.mark.asyncio
async def test_the_comparison_paces_over_the_financial_month(
    client, auth_headers, session, test_user, test_workspace, test_account, test_categories,
):
    """An ended month from the 21st counts its own days, and expects its whole budget."""
    test_workspace.financial_month_mode = "fixed_day"
    test_workspace.financial_month_day = 21
    food = test_categories[0]
    session.add(Budget(
        user_id=test_user.id, workspace_id=test_workspace.id, category_id=food.id,
        month=date(2026, 6, 1), amount=D("100.00"), currency="BRL",
    ))
    # Keyed June: 21 May to 20 June. The last row is July's.
    for day, amount in ((date(2026, 5, 21), "40.00"), (date(2026, 6, 20), "20.00"), (date(2026, 6, 21), "500.00")):
        session.add(Transaction(
            user_id=test_user.id, workspace_id=test_workspace.id, account_id=test_account.id,
            category_id=food.id, description="Food", amount=D(amount), currency="BRL",
            date=day, effective_date=day, type="debit", source="manual", status="posted",
        ))
    await session.commit()

    response = await client.get(
        "/api/budgets/comparison", params={"month": "2026-06-01"}, headers=auth_headers,
    )
    assert response.status_code == 200
    row = next(r for r in response.json() if r["category_id"] == str(food.id))
    assert D(row["spent_to_date"]) == D("60.00")
    assert row["pace"] == "on_track"
    assert D(row["expected_to_date"]) == D("100.00")
