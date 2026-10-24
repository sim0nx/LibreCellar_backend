"""initial schema: users, collection sharing, wines, cellar locations, merchants, grapes,
pictures and login sessions

Revision ID: initial
Revises:
Create Date: 2026-10-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_admin", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("default_owner_id", sa.Integer(), nullable=True),
        sa.Column("first_name", sa.String(length=100), nullable=True),
        sa.Column("last_name", sa.String(length=100), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["default_owner_id"],
            ["users.id"],
            name=op.f("fk_users_default_owner_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
    )
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_users_username"), ["username"], unique=True
        )

    op.create_table(
        "cellar_locations",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("columns", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("temperature_celsius", sa.Float(), nullable=True),
        sa.Column("humidity_percent", sa.Float(), nullable=True),
        sa.Column("color_hex", sa.String(length=16), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_cellar_locations_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cellar_locations")),
    )
    with op.batch_alter_table("cellar_locations", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_cellar_locations_id"), ["id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_cellar_locations_owner_id"), ["owner_id"], unique=False
        )

    op.create_table(
        "collection_shares",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("grantee_id", sa.Integer(), nullable=False),
        sa.Column(
            "permission",
            sa.Enum("read", "write", name="share_permission", native_enum=False),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["grantee_id"],
            ["users.id"],
            name=op.f("fk_collection_shares_grantee_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_collection_shares_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_collection_shares")),
        sa.UniqueConstraint(
            "owner_id", "grantee_id", name=op.f("uq_collection_shares_owner_id")
        ),
    )
    with op.batch_alter_table("collection_shares", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_collection_shares_grantee_id"), ["grantee_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_collection_shares_owner_id"), ["owner_id"], unique=False
        )

    op.create_table(
        "grapes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("color", sa.String(length=8), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_grapes_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_grapes")),
        sa.UniqueConstraint("owner_id", "name", name=op.f("uq_grapes_owner_id")),
    )
    with op.batch_alter_table("grapes", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_grapes_owner_id"), ["owner_id"], unique=False
        )

    op.create_table(
        "images",
        sa.Column("filename", sa.String(length=128), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_images_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("filename", name=op.f("pk_images")),
    )
    with op.batch_alter_table("images", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_images_owner_id"), ["owner_id"], unique=False
        )

    op.create_table(
        "suppliers",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("contact_name", sa.String(length=255), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=64), nullable=True),
        sa.Column("website", sa.String(length=255), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("country", sa.String(length=100), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "type", sa.String(length=64), server_default="Wine Merchant", nullable=False
        ),
        sa.Column("date_added", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_suppliers_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suppliers")),
    )
    with op.batch_alter_table("suppliers", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_suppliers_id"), ["id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_suppliers_owner_id"), ["owner_id"], unique=False
        )

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
    )
    with op.batch_alter_table("user_sessions", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_user_sessions_token_hash"), ["token_hash"], unique=True
        )
        batch_op.create_index(
            batch_op.f("ix_user_sessions_user_id"), ["user_id"], unique=False
        )

    op.create_table(
        "wines",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("vintage", sa.Integer(), nullable=False),
        sa.Column("country", sa.String(length=100), nullable=True),
        sa.Column("region", sa.String(length=100), nullable=True),
        sa.Column("varietal", sa.String(length=100), nullable=True),
        sa.Column("producer", sa.String(length=255), nullable=True),
        sa.Column("wine_type", sa.String(length=32), nullable=False),
        sa.Column("purchase_date", sa.String(length=32), nullable=True),
        sa.Column("alcohol_percent", sa.Float(), nullable=True),
        sa.Column("size", sa.String(length=32), nullable=False),
        sa.Column("tasting_rating", sa.Integer(), nullable=True),
        sa.Column("comments", sa.Text(), nullable=True),
        sa.Column("purchase_price", sa.Float(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("purchase_location", sa.String(length=255), nullable=True),
        sa.Column("photo_url", sa.String(length=512), nullable=True),
        sa.Column("photo_back_url", sa.String(length=512), nullable=True),
        sa.Column("barcode", sa.String(length=64), nullable=True),
        sa.Column("price_tier", sa.String(length=32), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("location_id", sa.String(length=64), nullable=True),
        sa.Column("slot_row", sa.Integer(), nullable=True),
        sa.Column("slot_column", sa.Integer(), nullable=True),
        sa.Column("slot_label", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_wines_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wines")),
    )
    with op.batch_alter_table("wines", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_wines_barcode"), ["barcode"], unique=False)
        batch_op.create_index(batch_op.f("ix_wines_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_wines_name"), ["name"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_wines_owner_id"), ["owner_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("wines", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_wines_owner_id"))
        batch_op.drop_index(batch_op.f("ix_wines_name"))
        batch_op.drop_index(batch_op.f("ix_wines_id"))
        batch_op.drop_index(batch_op.f("ix_wines_barcode"))

    op.drop_table("wines")
    with op.batch_alter_table("user_sessions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_user_sessions_user_id"))
        batch_op.drop_index(batch_op.f("ix_user_sessions_token_hash"))

    op.drop_table("user_sessions")
    with op.batch_alter_table("suppliers", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_suppliers_owner_id"))
        batch_op.drop_index(batch_op.f("ix_suppliers_id"))

    op.drop_table("suppliers")
    with op.batch_alter_table("images", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_images_owner_id"))

    op.drop_table("images")
    with op.batch_alter_table("grapes", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_grapes_owner_id"))

    op.drop_table("grapes")
    with op.batch_alter_table("collection_shares", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_collection_shares_owner_id"))
        batch_op.drop_index(batch_op.f("ix_collection_shares_grantee_id"))

    op.drop_table("collection_shares")
    with op.batch_alter_table("cellar_locations", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_cellar_locations_owner_id"))
        batch_op.drop_index(batch_op.f("ix_cellar_locations_id"))

    op.drop_table("cellar_locations")
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_users_username"))

    op.drop_table("users")
