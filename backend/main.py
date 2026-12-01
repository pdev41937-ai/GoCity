import os
import secrets
from asyncio import wait_for
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from functools import lru_cache
from threading import Lock
from time import monotonic, sleep
from urllib.parse import urlparse
from anyio import from_thread
import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from backend.dispatch import ASSIGNED, DELIVERY_LIMITS, RIDE_CATEGORIES, SEARCHING, eligible, location_fresh, pickup_distance, search_age, search_duration, utc_now
from backend.storage import DRIVER_FILES, cipher, save_file
from backend.pricing import fare_breakdown, money
from backend.billing import (
    PRO_PRICES, active_subscription, basic_rate, commission_snapshot, gateway_config, open_order,
    order_data, payment_mode, plan_category, process_webhook, queue_refund, refund_data, submit_refund, subscription_data,
)
from backend.models import CommissionPolicy, DriverSubscription, PaymentOrder, Refund
from backend import email_otp
from backend.otp import check_challenge, limit, provider as otp_provider, twilio, validate_phone
from backend.google_maps import coordinate_pair, google_route, maps_key
from backend.schemas import (
    EmailEnrollmentProof, EmailEnrollmentRequest, EmailOTPProof, EmailOTPRequest,
    EmailPasswordResetRequest, EmailRegisterRequest, SubscriptionRevokeRequest,
)

try:
    from .database import Base, engine, get_db, SessionLocal
    from .models import AuditLog, AuthSession, Booking, DriverDecline, DriverProfile, Fare, OTPChallenge, PrivateFile, SupportTicket, User
    from .schemas import (
        BookingRequest, DriverRequest, FareQuoteRequest, FareRequest, LoginRequest, OTPRequest, OTPVerify,
        RegisterRequest, PasswordResetRequest, PasswordChangeRequest, ProfileUpdateRequest,
        DriverOnboardingRequest, DriverLocationRequest, RatingRequest, BookingCode, FileUpload, SupportRequest,
    )
    from .security import ALGORITHM, SECRET_KEY, create_token, hash_otp, hash_password, verify_password
except ImportError:
    from database import Base, engine, get_db, SessionLocal
    from models import AuditLog, AuthSession, Booking, DriverDecline, DriverProfile, Fare, OTPChallenge, PrivateFile, SupportTicket, User
    from schemas import (
        BookingRequest, DriverRequest, FareQuoteRequest, FareRequest, LoginRequest, OTPRequest, OTPVerify,
        RegisterRequest, PasswordResetRequest, PasswordChangeRequest, ProfileUpdateRequest,
        DriverOnboardingRequest, DriverLocationRequest, RatingRequest, BookingCode, FileUpload, SupportRequest,
    )
    from security import ALGORITHM, SECRET_KEY, create_token, hash_otp, hash_password, verify_password

if os.getenv("APP_ENV") != "production":
    Base.metadata.create_all(bind=engine)
app = FastAPI(title="GoCity API", version="1.0")
origins = [origin.strip().rstrip("/") for origin in os.getenv(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173" if os.getenv("APP_ENV") != "production" else ""
).split(",") if origin.strip()]
if os.getenv("APP_ENV") == "production":
    for origin in origins:
        parsed = urlparse(origin)
        if parsed.scheme != "https" or not parsed.hostname or any(
            (parsed.path, parsed.query, parsed.fragment, parsed.username, "*" in origin)
        ):
            raise RuntimeError("Production CORS_ORIGINS must contain exact HTTPS origins")
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
bearer = HTTPBearer()
geocode_lock = Lock()
last_public_geocode = 0.0


@lru_cache(maxsize=256)
def public_geocode(geocoder, address, user_agent):
    global last_public_geocode
    with geocode_lock:
        sleep(max(0, 1.05 - (monotonic() - last_public_geocode)))
        last_public_geocode = monotonic()
        return query_geocoder(geocoder, address, user_agent)


def query_geocoder(geocoder, address, user_agent):
    result = httpx.get(geocoder, params={"q": address, "format": "json", "limit": 1},
        headers={"User-Agent": user_agent}, timeout=10)
    result.raise_for_status()
    rows = result.json()
    if not rows:
        raise HTTPException(status_code=422, detail="Address could not be found. Try a landmark or pick a point on the map.")
    return float(rows[0]["lon"]), float(rows[0]["lat"])


def session_claims(token, db):
    payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    user_id = int(payload["sub"])
    session_id = payload.get("sid")
    if session_id:
        session = db.get(AuthSession, session_id)
        if not session or session.user_id != user_id or session.revoked_at or session.expires_at <= utc_now():
            raise ValueError
    elif os.getenv("APP_ENV") == "production":
        raise ValueError
    return payload


def issue_session(user, db):
    session_id = secrets.token_hex(24)
    db.add(AuthSession(id=session_id, user_id=user.id, expires_at=utc_now() + timedelta(hours=24)))
    db.commit()
    return create_token(user.id, session_id)


def revoke_sessions(db, user_id):
    db.query(AuthSession).filter_by(user_id=user_id, revoked_at=None).update({"revoked_at": utc_now()})


def current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)):
    try:
        payload = session_claims(credentials.credentials, db)
        user_id = int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(select(1)).scalar_one()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return {"status": "ok", "database": "connected"}


@app.get("/api/auth/options")
def auth_options():
    try:
        otp_provider("login")
        sms_available = True
    except HTTPException:
        sms_available = False
    return {"email_otp": email_otp.brevo_config() is not None, "sms_otp": sms_available,
            "email_registration_required": email_otp.email_registration_required()}


def find_email_user(db, email):
    return db.scalar(select(User).where(User.email == email.lower()))


@app.post("/api/auth/email/request")
def request_email_otp(payload: EmailOTPRequest, request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    account = find_email_user(db, payload.email)
    if payload.purpose == "register":
        return email_otp.request_code(db, request, tasks, payload.email.lower(), "register", send=account is None)
    return email_otp.request_code(db, request, tasks, payload.email.lower(), payload.purpose,
                                  account.id if account else None, send=account is not None)


@app.post("/api/auth/email/login")
def email_login(payload: EmailOTPProof, db: Session = Depends(get_db)):
    user = find_email_user(db, payload.email)
    email_otp.verify_code(db, payload, "login", user.id if user else None)
    return {"access_token": issue_session(user, db)}


@app.post("/api/auth/email/reset")
def email_reset_password(payload: EmailPasswordResetRequest, db: Session = Depends(get_db)):
    user = find_email_user(db, payload.email)
    email_otp.verify_code(db, payload, "reset", user.id if user else None)
    return save_new_password(db, user, payload.new_password)


def require_email_enrollment(db, user, password):
    if user.email:
        raise HTTPException(status_code=409, detail="This account already has a verified email address")
    limit(db, f"email-enrollment:{user.id}", 600, 10)
    if not user.password_hash or not verify_password(password, user.password_hash):
        db.commit()
        raise HTTPException(status_code=401, detail="Current password is incorrect")


@app.post("/api/auth/email/enroll/request")
def request_email_enrollment(payload: EmailEnrollmentRequest, request: Request, tasks: BackgroundTasks,
                             db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_email_enrollment(db, user, payload.current_password)
    available = find_email_user(db, payload.email) is None
    return email_otp.request_code(db, request, tasks, payload.email.lower(), "enroll", user.id, send=available)


@app.post("/api/auth/email/enroll/verify")
def verify_email_enrollment(payload: EmailEnrollmentProof, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_email_enrollment(db, user, payload.current_password)
    email_otp.verify_code(db, payload, "enroll", user.id)
    try:
        # The conditional write prevents two pending enrollments from replacing each other.
        changed = db.execute(update(User).where(User.id == user.id, User.email.is_(None))
            .values(email=payload.email.lower()).returning(User.id)).scalar_one_or_none()
        if changed is None:
            raise HTTPException(status_code=409, detail="This account already has a verified email address")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This email address is already in use") from None
    return {"email": payload.email.lower()}


@app.post("/api/auth/otp/request")
def request_otp(payload: OTPRequest, request: Request, db: Session = Depends(get_db)):
    if payload.purpose not in {"login", "reset"}:
        raise HTTPException(status_code=400, detail="Invalid OTP purpose")
    return create_challenge(payload.phone, payload.purpose, db, request)


def create_challenge(phone, purpose, db, request):
    validate_phone(phone)
    config = otp_provider(purpose)
    ip = request.client.host if request.client else "unknown"
    limit(db, "ip:" + ip, 600, 15)
    limit(db, "phone:" + phone, 60, 1)
    limit(db, "phone:" + phone, 3600, 5)
    response = {"detail": "OTP created"}
    if config:
        try:
            result = twilio(config, "Verifications", {"To": "+91" + phone, "Channel": "sms"})
            sid = result.get("sid", "")
            if not sid.startswith("VE") or result.get("status") != "pending" or result.get("to") != "+91" + phone:
                raise HTTPException(status_code=502, detail="SMS could not be sent")
        except HTTPException:
            db.commit()
            raise
        marker = "twilio:" + sid
    else:
        otp = "".join(secrets.choice("0123456789") for _ in range(6))
        marker = hash_otp(otp)
        response["simulated_otp"] = otp
    db.query(OTPChallenge).filter_by(phone=phone, purpose=purpose, used=False).update({"used": True})
    db.add(OTPChallenge(phone=phone, purpose=purpose, otp_hash=marker, expires_at=utc_now() + timedelta(minutes=5)))
    db.commit()
    return response


@app.post("/api/auth/phone/request")
def request_phone_change(payload: OTPRequest, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    validate_phone(payload.phone)
    if db.query(User.id).filter_by(phone=payload.phone).first():
        raise HTTPException(status_code=409, detail="This mobile number is already in use")
    return create_challenge(payload.phone, f"phone:{user.id}", db, request)


@app.post("/api/auth/phone/verify")
def change_phone(payload: OTPVerify, user: User = Depends(current_user), db: Session = Depends(get_db)):
    check_challenge(db, payload.phone, f"phone:{user.id}", payload.otp)
    user.phone = payload.phone
    user.is_verified = True
    revoke_sessions(db, user.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This mobile number is already in use") from None
    return {"detail": "Mobile number updated"}


@app.post("/api/auth/otp/verify")
def verify(payload: OTPVerify, db: Session = Depends(get_db)):
    if payload.purpose != "login":
        raise HTTPException(status_code=400, detail="This login verification is unavailable")
    check_challenge(db, payload.phone, payload.purpose, payload.otp)
    user = db.query(User).filter_by(phone=payload.phone).first()
    if not user or (user.email and not user.is_verified):
        db.commit()
        return {"detail": "Phone verified", "verified": True}
    user.is_verified = True
    return {"detail": "Phone verified", "verified": True, "access_token": issue_session(user, db)}


@app.post("/api/auth/register")
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    if email_otp.email_registration_required():
        raise HTTPException(status_code=400, detail="Registration requires email verification")
    return create_account(db, payload)


@app.post("/api/auth/email/register")
def email_register(payload: EmailRegisterRequest, db: Session = Depends(get_db)):
    validate_phone(payload.phone)
    email_otp.verify_code(db, payload, "register")
    return create_account(db, payload, email=payload.email.lower())


def create_account(db, payload, email=None):
    if payload.role not in {"user", "driver"}:
        raise HTTPException(status_code=400, detail="Invalid account role")
    if db.query(User).filter(User.phone == payload.phone).first():
        raise HTTPException(status_code=409, detail="A user with this phone already exists")
    user = User(name=payload.name, phone=payload.phone, email=email, password_hash=hash_password(payload.password), role=payload.role)
    db.add(user)
    try:
        db.flush()
        token = issue_session(user, db)
    except IntegrityError:
        db.rollback()
        detail = "This mobile number or email address is already in use" if email else "A user with this phone already exists"
        raise HTTPException(status_code=409, detail=detail) from None
    return {"access_token": token, "user": {"id": user.id, "name": user.name, "role": user.role}}


@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.phone == payload.phone).first()
    if not user or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid phone or password")
    return {"access_token": issue_session(user, db), "user": {"id": user.id, "name": user.name, "role": user.role}}


@app.get("/api/auth/sessions")
def list_sessions(credentials: HTTPAuthorizationCredentials = Depends(bearer), user: User = Depends(current_user), db: Session = Depends(get_db)):
    current = session_claims(credentials.credentials, db).get("sid")
    rows = db.query(AuthSession).filter(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None),
        AuthSession.expires_at > utc_now()).order_by(AuthSession.created_at.desc()).all()
    return [{"current": row.id == current, "created_at": row.created_at.replace(tzinfo=timezone.utc).isoformat()} for row in rows]


@app.post("/api/auth/logout")
def logout(credentials: HTTPAuthorizationCredentials = Depends(bearer), user: User = Depends(current_user), db: Session = Depends(get_db)):
    session_id = session_claims(credentials.credentials, db).get("sid")
    if session_id:
        db.query(AuthSession).filter_by(id=session_id, user_id=user.id).update({"revoked_at": utc_now()})
        db.commit()
    return {"detail": "Signed out"}


@app.post("/api/auth/logout-all")
def logout_all(user: User = Depends(current_user), db: Session = Depends(get_db)):
    revoke_sessions(db, user.id)
    db.commit()
    return {"detail": "All sessions signed out"}


@app.get("/api/auth/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "name": user.name, "phone": user.phone, "email": user.email,
            "role": user.role, "language": user.language, "photo_url": user.photo_url}


@app.patch("/api/auth/me")
def update_profile(payload: ProfileUpdateRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if payload.phone and payload.phone != user.phone:
        raise HTTPException(status_code=400, detail="Changing a mobile number requires verification")
    if payload.name is not None:
        user.name = payload.name
    if payload.language in {"en", "hi", "gu"}:
        user.language = payload.language
    if payload.photo_url is not None:
        user.photo_url = payload.photo_url
    db.commit()
    return me(user)


@app.post("/api/auth/password/change")
def change_password(payload: PasswordChangeRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if not user.password_hash or not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    revoke_sessions(db, user.id)
    db.commit()
    return {"detail": "Password changed successfully"}


@app.post("/api/auth/password/reset")
def reset_password(payload: PasswordResetRequest, db: Session = Depends(get_db)):
    check_challenge(db, payload.phone, "reset", payload.otp)
    user = db.query(User).filter_by(phone=payload.phone).first()
    if not user or (user.email and not user.is_verified):
        db.commit()
        raise HTTPException(status_code=404, detail="User not found")
    return save_new_password(db, user, payload.new_password)


def save_new_password(db, user, password):
    user.password_hash = hash_password(password)
    revoke_sessions(db, user.id)
    db.commit()
    return {"detail": "Password reset successfully"}


def read_route_quote(token):
    try:
        quote = jwt.decode(token or "", SECRET_KEY, algorithms=[ALGORITHM], options={"require_exp": True})
        if quote["kind"] != "route":
            raise ValueError
        return quote["route"]
    except (JWTError, KeyError, ValueError, TypeError):
        raise HTTPException(status_code=422, detail="The route quote is invalid or expired. Calculate the route again.") from None


def price_route(rule, route):
    try:
        return fare_breakdown(rule, route["distance_km"])
    except (KeyError, ValueError, TypeError):
        raise HTTPException(status_code=422, detail="Invalid route distance") from None


@app.post("/api/fares/quote")
def quote_fares(payload: FareQuoteRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    valid = {"ride": RIDE_CATEGORIES, "delivery": DELIVERY_LIMITS}.get(payload.service)
    if valid is None:
        raise HTTPException(status_code=422, detail="Invalid service")
    route = read_route_quote(payload.route_token)
    rules = db.query(Fare).filter(Fare.active.is_(True), Fare.category.in_(list(valid))).all()
    return [{"category": rule.category, **price_route(rule, route)} for rule in rules]


@app.post("/api/bookings")
def create_booking(payload: BookingRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "user":
        raise HTTPException(status_code=403, detail="A user account is required")
    if payload.service not in {"ride", "delivery"} or payload.payment_method not in {"cash", "upi", "online"}:
        raise HTTPException(status_code=400, detail="Invalid service or payment method")
    if payload.payment_method == "online":
        gateway_config()
    if payload.pickup.strip().lower() == payload.dropoff.strip().lower():
        raise HTTPException(status_code=400, detail="Pickup and drop-off must differ")
    route = read_route_quote(payload.route_token)
    if not isinstance(route, dict) or (route.get("pickup"), route.get("dropoff")) != (payload.pickup, payload.dropoff):
        raise HTTPException(status_code=422, detail="The route quote does not match the booking")
    category = payload.option_name
    valid = RIDE_CATEGORIES if payload.service == "ride" else DELIVERY_LIMITS
    rule = db.query(Fare).filter_by(active=True, category=category).first()
    if category not in valid or not rule:
        raise HTTPException(status_code=422, detail="The selected vehicle is unavailable")
    breakdown = price_route(rule, route)
    price = breakdown["total"]
    if ((payload.pricing_version is not None and payload.pricing_version != rule.pricing_version)
        or (payload.price is not None and money(price) != money(payload.price))):
        raise HTTPException(status_code=409, detail="The fare changed. Reload the fare and try again.")
    package = None
    if payload.service == "delivery":
        keys = ("sender_name", "sender_phone", "package_type", "weight_kg", "length_cm", "width_cm", "height_cm")
        package = {key: getattr(payload, key) for key in keys}
        if not all(package.values()) or not payload.recipient_name or not payload.recipient_phone:
            raise HTTPException(status_code=422, detail="Complete sender, receiver and package details")
        weight, dimension = DELIVERY_LIMITS[category]
        if package["weight_kg"] > weight or max(package[key] for key in ("length_cm", "width_cm", "height_cm")) > dimension:
            raise HTTPException(status_code=422, detail="The package exceeds the selected vehicle’s limits")
    schedule = payload.scheduled_at
    if schedule is not None:
        if schedule.tzinfo is None:
            raise HTTPException(status_code=422, detail="Schedule must include a timezone")
        schedule = schedule.astimezone(timezone.utc).replace(tzinfo=None)
        if schedule <= utc_now():
            raise HTTPException(status_code=422, detail="Schedule must be in the future")
    booking = Booking(reference="GC" + secrets.token_hex(4).upper(), user_id=user.id, service=payload.service,
        option_name=payload.option_name, pickup=payload.pickup, dropoff=payload.dropoff, payment_method=payload.payment_method,
        price=price, fare_breakdown=breakdown, notes=payload.notes, scheduled_at=schedule, recipient_name=payload.recipient_name,
        recipient_phone=payload.recipient_phone, package=package, route=route)
    db.add(booking)
    if payload.service == "delivery" and payload.package_photo:
        db.flush()
        save_file(db, user.id, f"parcel-{booking.reference}", payload.package_photo, booking.reference, photo=True)
    db.commit()
    db.refresh(booking)
    if route and not schedule:
        drivers = db.query(DriverProfile).filter_by(vehicle_category=booking.option_name, is_online=True).all()
        publish_booking(booking, [driver.user_id for driver in drivers if eligible(booking, driver)])
    return serialize_booking(booking)


def serialize_booking(booking: Booking):
    status = booking.status
    if status in SEARCHING and booking.route is not None:
        if search_age(booking) >= search_duration():
            status = "no_driver_available"
        elif search_age(booking) < 0:
            status = "scheduled"
    return {
        "id": booking.reference,
        "service": booking.service,
        "option": booking.option_name,
        "pickup": booking.pickup,
        "dropoff": booking.dropoff,
        "status": status,
        "price": booking.price,
        "fare_breakdown": booking.fare_breakdown,
        "completed_at": booking.completed_at.replace(tzinfo=timezone.utc).isoformat() if booking.completed_at else None,
        "payment": booking.payment_method,
        "created": booking.created_at.replace(tzinfo=timezone.utc).isoformat(),
        "scheduled_at": booking.scheduled_at.replace(tzinfo=timezone.utc).isoformat() if booking.scheduled_at else None,
        "route": booking.route, "rating": booking.rating,
    }


def customer_booking(booking, db):
    result = serialize_booking(booking)
    if booking.driver_id and booking.status in ASSIGNED:
        driver = db.get(User, booking.driver_id)
        profile = db.query(DriverProfile).filter_by(user_id=booking.driver_id).first()
        if driver and profile:
            fresh = location_fresh(profile)
            result["driver"] = {"name": driver.name, "phone": driver.phone, "rating": profile.rating,
                "photo_url": driver.photo_url, "vehicle_number": profile.vehicle_number,
                "latitude": profile.latitude if fresh else None, "longitude": profile.longitude if fresh else None}
        if booking.status in {"accepted", "arriving", "arrived"}:
            result["ride_start_otp"] = booking.ride_start_otp
        if booking.status in {"package_picked_up", "out_for_delivery"}:
            result["delivery_otp"] = booking.delivery_otp
    return result


@app.get("/api/bookings")
def list_bookings(db: Session = Depends(get_db), user: User = Depends(current_user)):
    bookings = db.query(Booking).filter(Booking.user_id == user.id).order_by(Booking.id.desc()).all()
    return [customer_booking(booking, db) for booking in bookings]


@app.patch("/api/bookings/{reference}/cancel")
def cancel_booking(reference: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    query = db.query(Booking).filter(Booking.reference == reference)
    if user.role != "admin":
        query = query.filter(Booking.user_id == user.id)
    booking = query.with_for_update().first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    allowed = (*SEARCHING, "accepted", "arriving", "arrived")
    if booking.status not in allowed:
        raise HTTPException(status_code=409, detail="Booking cannot be cancelled")
    changed = db.execute(update(Booking).where(Booking.id == booking.id, Booking.status.in_(allowed)).values(status="cancelled"))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Booking status has changed")
    order = db.query(PaymentOrder).filter_by(booking_reference=reference, status="paid").with_for_update().first()
    if order:
        queue_refund(db, order)
    db.add(AuditLog(actor_id=user.id, action="booking.cancelled", details=reference))
    db.commit()
    publish_booking(booking)
    return serialize_booking(booking)


@app.post("/api/drivers/register")
def register_driver(payload: DriverRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "driver":
        raise HTTPException(status_code=403, detail="This account is not a driver account")
    profile = db.query(DriverProfile).filter(DriverProfile.user_id == user.id).first()
    if profile:
        profile.city, profile.role, profile.licence_number = payload.city, payload.role, payload.licence_number
        profile.document_status = "pending"
        profile.is_online = False
    else:
        profile = DriverProfile(user_id=user.id, city=payload.city, role=payload.role, licence_number=payload.licence_number)
        db.add(profile)
    db.commit()
    return {"detail": "Driver interest saved", "document_status": "pending"}


@app.post("/api/drivers/onboarding")
def onboard_driver(payload: DriverOnboardingRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "driver":
        raise HTTPException(status_code=403, detail="This account is not a driver account")
    categories = RIDE_CATEGORIES if payload.role == "ride" else DELIVERY_LIMITS if payload.role == "delivery" else ()
    if payload.vehicle_category not in categories:
        raise HTTPException(status_code=422, detail="Choose a vehicle that supports your selected service")
    profile = db.query(DriverProfile).filter(DriverProfile.user_id == user.id).with_for_update().first()
    if not profile:
        profile = DriverProfile(user_id=user.id)
        db.add(profile)
    profile.city = payload.city
    profile.role = payload.role
    profile.licence_number = payload.licence_number
    profile.vehicle_category = payload.vehicle_category
    profile.vehicle_number = payload.vehicle_number
    profile.rc_number = payload.rc_number
    profile.insurance_number = payload.insurance_number
    profile.pan_number = None
    profile.aadhaar_last4 = payload.aadhaar_last4
    profile.document_status = "pending"
    profile.is_online = False
    db.add(AuditLog(actor_id=user.id, action="driver.submitted", details=str(user.id)))
    db.commit()
    return {"detail": "Driver documents submitted for manual verification", "document_status": "pending"}


def file_summary(row):
    return {"id": row.id, "kind": row.kind, "media_type": row.media_type}


@app.put("/api/drivers/documents/{kind}")
def upload_driver_document(kind: str, payload: FileUpload, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "driver" or kind not in DRIVER_FILES:
        raise HTTPException(status_code=403, detail="Document upload is unavailable")
    profile = db.query(DriverProfile).filter_by(user_id=user.id).with_for_update().first()
    row = save_file(db, user.id, kind, payload, photo=kind.startswith("vehicle-"))
    if profile:
        profile.document_status = "pending"
        profile.is_online = False
    db.add(AuditLog(actor_id=user.id, action="driver.document_uploaded", details=kind))
    db.commit()
    return file_summary(row)


@app.get("/api/private-files/{file_id}")
def private_file(file_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    row = db.get(PrivateFile, file_id)
    if not row:
        raise HTTPException(status_code=404, detail="File not found")
    allowed = row.owner_id == user.id or user.role == "admin"
    if not allowed and row.booking_reference:
        booking = db.query(Booking).filter_by(reference=row.booking_reference).first()
        allowed = booking and user.id in {booking.driver_id, booking.user_id}
    if not allowed:
        raise HTTPException(status_code=404, detail="File not found")
    return Response(cipher().decrypt(row.content), media_type=row.media_type, headers={
        "Cache-Control": "private, no-store", "Content-Disposition": "attachment", "X-Content-Type-Options": "nosniff",
    })


@app.patch("/api/drivers/location")
def update_driver_location(payload: DriverLocationRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "driver":
        raise HTTPException(status_code=403, detail="This account is not a driver account")
    profile = db.query(DriverProfile).filter(DriverProfile.user_id == user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Driver profile not found")
    if payload.is_online and profile.document_status != "approved":
        raise HTTPException(status_code=403, detail="Driver verification is required to go online")
    profile.location_updated_at = utc_now()
    profile.latitude = payload.latitude
    profile.longitude = payload.longitude
    if payload.is_online is not None:
        profile.is_online = payload.is_online
    db.commit()
    return {"latitude": profile.latitude, "longitude": profile.longitude, "is_online": profile.is_online}


@app.get("/api/drivers/available")
def available_drivers(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Insufficient permission")
    rows = db.query(DriverProfile).filter(
        DriverProfile.document_status == "approved",
        DriverProfile.is_online.is_(True),
        DriverProfile.location_updated_at > utc_now() - timedelta(seconds=120),
        DriverProfile.latitude.is_not(None),
        DriverProfile.longitude.is_not(None),
    ).all()
    return [{"id": row.user_id, "category": row.vehicle_category, "latitude": row.latitude, "longitude": row.longitude, "rating": row.rating} for row in rows]


@app.get("/api/drivers/availability")
def category_availability(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "user":
        raise HTTPException(status_code=403, detail="User account required")
    rows = db.query(DriverProfile.vehicle_category).filter(
        DriverProfile.document_status == "approved", DriverProfile.is_online.is_(True),
        DriverProfile.location_updated_at > utc_now() - timedelta(seconds=120), DriverProfile.vehicle_category.is_not(None)
    ).distinct().all()
    return sorted(row[0] for row in rows)


@app.get("/api/fares")
def fares(db: Session = Depends(get_db)):
    rows = db.query(Fare).filter(Fare.active.is_(True)).all()
    return [fare_rule(row) for row in rows]


def fare_rule(row):
    return {key: getattr(row, key) for key in ("category", "base_fare", "per_km", "included_km", "pricing_version")}


@app.put("/api/admin/fares")
def update_fares(payload: FareRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator permission required")
    if payload.category not in RIDE_CATEGORIES and payload.category not in DELIVERY_LIMITS:
        raise HTTPException(status_code=422, detail="Invalid fare category")
    fare = db.query(Fare).filter(Fare.category == payload.category).with_for_update().first()
    if not fare:
        fare = Fare(category=payload.category, included_km=0)
        db.add(fare)
    fare.base_fare, fare.per_km = float(money(payload.base_fare)), float(money(payload.per_km))
    if payload.included_km is not None:
        fare.included_km = payload.included_km
    fare.pricing_version = str(uuid4())
    db.add(AuditLog(actor_id=user.id, action="fare.updated", details=f"{fare.category} {fare.pricing_version}"))
    db.commit()
    return fare_rule(fare)


@app.post("/api/admin/drivers/{user_id}/verification")
def verify_driver(user_id: int, status: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator permission required")
    if status not in {"pending", "approved", "rejected"}:
        raise HTTPException(status_code=400, detail="Invalid verification status")
    profile = db.query(DriverProfile).filter(DriverProfile.user_id == user_id).with_for_update().first()
    if not profile:
        raise HTTPException(status_code=404, detail="Driver profile not found")
    if status == "approved" and os.getenv("APP_ENV") == "production":
        required = {"pan", "identity", "licence", "registration", "insurance", "puc", "vehicle-front", "vehicle-rear"}
        uploaded = {row.kind for row in db.query(PrivateFile.kind).filter_by(owner_id=user_id)}
        if not required.issubset(uploaded):
            raise HTTPException(status_code=422, detail="Required documents are missing")
    profile.document_status = status
    if status != "approved":
        profile.is_online = False
    db.add(AuditLog(actor_id=user.id, action=f"driver.{status}", details=str(user_id)))
    db.commit()
    return {"user_id": user_id, "document_status": status}


@app.get("/api/maps/estimate")
def map_estimate(pickup: str, dropoff: str, request: Request, db: Session = Depends(get_db)):
    provider = os.getenv("ROUTE_PROVIDER", "osrm")
    osrm_base = os.getenv("OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/")
    geocoder = os.getenv("GEOCODING_API_URL", "")
    if provider not in {"osrm", "google"}:
        raise HTTPException(status_code=503, detail="Route provider is unavailable")
    pickup, dropoff = pickup.strip(), dropoff.strip()
    if not (3 <= len(pickup) <= 255 and 3 <= len(dropoff) <= 255) or pickup.casefold() == dropoff.casefold():
        raise HTTPException(status_code=422, detail="Enter two different addresses")
    try:
        with httpx.Client(timeout=10) as client:
            if provider == "google":
                key = maps_key()
                ip = request.client.host if request.client else "unknown"
                limit(db, "maps:" + ip, 60, 12, "Route request limit exceeded. Try again in a minute.")
                db.commit()
                return sign_route(google_route(client, key, pickup, dropoff))

            def geocode(address):
                coordinates = coordinate_pair(address)
                if coordinates is not None:
                    return coordinates
                if not geocoder:
                    raise HTTPException(status_code=503, detail="Address search needs a configured provider. Pick the pickup and destination on the map or enter coordinates.")
                user_agent = os.getenv("GEOCODING_USER_AGENT", "GoCity-Cruiser-Development/1.0")
                if urlparse(geocoder).hostname == "nominatim.openstreetmap.org":
                    return public_geocode(geocoder, address, user_agent)
                return query_geocoder(geocoder, address, user_agent)

            origin, destination = geocode(pickup), geocode(dropoff)
            coordinates = f"{origin[0]},{origin[1]};{destination[0]},{destination[1]}"
            response = client.get(f"{osrm_base}/route/v1/driving/{coordinates}", params={"overview": "simplified", "geometries": "geojson"})
            response.raise_for_status()
            routes = response.json()
            if routes.get("code") != "Ok" or not routes.get("routes"):
                raise HTTPException(status_code=502, detail="The routing provider could not calculate a route")
            selected = routes["routes"][0]
            result = {"provider": "OSRM", "pickup": pickup, "dropoff": dropoff,
                "distance_km": selected["distance"] / 1000, "duration_minutes": max(1, round(selected["duration"] / 60)),
                "pickup_coordinates": origin, "dropoff_coordinates": destination, "geometry": selected["geometry"]}
            return sign_route(result)
    except HTTPException:
        raise
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=502, detail="Map or routing provider is unavailable. Try again.")


def sign_route(result):
    if not 0 <= result["distance_km"] <= 100000:
        raise ValueError("Invalid route distance")
    token = jwt.encode({"kind": "route", "route": result, "exp": datetime.now(timezone.utc) + timedelta(minutes=20)}, SECRET_KEY, algorithm=ALGORITHM)
    return result | {"route_token": token}


@app.get("/api/notifications")
def notifications(db: Session = Depends(get_db), user: User = Depends(current_user)):
    bookings = db.query(Booking).filter((Booking.user_id == user.id) | (Booking.driver_id == user.id)).order_by(Booking.id.desc()).limit(20).all()
    return [{"id": row.reference, "title": f"{row.service.title()} {row.reference}", "message": serialize_booking(row)["status"].replace("_", " ").capitalize()} for row in bookings]


@app.get("/api/drivers/me")
def driver_home(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "driver":
        raise HTTPException(status_code=403, detail="Driver account required")
    profile = db.query(DriverProfile).filter_by(user_id=user.id).first()
    documents = [file_summary(row) for row in db.query(PrivateFile).filter_by(owner_id=user.id, booking_reference=None)]
    if not profile:
        return {"document_status": "not_uploaded", "is_online": False, "offers": [], "history": [], "documents": documents}
    assigned = db.query(Booking).filter_by(driver_id=user.id).order_by(Booking.id.desc()).all()
    active = next((booking for booking in assigned if booking.status in ASSIGNED), None)
    booking = serialize_booking(active) if active else None
    if active:
        booking["customer"] = {"name": active.user.name, "phone": active.user.phone}
        booking["package"] = active.package
        booking["recipient_name"] = active.recipient_name
        booking["recipient_phone"] = active.recipient_phone
        booking["notes"] = active.notes
        booking["package_photo"] = db.query(PrivateFile.id).filter_by(booking_reference=active.reference, kind=f"parcel-{active.reference}").scalar()
    offers = []
    if not active and profile.is_online and profile.document_status == "approved":
        declined = select(DriverDecline.booking_id).where(DriverDecline.driver_id == user.id)
        rows = db.query(Booking).filter(Booking.status.in_(SEARCHING), Booking.option_name == profile.vehicle_category,
            Booking.id.not_in(declined)).order_by(Booking.id.desc()).all()
        offers = [serialize_booking(row) | {"pickup_km": round(pickup_distance(row, profile), 1),
            "expires_at": ((row.scheduled_at or row.created_at).replace(tzinfo=timezone.utc) + timedelta(seconds=search_duration())).isoformat()} for row in rows if eligible(row, profile)]
    pro = active_subscription(db, user.id, profile.vehicle_category, utc_now())
    return {"document_status": profile.document_status, "is_online": bool(profile.is_online), "city": profile.city, "role": profile.role,
        "vehicle_category": profile.vehicle_category, "rating": profile.rating, "latitude": profile.latitude, "longitude": profile.longitude,
        "plan": "pro" if pro else "basic", "active_booking": booking,
        "history": [serialize_booking(row) | {"commission": row.commission_snapshot} for row in assigned], "offers": offers, "documents": documents}


@app.post("/api/bookings/{reference}/decline")
def decline_booking(reference: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "driver":
        raise HTTPException(status_code=403, detail="Driver account required")
    profile = db.query(DriverProfile).filter_by(user_id=user.id).with_for_update().first()
    booking = db.query(Booking).filter_by(reference=reference).with_for_update().first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    key = (user.id, booking.id)
    if db.get(DriverDecline, key):
        return {"status": "declined"}
    if not profile or booking.status not in SEARCHING or not eligible(booking, profile):
        raise HTTPException(status_code=409, detail="This offer is no longer available")
    db.add(DriverDecline(driver_id=user.id, booking_id=booking.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if not db.get(DriverDecline, key):
            raise
    return {"status": "declined"}


@app.post("/api/bookings/{reference}/accept")
def accept_booking(reference: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "driver":
        raise HTTPException(status_code=403, detail="Only a verified driver can accept bookings")
    profile = db.query(DriverProfile).filter_by(user_id=user.id).with_for_update().first()
    if not profile or profile.document_status != "approved":
        raise HTTPException(status_code=403, detail="Driver document verification is required")
    booking = db.query(Booking).filter_by(reference=reference).with_for_update().first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.driver_id == user.id and booking.status in ASSIGNED:
        return serialize_booking(booking)
    if booking.status not in SEARCHING or booking.driver_id:
        raise HTTPException(status_code=409, detail="This booking has already been accepted or is no longer available")
    if db.get(DriverDecline, (user.id, booking.id)):
        raise HTTPException(status_code=409, detail="You declined this offer")
    if not eligible(booking, profile):
        raise HTTPException(status_code=403, detail="You are not eligible for this request")
    if db.query(Booking).filter(Booking.driver_id == user.id, Booking.status.in_(ASSIGNED)).first():
        raise HTTPException(status_code=409, detail="You already have an active booking")
    def new_code():
        return f"{secrets.randbelow(10000):04d}"
    try:
        result = db.execute(update(Booking).where(Booking.id == booking.id, Booking.status.in_(SEARCHING), Booking.driver_id.is_(None))
            .values(driver_id=user.id, status="accepted", commission_snapshot=commission_snapshot(db, booking, user.id),
                ride_start_otp=new_code(), delivery_otp=new_code() if booking.service == "delivery" else None))
        if result.rowcount != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="This booking has already been accepted")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This booking or driver is no longer available")
    interested = db.query(DriverProfile.user_id).filter_by(vehicle_category=booking.option_name, is_online=True).all()
    publish_booking(booking, [row[0] for row in interested])
    return serialize_booking(booking)


def driver_transition(reference, user, db, expected, target, code=None, code_column=None, proof=None):
    booking = db.query(Booking).filter_by(reference=reference, driver_id=user.id).with_for_update().populate_existing().first()
    if user.role != "driver" or not booking:
        raise HTTPException(status_code=404, detail="Assigned booking not found")
    if booking.status == target:
        return serialize_booking(booking)
    if booking.status != expected:
        raise HTTPException(status_code=409, detail="This action is unavailable at the current booking status")
    if code_column:
        if booking.code_attempts >= 5:
            raise HTTPException(status_code=429, detail="Maximum code attempts reached")
        if not secrets.compare_digest(code or "", getattr(booking, code_column) or "unissued"):
            db.execute(update(Booking).where(Booking.id == booking.id, Booking.status == expected).values(code_attempts=Booking.code_attempts + 1))
            db.commit()
            raise HTTPException(status_code=400, detail="Invalid confirmation code")
    values = {"status": target, "code_attempts": 0}
    if target in {"completed", "delivered"}:
        values["completed_at"] = utc_now()
    changed = db.execute(update(Booking).where(Booking.id == booking.id, Booking.status == expected).values(**values))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Booking status has changed")
    if proof is not None:
        save_file(db, user.id, f"proof-{booking.reference}", proof, booking.reference, photo=True)
    db.commit()
    publish_booking(booking)
    return serialize_booking(booking)


@app.post("/api/bookings/{reference}/arriving")
def arriving(reference: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return driver_transition(reference, user, db, "accepted", "arriving")


@app.post("/api/bookings/{reference}/arrived")
def arrived(reference: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return driver_transition(reference, user, db, "arriving", "arrived")


@app.post("/api/bookings/{reference}/verify-start")
def verify_start(reference: str, payload: BookingCode | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    booking = db.query(Booking).filter_by(reference=reference, driver_id=user.id).first()
    target = "package_picked_up" if booking and booking.service == "delivery" else "in_progress"
    return driver_transition(reference, user, db, "arrived", target, payload.otp if payload else None, "ride_start_otp")


@app.post("/api/bookings/{reference}/out-for-delivery")
def out_for_delivery(reference: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return driver_transition(reference, user, db, "package_picked_up", "out_for_delivery")


@app.post("/api/bookings/{reference}/complete")
def complete_booking(reference: str, payload: BookingCode | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    booking = db.query(Booking).filter_by(reference=reference, driver_id=user.id).first()
    if booking and booking.service == "delivery":
        if payload is None or payload.proof_photo is None:
            raise HTTPException(status_code=422, detail="A delivery confirmation code and photo are required")
        return driver_transition(reference, user, db, "out_for_delivery", "delivered", payload.otp,
            "delivery_otp", proof=payload.proof_photo)
    return driver_transition(reference, user, db, "in_progress", "completed")


@app.post("/api/bookings/{reference}/rate")
def rate_booking(reference: str, payload: RatingRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    booking = db.query(Booking).filter(Booking.reference == reference, Booking.user_id == user.id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.status not in {"completed", "delivered"}:
        raise HTTPException(status_code=409, detail="Only completed bookings can be rated")
    booking.rating = payload.rating
    booking.feedback = payload.feedback
    db.commit()
    return {"reference": reference, "rating": payload.rating, "feedback": payload.feedback}


@app.post("/api/bookings/{reference}/share")
def create_share(reference: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    booking = db.query(Booking).filter_by(reference=reference, user_id=user.id).first()
    if not booking or booking.status not in (*SEARCHING, *ASSIGNED):
        raise HTTPException(status_code=404, detail="An active booking is required")
    expires = datetime.now(timezone.utc) + timedelta(hours=4)
    return {"token": jwt.encode({"kind": "trip-share", "ref": reference, "exp": expires}, SECRET_KEY, algorithm=ALGORITHM),
        "expires_at": expires.isoformat()}


@app.get("/api/shared/{token}")
def shared_booking(token: str, db: Session = Depends(get_db)):
    try:
        claims = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        booking = db.query(Booking).filter_by(reference=claims["ref"]).first() if claims.get("kind") == "trip-share" else None
    except (JWTError, KeyError):
        booking = None
    if not booking:
        raise HTTPException(status_code=404, detail="This trip link is invalid or has expired")
    result = serialize_booking(booking)
    return {key: result[key] for key in ("service", "option", "status", "scheduled_at")}


def ticket_data(ticket):
    return {key: getattr(ticket, key) for key in ("id", "user_id", "subject", "message", "status", "priority")} | {
        "created": ticket.created_at.replace(tzinfo=timezone.utc).isoformat()
    }


@app.get("/api/support")
def my_tickets(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [ticket_data(ticket) for ticket in db.query(SupportTicket).filter_by(user_id=user.id).order_by(SupportTicket.id.desc()).all()]


@app.post("/api/support", status_code=201)
def submit_ticket(payload: SupportRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if len(payload.subject.strip()) < 3 or len(payload.message.strip()) < 5:
        raise HTTPException(status_code=422, detail="Enter a subject and message")
    profile = db.query(DriverProfile).filter_by(user_id=user.id).first() if user.role == "driver" else None
    priority = bool(profile and active_subscription(db, user.id, profile.vehicle_category, utc_now()))
    ticket = SupportTicket(user_id=user.id, subject=payload.subject.strip(), message=payload.message.strip(), priority=priority)
    db.add(ticket)
    db.commit()
    return ticket_data(ticket)


@app.get("/api/admin/support")
def admin_tickets(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator permission required")
    return [ticket_data(ticket) for ticket in db.query(SupportTicket).order_by(SupportTicket.priority.desc(), SupportTicket.id.desc()).all()]


@app.patch("/api/admin/support/{ticket_id}")
def resolve_ticket(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator permission required")
    ticket = db.get(SupportTicket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ticket.status = "resolved"
    db.commit()
    return ticket_data(ticket)


@app.get("/api/admin/audit")
def audit_logs(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator permission required")
    rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(250).all()
    return [{"id": entry.id, "actor_id": entry.actor_id, "action": entry.action, "details": entry.details,
        "created": entry.created_at.replace(tzinfo=timezone.utc).isoformat()} for entry in rows]


@app.get("/api/admin/users")
def admin_users(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator permission required")
    return [{"id": row.id, "name": row.name, "phone": row.phone, "role": row.role, "verified": row.is_verified} for row in db.query(User).order_by(User.id).all()]


@app.get("/api/admin/drivers")
def admin_drivers(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator permission required")
    rows = db.query(DriverProfile).order_by(DriverProfile.id).all()
    documents = {}
    for file in db.query(PrivateFile).filter_by(booking_reference=None):
        documents.setdefault(file.owner_id, []).append(file_summary(file))
    return [{"user_id": row.user_id, "city": row.city, "vehicle_category": row.vehicle_category,
        "document_status": row.document_status, "is_online": row.is_online, "documents": documents.get(row.user_id, [])} for row in rows]


@app.get("/api/admin/bookings")
def admin_bookings(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator permission required")
    return [serialize_booking(row) | {"commission": row.commission_snapshot} for row in db.query(Booking).order_by(Booking.id.desc()).all()]


@app.get("/api/payments/config")
def payment_availability():
    try:
        mode, _, _, _ = gateway_config()
    except HTTPException:
        return {"enabled": False}
    return {"enabled": True, "mode": mode}


@app.get("/api/payments")
def my_payments(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [order_data(row) for row in db.query(PaymentOrder).filter_by(owner_id=user.id).order_by(PaymentOrder.created_at.desc())]


@app.post("/api/bookings/{reference}/payment")
def booking_payment(reference: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    mode, _, _, _ = gateway_config()
    booking = db.query(Booking).filter_by(reference=reference, user_id=user.id).with_for_update().first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.payment_method != "online" or booking.status == "cancelled":
        raise HTTPException(status_code=409, detail="Online checkout is unavailable for this booking")
    order = db.query(PaymentOrder).filter_by(booking_reference=reference).first()
    if not order:
        order = PaymentOrder(id=uuid4().hex, owner_id=user.id, booking_reference=reference, mode=mode,
            amount_paise=int(money(booking.price) * 100))
        db.add(order)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        # Hold the booking lock again before contacting the gateway.
        booking = db.query(Booking).filter_by(reference=reference, user_id=user.id).with_for_update().populate_existing().one()
        if booking.status == "cancelled":
            raise HTTPException(status_code=409, detail="Online checkout is unavailable for this booking")
    order = db.query(PaymentOrder).filter_by(booking_reference=reference).with_for_update().populate_existing().one()
    return open_order(db, order)


@app.get("/api/drivers/subscriptions")
def driver_subscriptions(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "driver":
        raise HTTPException(status_code=403, detail="Driver account required")
    profile = db.query(DriverProfile).filter_by(user_id=user.id).first()
    category = plan_category(profile.vehicle_category) if profile else None
    now = utc_now()
    rows = db.query(DriverSubscription).join(PaymentOrder).filter(
        DriverSubscription.driver_id == user.id, PaymentOrder.mode == payment_mode()
    ).order_by(DriverSubscription.starts_at.desc()).all()
    return {"category": category, "basic_bps": basic_rate(db), "pro_monthly_price": PRO_PRICES.get(category),
        "plan": "pro" if active_subscription(db, user.id, category, now) else "basic",
        "history": [subscription_data(row, now) for row in rows]}


@app.post("/api/drivers/subscriptions/orders/{request_id}")
def subscription_order(request_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "driver":
        raise HTTPException(status_code=403, detail="Driver account required")
    if len(request_id) != 32 or any(char not in "0123456789abcdef" for char in request_id):
        raise HTTPException(status_code=422, detail="Invalid checkout request ID")
    mode, _, _, _ = gateway_config()
    profile = db.query(DriverProfile).filter_by(user_id=user.id).with_for_update().first()
    category = plan_category(profile.vehicle_category) if profile else None
    if category not in PRO_PRICES or profile.document_status != "approved":
        raise HTTPException(status_code=409, detail="An approved eligible vehicle is required to buy Pro")
    scope = f"{mode}:{user.id}:{category}"
    order = db.get(PaymentOrder, request_id)
    if order and (order.owner_id != user.id or order.category != category):
        raise HTTPException(status_code=409, detail="Checkout request ID is already in use")
    order = order or db.query(PaymentOrder).filter_by(pending_scope=scope).first()
    if not order:
        db.add(PaymentOrder(id=request_id, owner_id=user.id, pending_scope=scope, category=category,
            amount_paise=PRO_PRICES[category] * 100, mode=mode))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        db.query(DriverProfile).filter_by(user_id=user.id).with_for_update().populate_existing().one()
        order = db.get(PaymentOrder, request_id) or db.query(PaymentOrder).filter_by(pending_scope=scope).first()
        if not order or order.owner_id != user.id or order.category != category:
            raise HTTPException(status_code=409, detail="Checkout request ID is already in use")
    order = db.query(PaymentOrder).filter_by(id=order.id).with_for_update().populate_existing().one()
    return open_order(db, order)


@app.post("/api/payments/webhooks/razorpay")
async def razorpay_webhook(request: Request, db: Session = Depends(get_db)):
    from starlette.concurrency import run_in_threadpool

    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 256_000:
            raise HTTPException(status_code=413, detail="Payment event is too large")
    await run_in_threadpool(process_webhook, db, bytes(raw),
        request.headers.get("x-razorpay-signature"), request.headers.get("x-razorpay-event-id"))
    return {"received": True}


def require_admin(user):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator permission required")


@app.get("/api/admin/subscriptions")
def admin_subscriptions(db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_admin(user)
    now = utc_now()
    rows = db.query(DriverSubscription).join(PaymentOrder).filter(PaymentOrder.mode == payment_mode()
        ).order_by(DriverSubscription.starts_at.desc()).limit(250)
    return {"basic_bps": basic_rate(db), "subscriptions": [subscription_data(row, now) for row in rows]}


@app.post("/api/admin/subscriptions/{subscription_id}/revoke")
def revoke_subscription(subscription_id: int, payload: SubscriptionRevokeRequest,
                        db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_admin(user)
    row = db.query(DriverSubscription).join(PaymentOrder).filter(
        DriverSubscription.id == subscription_id, PaymentOrder.mode == payment_mode()).first()
    if not row:
        raise HTTPException(status_code=404, detail="Subscription not found")
    db.query(DriverProfile).filter_by(user_id=row.driver_id).with_for_update().first()
    row = db.query(DriverSubscription).filter_by(id=subscription_id).with_for_update().populate_existing().one()
    now = utc_now()
    if row.revoked_at:
        return subscription_data(row, now)
    if row.expires_at <= now or len(payload.reason.strip()) < 5:
        raise HTTPException(status_code=422, detail="An active or scheduled subscription and a reason are required")
    row.revoked_at = now
    db.add(AuditLog(actor_id=user.id, action="subscription.revoked", details=f"{row.id}: {payload.reason.strip()}"))
    db.commit()
    return subscription_data(row, now)


@app.put("/api/admin/commission/{basis_points}")
def edit_commission(basis_points: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_admin(user)
    if not 0 <= basis_points <= 10000:
        raise HTTPException(status_code=422, detail="Commission must be between 0% and 100%")
    policy = db.query(CommissionPolicy).filter_by(id=1).with_for_update().first()
    if not policy:
        policy = CommissionPolicy(id=1, basic_bps=basis_points)
        db.add(policy)
    policy.basic_bps = basis_points
    db.add(AuditLog(actor_id=user.id, action="commission.updated", details=str(basis_points)))
    db.commit()
    return {"basic_bps": policy.basic_bps}


@app.get("/api/admin/payments")
def admin_payments(db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_admin(user)
    orders = db.query(PaymentOrder).order_by(PaymentOrder.created_at.desc()).limit(250)
    refunds = db.query(Refund, PaymentOrder).join(PaymentOrder).order_by(Refund.created_at.desc()).limit(250)
    totals = db.query(PaymentOrder.mode, PaymentOrder.status, PaymentOrder.category.is_not(None),
        func.sum(PaymentOrder.amount_paise)).group_by(PaymentOrder.mode, PaymentOrder.status, PaymentOrder.category.is_not(None))
    commission = db.query(func.sum(Booking.commission_snapshot["commission"].as_float())).filter(
        Booking.status.in_(("completed", "delivered"))).scalar()
    return {"payments": [order_data(row) for row in orders], "refunds": [refund_data(*row) for row in refunds],
        "totals": [{"mode": mode, "status": status, "subscription": subscription, "amount_paise": amount}
            for mode, status, subscription, amount in totals], "earned_commission": float(money(commission or 0))}


@app.post("/api/admin/refunds/{order_id}")
def admin_refund(order_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_admin(user)
    gateway_config()
    order = db.query(PaymentOrder).filter_by(id=order_id).with_for_update().first()
    if not order or not order.booking_reference or order.status not in {"paid", "refunded"}:
        raise HTTPException(status_code=409, detail="A captured booking payment is required")
    refund = queue_refund(db, order)
    db.commit()
    order = db.query(PaymentOrder).filter_by(id=order_id).with_for_update().populate_existing().one()
    refund = db.query(Refund).filter_by(order_id=order_id).with_for_update().populate_existing().one()
    db.add(AuditLog(actor_id=user.id, action="refund.submitted", details=refund.id))
    return submit_refund(db, refund, order)


connections: dict[int, set[WebSocket]] = {}


async def publish_change(user_ids):
    for user_id in user_ids:
        for socket in tuple(connections.get(user_id, ())):
            try:
                await wait_for(socket.send_json({"type": "booking.updated"}), timeout=1)
            except (RuntimeError, TimeoutError, WebSocketDisconnect, OSError):
                connections.get(user_id, set()).discard(socket)


def publish_booking(booking, additional=()):
    user_ids = {booking.user_id, *additional}
    if booking.driver_id is not None:
        user_ids.add(booking.driver_id)
    from_thread.run(publish_change, user_ids)


def websocket_account(token):
    with SessionLocal() as db:
        payload = session_claims(token, db)
        user_id = int(payload["sub"])
        if db.get(User, user_id):
            return user_id, payload["exp"]
        raise ValueError


@app.websocket("/ws/bookings")
async def booking_socket(websocket: WebSocket):
    from starlette.concurrency import run_in_threadpool
    origin = websocket.headers.get("origin")
    allowed = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    if origin and origin not in {item.strip() for item in allowed.split(",")}:
        await websocket.close(code=4403)
        return
    await websocket.accept()
    try:
        token = await wait_for(websocket.receive_text(), timeout=5)
        user_id, expires = await run_in_threadpool(websocket_account, token)
    except (JWTError, KeyError, ValueError, TimeoutError):
        await websocket.close(code=4401)
        return
    except WebSocketDisconnect:
        return
    connections.setdefault(user_id, set()).add(websocket)
    try:
        while True:
            remaining = expires - datetime.now(timezone.utc).timestamp()
            await wait_for(websocket.receive_text(), timeout=max(0, remaining))
    except TimeoutError:
        await websocket.close(code=4401)
    except WebSocketDisconnect:
        pass
    finally:
        if user_id in connections:
            connections[user_id].discard(websocket)
            if not connections[user_id]:
                connections.pop(user_id)
