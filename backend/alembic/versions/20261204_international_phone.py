"""Allow international SMS challenges and enforce unique phone identities."""
from alembic import op
import sqlalchemy as sa

from backend.models import User
from backend.phone_numbers import phone_identity

revision = "20261204_international_phone"
down_revision = "20261203_mobile_auth"


def upgrade() -> None:
    context = op.get_context()
    if context.dialect.name == "postgresql":
        op.alter_column("mobile_auth_challenges", "phone", existing_type=sa.String(10), type_=sa.String(16))
        op.execute("ALTER TABLE mobile_auth_challenges ADD COLUMN IF NOT EXISTS requested_role VARCHAR(20)")
        op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS demo_account BOOLEAN NOT NULL DEFAULT FALSE")
    elif not context.as_sql:
        schema = sa.inspect(op.get_bind())
        if not any(column["name"] == "requested_role" for column in schema.get_columns("mobile_auth_challenges")):
            op.add_column("mobile_auth_challenges", sa.Column("requested_role", sa.String(20)))
        if not any(column["name"] == "demo_account" for column in schema.get_columns("users")):
            op.add_column("users", sa.Column("demo_account", sa.Boolean(), nullable=False, server_default=sa.false()))

    if not context.as_sql:
        users = sa.table("users", sa.column("phone", sa.String(16)))
        identity = phone_identity(users.c.phone)
        duplicates = sa.select(sa.literal(1)).select_from(users).group_by(identity).having(sa.func.count() > 1).limit(1)
        if op.get_bind().execute(duplicates).first() is not None:
            raise RuntimeError("Resolve duplicate user phone identities before upgrading mobile authentication.")

    index = next(index for index in User.__table__.indexes if index.name == "uq_users_phone_identity")
    op.execute(sa.schema.CreateIndex(index, if_not_exists=True))


def downgrade() -> None:
    op.drop_index("uq_users_phone_identity", table_name="users")
    op.drop_column("users", "demo_account")
    op.drop_column("mobile_auth_challenges", "requested_role")
