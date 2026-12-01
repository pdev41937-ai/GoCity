"""Add authenticated storage for encrypted driver documents and booking photos."""
from alembic import op
from sqlalchemy import inspect
from backend.models import PrivateFile

revision = "20261130_private_files"
down_revision = "20261130_portals"


def upgrade():
    connection = op.get_bind()
    if not op.get_context().as_sql and not inspect(connection).has_table("private_files"):
        PrivateFile.__table__.create(connection)


def downgrade():
    raise RuntimeError("Restore a pre-migration backup to downgrade private file storage.")
