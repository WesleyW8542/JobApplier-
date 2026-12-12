"""discovery interval in minutes

Revision ID: 7c1d2e3f4a5b
Revises: 66b72d155010
Create Date: 2026-12-11 22:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '7c1d2e3f4a5b'
down_revision: Union[str, Sequence[str], None] = '66b72d155010'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'automation_settings',
        sa.Column('discovery_interval_minutes', sa.Integer(), nullable=False, server_default='360'),
    )
    op.execute(
        "UPDATE automation_settings SET discovery_interval_minutes = discovery_interval_hours * 60"
    )
    op.drop_column('automation_settings', 'discovery_interval_hours')


def downgrade() -> None:
    op.add_column(
        'automation_settings',
        sa.Column('discovery_interval_hours', sa.Integer(), nullable=False, server_default='6'),
    )
    op.execute(
        "UPDATE automation_settings SET discovery_interval_hours = "
        "GREATEST(1, discovery_interval_minutes / 60)"
    )
    op.drop_column('automation_settings', 'discovery_interval_minutes')
