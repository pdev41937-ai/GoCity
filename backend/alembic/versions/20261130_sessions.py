"""Persist revocable JWT sessions."""
from alembic import op
from sqlalchemy import inspect
from backend.models import AuthSession

revision = "20261130_sessions"
down_revision = "20261130_private_files"


def upgrade():
    connection = op.get_bind()
    if not op.get_context().as_sql and not inspect(connection).has_table("auth_sessions"):
        AuthSession.__table__.create(connection)


def downgrade():
    op.drop_table("auth_sessions")
