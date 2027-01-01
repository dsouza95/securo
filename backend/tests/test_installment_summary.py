"""Installments summary for the dashboard widget (/api/dashboard/installments)."""
import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.models.account import Account
from app.models.transaction import Transaction
from app.services.installment_summary_service import clean_description


def _month(offset: int) -> date:
    first = date.today().replace(day=1)
    year, month = divmod(first.month - 1 + offset, 12)
    return date(first.year + year, month + 1, 1)


async def _card(session, test_user, test_workspace) -> Account:
    card = Account(
        id=uuid.uuid4(), user_id=test_user.id, workspace_id=test_workspace.id,
        name="Card", type="credit_card", balance=Decimal("0"), currency="BRL",
    )
    session.add(card)
    await session.commit()
    return card


def _installment(card, test_user, test_workspace, *, number, total, month, amount="100.00",
                 description=None, purchase=None, status="posted", type_="debit", plan_total="300.00"):
    day = month.replace(day=10)
    return Transaction(
        id=uuid.uuid4(), user_id=test_user.id, workspace_id=test_workspace.id, account_id=card.id,
        description=description or f"NOTEBOOK STORE {number:02d}/{total:02d}",
        amount=Decimal(amount), amount_primary=Decimal(amount), currency="BRL",
        date=day, effective_date=day, type=type_, source="sync", status=status,
        installment_number=number, total_installments=total,
        installment_total_amount=Decimal(plan_total), installment_purchase_date=purchase or _month(-1),
    )


@pytest.mark.parametrize("raw,expected", [
    ("NOTEBOOK STORE 03/10", "NOTEBOOK STORE"),
    ("Loja X PARC 3/10", "Loja X"),
    ("SHOP (02/06)", "SHOP"),
    ("NO COUNTER", "NO COUNTER"),
    ("10/10", "10/10"),
])
def test_clean_description(raw, expected):
    assert clean_description(raw) == expected


@pytest.mark.asyncio
async def test_month_total_and_committed(client, auth_headers, session, test_user, test_workspace):
    card = await _card(session, test_user, test_workspace)
    session.add_all([
        # Plan A: 1/3 last month (out of range), 2/3 this month, 3/3 next month (pending).
        _installment(card, test_user, test_workspace, number=1, total=3, month=_month(-1)),
        _installment(card, test_user, test_workspace, number=2, total=3, month=_month(0)),
        _installment(card, test_user, test_workspace, number=3, total=3, month=_month(1), status="pending"),
        # Plan B: starts next month, 2 installments of 50.
        _installment(card, test_user, test_workspace, number=1, total=2, month=_month(1), amount="50.00",
                     description="SOFA 01/02", purchase=_month(0), plan_total="100.00", status="pending"),
        _installment(card, test_user, test_workspace, number=2, total=2, month=_month(2), amount="50.00",
                     description="SOFA 02/02", purchase=_month(0), plan_total="100.00", status="pending"),
        # Not installments, or not spending: ignored.
        _installment(card, test_user, test_workspace, number=1, total=1, month=_month(0), description="ONE-OFF"),
        _installment(card, test_user, test_workspace, number=2, total=3, month=_month(0), type_="credit",
                     description="REFUND 02/03"),
    ])
    await session.commit()

    response = await client.get("/api/dashboard/installments", params={"month": _month(0).isoformat()}, headers=auth_headers)
    assert response.status_code == 200
    data = response.json()

    assert data["month"] == _month(0).strftime("%Y-%m")
    assert data["month_total"] == 100.0
    assert data["month_count"] == 1
    assert data["committed_total"] == 200.0
    assert data["committed_by_month"] == [
        {"month": _month(1).strftime("%Y-%m"), "total": 150.0},
        {"month": _month(2).strftime("%Y-%m"), "total": 50.0},
    ]
    assert data["active_plans"] == 2

    plans = {p["description"]: p for p in data["plans"]}
    assert plans["NOTEBOOK STORE"] == {
        "description": "NOTEBOOK STORE", "account_id": str(card.id), "current_number": 2,
        "total_installments": 3, "installment_amount": 100.0, "remaining_count": 1,
        "remaining_amount": 100.0, "last_month": _month(1).strftime("%Y-%m"), "in_month": True,
    }
    assert plans["SOFA"]["current_number"] == 0
    assert plans["SOFA"]["remaining_count"] == 2
    assert plans["SOFA"]["in_month"] is False


@pytest.mark.asyncio
async def test_lists_every_plan_most_expensive_installment_first(client, auth_headers, session, test_user, test_workspace):
    card = await _card(session, test_user, test_workspace)
    amounts = ["30.00", "250.00", "75.00", "120.00", "15.00", "400.00", "60.00", "90.00", "200.00", "45.00"]
    session.add_all([
        _installment(card, test_user, test_workspace, number=1, total=2, month=_month(0), amount=amount,
                     description=f"SHOP {i} 01/02", plan_total=str(Decimal(amount) * 2))
        for i, amount in enumerate(amounts)
    ])
    await session.commit()

    response = await client.get("/api/dashboard/installments", params={"month": _month(0).isoformat()}, headers=auth_headers)
    plans = response.json()["plans"]

    assert len(plans) == len(amounts)
    assert [p["installment_amount"] for p in plans] == sorted((float(a) for a in amounts), reverse=True)


@pytest.mark.asyncio
async def test_account_filter_and_workspace_boundary(client, auth_headers, session, test_user, test_workspace):
    card = await _card(session, test_user, test_workspace)
    session.add(_installment(card, test_user, test_workspace, number=1, total=2, month=_month(0)))
    await session.commit()

    other = await client.get(
        "/api/dashboard/installments",
        params={"month": _month(0).isoformat(), "account_ids": [str(uuid.uuid4())]},
        headers=auth_headers,
    )
    assert other.status_code == 200
    assert other.json()["month_count"] == 0

    mine = await client.get(
        "/api/dashboard/installments",
        params={"month": _month(0).isoformat(), "account_ids": [str(card.id)]},
        headers=auth_headers,
    )
    assert mine.json()["month_count"] == 1


@pytest.mark.asyncio
async def test_empty(client, auth_headers):
    response = await client.get("/api/dashboard/installments", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["month_total"] == 0 and data["committed_total"] == 0 and data["plans"] == []


@pytest.mark.asyncio
async def test_installments_follow_the_financial_month(client, auth_headers, session, test_user, test_workspace):
    """The widget's months are the dashboard's (ADR 0105): from the 21st, keyed by the month they end in."""
    test_workspace.financial_month_mode = "fixed_day"
    test_workspace.financial_month_day = 21
    card = await _card(session, test_user, test_workspace)
    rows = []
    for number, day in ((1, date(2026, 5, 20)), (2, date(2026, 5, 25)), (3, date(2026, 6, 25))):
        row = _installment(card, test_user, test_workspace, number=number, total=3, month=day, purchase=date(2026, 5, 1))
        row.date = row.effective_date = day
        rows.append(row)
    session.add_all(rows)
    await session.commit()

    response = await client.get("/api/dashboard/installments", params={"month": "2026-06-01"}, headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    # 20 May closes the month before; 25 May is June's, 25 June is July's.
    assert (data["month"], data["month_total"], data["month_count"]) == ("2026-06", 100.0, 1)
    assert data["committed_by_month"] == [{"month": "2026-07", "total": 100.0}]
