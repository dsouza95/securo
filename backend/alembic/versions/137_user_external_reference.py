"""the operator's own reference for an account it opened

A managed instance's operator opens accounts in one call (#1965) and names
each one with a reference of its choosing. Unique, so a retried call finds the
account it already opened instead of opening a second one. Null for every
account opened any other way.

Those accounts are born with no password anyone knows, and the password column
is never empty, so `password_set_at` says whether the person set one: null
until they do. Existing accounts are stamped now, except the ones that never
had a typed password: the shells of removed accounts and the accounts an
identity provider created.

This fork shipped its push_subscriptions as revision 136, now 184. A database
that ran it is stamped 136 without user_quotas, so alembic never creates that
table and comes here next: it is created now (ADR 0010).

Revision ID: 137
Revises: 136
"""

import importlib.util
from pathlib import Path
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "137"
down_revision: Union[str, None] = "136"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _create_user_quotas() -> None:
    path = Path(__file__).with_name("136_user_quotas.py")
    spec = importlib.util.spec_from_file_location("user_quotas", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.upgrade()


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("user_quotas"):
        _create_user_quotas()

    op.add_column("users", sa.Column("external_reference", sa.String(255), nullable=True))
    op.create_index(
        "ix_users_external_reference", "users", ["external_reference"], unique=True
    )
    op.add_column("users", sa.Column("password_set_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(
        "UPDATE users SET password_set_at = now() "
        "WHERE email NOT LIKE 'removed-%@removed.invalid' "
        "AND (preferences ->> 'auth_provider') IS NULL"
    )


def downgrade() -> None:
    op.drop_column("users", "password_set_at")
    op.drop_index("ix_users_external_reference", table_name="users")
    op.drop_column("users", "external_reference")
