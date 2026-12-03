"""Add SMS login challenges and single-use registration grants."""
from alembic import op
from sqlalchemy.schema import CreateIndex, CreateTable

from backend.models import MobileChallenge

revision = "20261203_mobile_auth"
down_revision = "20261202_email_otp"


def upgrade() -> None:
    table = MobileChallenge.__table__
    if op.get_context().as_sql:
        op.execute(CreateTable(table, if_not_exists=True))
        for index in table.indexes:
            op.execute(CreateIndex(index, if_not_exists=True))
        return
    table.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.drop_table("mobile_auth_challenges")
