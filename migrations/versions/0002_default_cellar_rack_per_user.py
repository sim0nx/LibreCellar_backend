# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Default cellar rack per user.

Revision ID: 0002
Revises: initial
Create Date: 2026-11-29 02:31:39.171982

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: str | Sequence[str] | None = 'initial'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
  """Add users.default_location_id."""
  with op.batch_alter_table('users', schema=None) as batch_op:
    batch_op.add_column(sa.Column('default_location_id', sa.String(length=64), nullable=True))


def downgrade() -> None:
  """Drop users.default_location_id."""
  with op.batch_alter_table('users', schema=None) as batch_op:
    batch_op.drop_column('default_location_id')
