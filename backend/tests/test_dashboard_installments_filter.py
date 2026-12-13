"""The dashboard's installments filter (ADR 0054): all rows, rows that are not
installments, or installments only, on every widget that sums spending."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient

from app.core.app_clock import app_today
from app.models.transaction import Transaction


def _last_month() -> date:
    return (app_today().replace(day=1) - timedelta(days=1)).replace(day=1)


@pytest.fixture
async def month_with_an_installment(session, test_user, test_workspace, test_account, test_categories):
    """Last month: a R$ 300 installment (2/6) and a R$ 50 purchase, same category."""
    month = _last_month()
    day = month.replace(day=10)
    common = dict(
        user_id=test_user.id,
        workspace_id=test_workspace.id,
        account_id=test_account.id,
        category_id=test_categories[0].id,
        currency="BRL",
        date=day,
        effective_date=day,
        type="debit",
        source="manual",
        status="posted",
    )
    session.add_all([
        Transaction(description="NOTEBOOK 02/06", amount=Decimal("300.00"),
                    installment_number=2, total_installments=6, **common),
        Transaction(description="BAKERY", amount=Decimal("50.00"), **common),
    ])
    await session.commit()
    return month


async def _expenses(client: AsyncClient, headers: dict, month: date, scope: str) -> float:
    response = await client.get(
        "/api/dashboard/summary",
        params={"month": month.isoformat(), "installments": scope},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["monthly_expenses"]


@pytest.mark.asyncio
async def test_summary_splits_installments_from_the_rest(client, auth_headers, month_with_an_installment):
    month = month_with_an_installment
    assert await _expenses(client, auth_headers, month, "all") == 350
    assert await _expenses(client, auth_headers, month, "without") == 50
    assert await _expenses(client, auth_headers, month, "only") == 300


@pytest.mark.asyncio
async def test_spending_by_category_follows_the_filter(client, auth_headers, month_with_an_installment):
    totals = {}
    for scope in ("all", "without", "only"):
        response = await client.get(
            "/api/dashboard/spending-by-category",
            params={"month": month_with_an_installment.isoformat(), "installments": scope},
            headers=auth_headers,
        )
        assert response.status_code == 200
        totals[scope] = sum(row["total"] for row in response.json())
    assert totals == {"all": 350, "without": 50, "only": 300}


@pytest.mark.asyncio
async def test_transaction_list_follows_the_filter(client, auth_headers, month_with_an_installment):
    month = month_with_an_installment
    end = (month.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    seen = {}
    for scope in ("all", "without", "only"):
        response = await client.get(
            "/api/transactions",
            params={"from": month.isoformat(), "to": end.isoformat(), "installments": scope},
            headers=auth_headers,
        )
        assert response.status_code == 200
        seen[scope] = sorted(row["description"] for row in response.json()["items"])
    assert seen["only"] == ["NOTEBOOK 02/06"]
    assert "NOTEBOOK 02/06" not in seen["without"] and "BAKERY" in seen["without"]
    assert set(seen["all"]) >= {"NOTEBOOK 02/06", "BAKERY"}


@pytest.mark.asyncio
async def test_calendar_narrows_the_day_but_not_the_balance(client, auth_headers, month_with_an_installment):
    month = month_with_an_installment
    days = {}
    for scope in ("all", "only"):
        response = await client.get(
            "/api/transactions/calendar",
            params={"month": month.isoformat(), "installments": scope},
            headers=auth_headers,
        )
        assert response.status_code == 200
        days[scope] = next(d for d in response.json()["days"] if d["date"] == month.replace(day=10).isoformat())
    assert days["all"]["expense"] == 350
    assert days["only"]["expense"] == 300
    assert [item["description"] for item in days["only"]["items"]] == ["NOTEBOOK 02/06"]
    assert days["only"]["ending_balance"] == days["all"]["ending_balance"]


@pytest.mark.asyncio
async def test_an_unknown_filter_is_refused(client, auth_headers, clean_db):
    response = await client.get("/api/dashboard/summary", params={"installments": "some"}, headers=auth_headers)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_monthly_trend_follows_the_filter(client, auth_headers, month_with_an_installment):
    key = month_with_an_installment.strftime("%Y-%m")
    expenses = {}
    for scope in ("all", "without", "only"):
        response = await client.get(
            "/api/dashboard/monthly-trend", params={"months": 3, "installments": scope}, headers=auth_headers,
        )
        assert response.status_code == 200
        expenses[scope] = next(row["expenses"] for row in response.json() if row["month"] == key)
    assert expenses == {"all": 350, "without": 50, "only": 300}


@pytest.mark.asyncio
async def test_export_follows_the_filter(client, auth_headers, month_with_an_installment):
    response = await client.get(
        "/api/transactions/export", params={"installments": "without"}, headers=auth_headers,
    )
    assert response.status_code == 200
    assert "BAKERY" in response.text
    assert "NOTEBOOK 02/06" not in response.text


@pytest.mark.asyncio
async def test_budgets_count_spending_and_pace_through_the_filter(
    client, auth_headers, session, test_user, test_workspace, month_with_an_installment, test_categories
):
    from app.models.budget import Budget

    month = month_with_an_installment
    session.add(Budget(
        user_id=test_user.id, workspace_id=test_workspace.id, category_id=test_categories[0].id,
        amount=Decimal("400"), month=month, currency="BRL",
    ))
    await session.commit()
    seen = {}
    for scope in ("all", "without", "only"):
        response = await client.get(
            "/api/budgets/comparison",
            params={"month": month.isoformat(), "installments": scope},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        [row] = [row for row in response.json() if row["category_id"] == str(test_categories[0].id)]
        seen[scope] = (float(row["actual_amount"]), row["pace"])
    # A month that is over says on track or over, whatever the filter.
    assert seen == {"all": (350, "on_track"), "without": (50, "on_track"), "only": (300, "on_track")}
