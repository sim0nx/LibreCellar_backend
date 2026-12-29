# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""OIDC logins and API keys.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-30 00:30:31.160623

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0003'
down_revision: str | Sequence[str] | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
  """Add API keys, OIDC identities and tickets; users may have no password."""
  op.create_table(
    'oidc_tickets',
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('issuer', sa.String(length=255), nullable=False),
    sa.Column('subject', sa.String(length=255), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=True),
    sa.Column('username', sa.String(length=64), nullable=True),
    sa.Column('first_name', sa.String(length=100), nullable=True),
    sa.Column('last_name', sa.String(length=100), nullable=True),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('token_hash', name=op.f('pk_oidc_tickets')),
  )
  op.create_table(
    'api_keys',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('key_id', sa.String(length=16), nullable=False),
    sa.Column('secret_hash', sa.String(length=64), nullable=False),
    sa.Column('can_write', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_api_keys_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_api_keys')),
  )
  with op.batch_alter_table('api_keys', schema=None) as batch_op:
    batch_op.create_index(batch_op.f('ix_api_keys_key_id'), ['key_id'], unique=True)
    batch_op.create_index(batch_op.f('ix_api_keys_user_id'), ['user_id'], unique=False)

  op.create_table(
    'oidc_identities',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('issuer', sa.String(length=255), nullable=False),
    sa.Column('subject', sa.String(length=255), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_oidc_identities_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_oidc_identities')),
    sa.UniqueConstraint('issuer', 'subject', name=op.f('uq_oidc_identities_issuer')),
  )
  with op.batch_alter_table('oidc_identities', schema=None) as batch_op:
    batch_op.create_index(batch_op.f('ix_oidc_identities_user_id'), ['user_id'], unique=False)

  with op.batch_alter_table('users', schema=None) as batch_op:
    batch_op.add_column(sa.Column('awaiting_approval', sa.Boolean(), server_default=sa.false(), nullable=False))
    batch_op.alter_column('password_hash', existing_type=sa.VARCHAR(length=255), nullable=True)


def downgrade() -> None:
  """Drop them; users without a password keep their account, an admin can set one."""
  op.execute("UPDATE users SET password_hash = '!' WHERE password_hash IS NULL")
  with op.batch_alter_table('users', schema=None) as batch_op:
    batch_op.alter_column('password_hash', existing_type=sa.VARCHAR(length=255), nullable=False)
    batch_op.drop_column('awaiting_approval')

  with op.batch_alter_table('oidc_identities', schema=None) as batch_op:
    batch_op.drop_index(batch_op.f('ix_oidc_identities_user_id'))

  op.drop_table('oidc_identities')
  with op.batch_alter_table('api_keys', schema=None) as batch_op:
    batch_op.drop_index(batch_op.f('ix_api_keys_user_id'))
    batch_op.drop_index(batch_op.f('ix_api_keys_key_id'))

  op.drop_table('api_keys')
  op.drop_table('oidc_tickets')
