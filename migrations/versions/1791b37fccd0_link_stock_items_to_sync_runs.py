
"""link stock items to sync runs

Revision ID: 1791b37fccd0
Revises: 844107cbb071
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "1791b37fccd0"
down_revision: Union[str, Sequence[str], None] = "844107cbb071"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "stock_sync_items",
        sa.Column("run_id", sa.Integer(), nullable=True),
    )

    op.create_index(
        "ix_stock_sync_items_run_id",
        "stock_sync_items",
        ["run_id"],
        unique=False,
    )

    op.create_foreign_key(
        "fk_stock_sync_items_run_id_stock_sync_runs",
        "stock_sync_items",
        "stock_sync_runs",
        ["run_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_stock_sync_items_run_id_stock_sync_runs",
        "stock_sync_items",
        type_="foreignkey",
    )

    op.drop_index(
        "ix_stock_sync_items_run_id",
        table_name="stock_sync_items",
    )

    op.drop_column(
        "stock_sync_items",
        "run_id",
    )
