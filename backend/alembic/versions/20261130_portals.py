"""Create the baseline schema or upgrade an existing development database."""
from alembic import op
from sqlalchemy import inspect, text
from backend.database import Base
from backend.models import Booking, DriverProfile

revision = "20261130_portals"
down_revision = None

ADDITIONS = {
    Booking.__table__: ("delivery_otp", "route", "package", "scheduled_at", "code_attempts"),
    DriverProfile.__table__: ("location_updated_at",),
}


def upgrade():
    if op.get_context().as_sql:
        Base.metadata.create_all(op.get_bind(), checkfirst=False)
        return
    connection = op.get_bind()
    existing = inspect(connection)
    for table, columns in ADDITIONS.items():
        if not existing.has_table(table.name):
            continue
        current = {column["name"] for column in existing.get_columns(table.name)}
        for name in columns:
            if name not in current:
                op.add_column(table.name, table.c[name].copy())
        if table is Booking.__table__ and "uq_active_driver_booking" not in {index["name"] for index in existing.get_indexes(table.name)}:
            active = text("status IN ('accepted','arriving','arrived','in_progress','package_picked_up','out_for_delivery')")
            op.create_index("uq_active_driver_booking", table.name, ["driver_id"], unique=True, sqlite_where=active, postgresql_where=active)
    Base.metadata.create_all(connection)


def downgrade():
    raise RuntimeError("Downgrading this baseline would remove booking data. Restore the pre-migration backup.")
