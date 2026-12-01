"""Version fares and add billing, commission snapshots, and driver declines."""
from alembic import op
import sqlalchemy as sa

from backend.models import (
    Booking, CommissionPolicy, DriverDecline, DriverSubscription, Fare,
    OTPThrottle, PaymentEvent, PaymentOrder, Refund, SupportTicket,
)

revision = "20261201_fares_billing"
down_revision = "20261130_support"

DEFAULTS = (
    ("Bike Taxi", 20, 2, 8), ("Auto Rickshaw", 25, 1.2, 20),
    ("Mini Car", 60, 3, 20), ("Sedan", 72, 3, 24), ("SUV", 90, 3, 30),
    ("Bike Courier", 30, 2, 10), ("Small Parcel", 30, 2, 10),
)


def upgrade():
    connection = op.get_bind()
    offline = op.get_context().as_sql
    if not offline:
        inspector = sa.inspect(connection)
        for model, names in (
            (Fare, ("included_km", "pricing_version")),
            (Booking, ("fare_breakdown", "commission_snapshot", "completed_at")),
            (SupportTicket, ("priority",)),
        ):
            table = model.__table__
            existing = {column["name"] for column in inspector.get_columns(table.name)}
            for name in names:
                if name not in existing:
                    op.add_column(table.name, table.c[name].copy())
        for model in (CommissionPolicy, DriverDecline, OTPThrottle, PaymentOrder, DriverSubscription, Refund, PaymentEvent):
            model.__table__.create(connection, checkfirst=True)
    fares = Fare.__table__
    for category, base, included, rate in DEFAULTS:
        op.execute(fares.update().where((fares.c.category == category) & (fares.c.pricing_version == "legacy"))
            .values(base_fare=base, included_km=included, per_km=rate, pricing_version="distance-v1"))
    policy = CommissionPolicy.__table__
    op.execute(policy.insert().from_select(["id", "basic_bps"], sa.select(sa.literal(1), sa.literal(1000))
        .where(~sa.exists(sa.select(policy.c.id).where(policy.c.id == 1)))))


def downgrade():
    raise RuntimeError("This migration stores financial and pricing history. Restore the pre-migration backup.")
