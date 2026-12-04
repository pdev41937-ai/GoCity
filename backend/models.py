from datetime import datetime
from sqlalchemy import BigInteger, Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, Integer, String, Text, Index, JSON, LargeBinary, UniqueConstraint, false, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql.elements import Grouping
try:
    from .database import Base
    from .phone_numbers import phone_identity
except ImportError:
    from database import Base
    from phone_numbers import phone_identity


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    phone = Column(String(16), unique=True, index=True, nullable=False)
    email = Column(String(254), unique=True, index=True)
    password_hash = Column(String(255), nullable=True)
    role = Column(String(20), nullable=False, default="user")
    language = Column(String(5), default="en")
    is_verified = Column(Boolean, default=False)
    demo_account = Column(Boolean, nullable=False, server_default=false())
    photo_url = Column(String(500))
    created_at = Column(DateTime, default=datetime.utcnow)
    bookings = relationship("Booking", back_populates="user", foreign_keys="Booking.user_id")
    __table_args__ = (
        Index("ix_users_role_phone", "role", "phone"),
        Index("uq_users_phone_identity", Grouping(phone_identity(phone)), unique=True),
    )


class OTPChallenge(Base):
    __tablename__ = "otp_challenges"
    id = Column(Integer, primary_key=True)
    phone = Column(String(16), index=True, nullable=False)
    purpose = Column(String(30), nullable=False)
    otp_hash = Column(String(255), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    attempts = Column(Integer, default=0)
    used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class OTPThrottle(Base):
    __tablename__ = "otp_throttles"
    key = Column(String(64), primary_key=True)
    attempts = Column(Integer, nullable=False)
    resets_at = Column(DateTime, nullable=False)


class MobileChallenge(Base):
    __tablename__ = "mobile_auth_challenges"
    id = Column(String(36), primary_key=True)
    provider_sid = Column(String(34), nullable=False, unique=True)
    phone = Column(String(16), nullable=False, index=True)
    requested_role = Column(String(20))
    enrollment_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    expires_at = Column(DateTime, nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    used = Column(Boolean, nullable=False, default=False)
    registration_hash = Column(String(64), unique=True)
    registration_expires_at = Column(DateTime)


class EmailOTPChallenge(Base):
    __tablename__ = "email_otp_challenges"
    id = Column(String(36), primary_key=True)
    email = Column(String(254), nullable=False)
    account_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    purpose = Column(String(12), nullable=False)
    otp_hash = Column(String(64), nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
    attempts = Column(Integer, nullable=False, default=0)
    used = Column(Boolean, nullable=False, default=False)
    __table_args__ = (Index("ix_email_otp_recipient_purpose", "email", "purpose"),)


class Booking(Base):
    __tablename__ = "bookings"
    id = Column(Integer, primary_key=True)
    reference = Column(String(20), unique=True, index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    service = Column(String(20), nullable=False)
    option_name = Column(String(50), nullable=False)
    pickup = Column(String(255), nullable=False)
    dropoff = Column(String(255), nullable=False)
    status = Column(String(30), default="requested")
    payment_method = Column(String(20), default="cash")
    price = Column(Float, nullable=False)
    fare_breakdown = Column(JSON)
    commission_snapshot = Column(JSON)
    completed_at = Column(DateTime)
    recipient_name = Column(String(100))
    recipient_phone = Column(String(16))
    notes = Column(Text)
    driver_id = Column(Integer, ForeignKey("users.id"))
    ride_start_otp = Column(String(6))
    delivery_otp = Column(String(6))
    route = Column(JSON)
    package = Column(JSON)
    scheduled_at = Column(DateTime)
    code_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    rating = Column(Integer)
    feedback = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    user = relationship("User", back_populates="bookings", foreign_keys=[user_id])
    __table_args__ = (
        Index("ix_bookings_status_service", "status", "service"),
        Index("ix_bookings_user_status", "user_id", "status"),
        Index("uq_active_driver_booking", "driver_id", unique=True,
              sqlite_where=text("status IN ('accepted','arriving','arrived','in_progress','package_picked_up','out_for_delivery')"),
              postgresql_where=text("status IN ('accepted','arriving','arrived','in_progress','package_picked_up','out_for_delivery')")),
    )


class DriverProfile(Base):
    __tablename__ = "driver_profiles"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    city = Column(String(100), nullable=False)
    role = Column(String(30), nullable=False)
    licence_number = Column(String(50))
    document_status = Column(String(20), default="pending")
    is_online = Column(Boolean, default=False)
    vehicle_category = Column(String(50))
    vehicle_number = Column(String(30))
    rc_number = Column(String(50))
    insurance_number = Column(String(50))
    pan_number = Column(String(20))
    aadhaar_last4 = Column(String(4))
    latitude = Column(Float)
    longitude = Column(Float)
    location_updated_at = Column(DateTime)
    rating = Column(Float, default=5.0)


class Fare(Base):
    __tablename__ = "fares"
    id = Column(Integer, primary_key=True)
    category = Column(String(50), unique=True, nullable=False)
    base_fare = Column(Float, nullable=False)
    per_km = Column(Float, nullable=False)
    included_km = Column(Float, nullable=False, default=0, server_default="0")
    pricing_version = Column(String(36), nullable=False, default="legacy", server_default="legacy")
    active = Column(Boolean, default=True)


class DriverDecline(Base):
    __tablename__ = "driver_declines"
    driver_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    booking_id = Column(Integer, ForeignKey("bookings.id"), primary_key=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class CommissionPolicy(Base):
    __tablename__ = "commission_policy"
    id = Column(Integer, primary_key=True)
    basic_bps = Column(Integer, nullable=False)
    __table_args__ = (CheckConstraint("basic_bps BETWEEN 0 AND 10000", name="ck_basic_commission_range"),)


class PaymentOrder(Base):
    __tablename__ = "payment_orders"
    id = Column(String(32), primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    booking_reference = Column(String(20), ForeignKey("bookings.reference"), unique=True)
    category = Column(String(50))
    pending_scope = Column(String(100), unique=True)
    provider_order_id = Column(String(80), unique=True)
    provider_payment_id = Column(String(80), unique=True)
    amount_paise = Column(BigInteger, nullable=False)
    mode = Column(String(8), nullable=False)
    status = Column(String(20), nullable=False, default="pending")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    paid_at = Column(DateTime)
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="ck_order_positive_amount"),
        CheckConstraint("(booking_reference IS NULL) <> (category IS NULL)", name="ck_order_subject"),
        CheckConstraint("mode IN ('test', 'live')", name="ck_order_mode"),
    )


class DriverSubscription(Base):
    __tablename__ = "driver_subscriptions"
    id = Column(Integer, primary_key=True)
    driver_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    category = Column(String(50), nullable=False)
    payment_order_id = Column(String(32), ForeignKey("payment_orders.id"), unique=True, nullable=False)
    starts_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime)
    __table_args__ = (CheckConstraint("expires_at > starts_at", name="ck_subscription_term"),)


class Refund(Base):
    __tablename__ = "refunds"
    id = Column(String(32), primary_key=True)
    order_id = Column(String(32), ForeignKey("payment_orders.id"), unique=True, nullable=False)
    provider_refund_id = Column(String(80), unique=True)
    status = Column(String(20), nullable=False, default="requested")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class PaymentEvent(Base):
    __tablename__ = "payment_events"
    id = Column(String(120), primary_key=True)
    event = Column(String(40), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class Payment(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True)
    booking_reference = Column(String(20), ForeignKey("bookings.reference"), unique=True, index=True)
    amount = Column(Float, nullable=False)
    method = Column(String(20), nullable=False)
    status = Column(String(20), nullable=False, default="simulated")
    created_at = Column(DateTime, default=datetime.utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, ForeignKey("users.id"))
    action = Column(String(100), nullable=False)
    details = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)


class PrivateFile(Base):
    __tablename__ = "private_files"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    booking_reference = Column(String(20), ForeignKey("bookings.reference"))
    kind = Column(String(40), nullable=False)
    media_type = Column(String(40), nullable=False)
    content = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint("owner_id", "kind"),)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id = Column(String(48), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    revoked_at = Column(DateTime)


class SupportTicket(Base):
    __tablename__ = "support_tickets"
    priority = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    subject = Column(String(120), nullable=False)
    message = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="open")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
