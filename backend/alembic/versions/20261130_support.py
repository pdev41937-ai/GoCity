"""Add persistent customer support tickets."""
from alembic import op
from sqlalchemy import inspect
from backend.models import SupportTicket

revision = "20261130_support"
down_revision = "20261130_sessions"


def upgrade():
    connection = op.get_bind()
    if not op.get_context().as_sql and not inspect(connection).has_table("support_tickets"):
        SupportTicket.__table__.create(connection)


def downgrade():
    raise RuntimeError("Restore a pre-migration backup to downgrade support tickets.")
