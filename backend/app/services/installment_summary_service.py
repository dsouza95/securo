"""Installments (parcelas) at a glance, for the dashboard widget.

A purchase split into N installments shows up as N transactions, each with
`installment_number` / `total_installments`. Bank sync usually delivers the
future ones ahead of time as pending rows, so the month each installment is
billed in, and what is still to come, can be read straight from the ledger.

Months follow the same attribution as every other report (`reporting_date_col`:
the card bill in accrual mode, the transaction date in cash mode), so the
widget's month total agrees with the rest of the dashboard. A month is the
workspace's financial month (ADR 0105), the calendar's unless it set a rule.

Synced installments carry no series id (only the manual series endpoint sets
`installment_series_id`), so a purchase is recognised by its account, purchase
date, installment count, total and description with the "NN/NN" counter
removed. Manual series use their id.
"""
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.app_clock import app_today
from app.core.config import get_settings
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.dashboard import InstallmentMonthTotal, InstallmentPlan, InstallmentsSummary
from app.services import financial_month
from app.services._query_filters import counts_as_user_pnl_row, reporting_date_col
from app.services.admin_service import get_credit_card_accounting_mode
from app.services.viewer_currency import viewer_currency

# "PARC 03/10", " 3/10", "(03/10)" at the end of a description.
_COUNTER = re.compile(r"[\s(]*(?:PARC(?:ELA)?\.?\s*)?\d{1,2}\s*/\s*\d{1,2}\)?\s*$", re.IGNORECASE)


def clean_description(description: str) -> str:
    """The purchase's description without its installment counter."""
    cleaned = _COUNTER.sub("", description or "").strip(" -·")
    return cleaned or (description or "").strip()


@dataclass
class _Plan:
    description: str
    account_id: str
    total_installments: int
    installment_amount: Decimal = Decimal("0")
    current_number: Optional[int] = None
    lowest_future_number: Optional[int] = None
    remaining_count: int = 0
    remaining_amount: Decimal = Decimal("0")
    last_month: Optional[str] = None
    in_month: bool = False
    months: set[str] = field(default_factory=set)


def _plan_key(tx: Transaction) -> tuple:
    if tx.installment_series_id:
        return ("series", tx.installment_series_id)
    return (
        "synced",
        tx.account_id,
        tx.installment_purchase_date,
        tx.total_installments,
        tx.installment_total_amount,
        clean_description(tx.description).upper(),
    )


async def get_installments_summary(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    month: Optional[date] = None,
    account_ids: Optional[list[uuid.UUID]] = None,
) -> InstallmentsSummary:
    rule = await financial_month.load_rule(session, workspace_id)
    span = financial_month.resolve(rule, month, app_today())
    month_start, month_key = span.start, span.key

    user = await session.get(User, user_id)
    primary_currency = user.primary_currency if user else get_settings().default_currency
    viewer = await viewer_currency(session, primary_currency)
    accounting_mode = await get_credit_card_accounting_mode(session)
    report_date = reporting_date_col(accounting_mode)
    amount = func.abs(func.coalesce(viewer.amount(), Transaction.amount))

    stmt = (
        select(Transaction, report_date.label("report_date"), amount.label("amount_viewer"))
        .where(
            Transaction.workspace_id == workspace_id,
            Transaction.type == "debit",
            Transaction.total_installments > 1,
            Transaction.installment_number.is_not(None),
            report_date >= month_start,
            counts_as_user_pnl_row(),
        )
        .order_by(report_date, Transaction.installment_number)
    )
    if account_ids is not None:
        stmt = stmt.where(Transaction.account_id.in_(account_ids))

    plans: dict[tuple, _Plan] = {}
    month_total = Decimal("0")
    month_count = 0
    committed: dict[str, Decimal] = defaultdict(Decimal)

    for tx, row_date, row_amount in (await session.execute(stmt)).all():
        value = Decimal(row_amount or 0)
        key = financial_month.month_of(rule, row_date).key
        plan = plans.get(_plan_key(tx))
        if plan is None:
            plan = plans[_plan_key(tx)] = _Plan(
                description=clean_description(tx.description),
                account_id=str(tx.account_id),
                total_installments=tx.total_installments,
            )
        plan.installment_amount = max(plan.installment_amount, value)
        plan.months.add(key)
        plan.last_month = max(plan.last_month or key, key)
        if key == month_key:
            month_total += value
            month_count += 1
            plan.in_month = True
            plan.current_number = max(plan.current_number or 0, tx.installment_number)
        else:
            committed[key] += value
            plan.remaining_count += 1
            plan.remaining_amount += value
            if plan.lowest_future_number is None or tx.installment_number < plan.lowest_future_number:
                plan.lowest_future_number = tx.installment_number

    # Every purchase, most expensive installment first.
    shown = sorted(plans.values(), key=lambda p: (-p.installment_amount, -p.remaining_amount, p.description))
    return InstallmentsSummary(
        month=month_key,
        month_total=float(month_total),
        month_count=month_count,
        committed_total=float(sum(committed.values(), Decimal("0"))),
        committed_by_month=[
            InstallmentMonthTotal(month=key, total=float(total)) for key, total in sorted(committed.items())
        ],
        active_plans=len(plans),
        plans=[
            InstallmentPlan(
                description=p.description,
                account_id=p.account_id,
                # The installment billed this month, or the last one before the next to come.
                current_number=p.current_number
                if p.current_number is not None
                else max((p.lowest_future_number or 1) - 1, 0),
                total_installments=p.total_installments,
                installment_amount=float(p.installment_amount),
                remaining_count=p.remaining_count,
                remaining_amount=float(p.remaining_amount),
                last_month=p.last_month,
                in_month=p.in_month,
            )
            for p in shown
        ],
    )
