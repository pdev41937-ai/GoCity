"""Add verified email addresses and email-only OTP challenges."""
from alembic import op
import sqlalchemy as sa

from backend.models import EmailOTPChallenge

revision = "20261202_email_otp"
down_revision = "20261201_fares_billing"


def upgrade():
    if op.get_context().as_sql:
        # The baseline already emits the complete model for a fresh offline install.
        return
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    if "email" not in {column["name"] for column in inspector.get_columns("users")}:
        op.add_column("users", sa.Column("email", sa.String(254), nullable=True))
    if "ix_users_email" not in {index["name"] for index in inspector.get_indexes("users")}:
        op.create_index("ix_users_email", "users", ["email"], unique=True)
    EmailOTPChallenge.__table__.create(connection, checkfirst=True)


def downgrade():
    raise RuntimeError("This migration stores verified email addresses. Restore the pre-migration backup.")
