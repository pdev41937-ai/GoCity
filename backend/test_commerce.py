import hashlib
import hmac
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from backend import billing, main, otp
from backend.database import Base, get_db
from backend.dispatch import utc_now
from backend.models import Booking, DriverProfile, DriverSubscription, Fare, PaymentEvent, PaymentOrder, User
from backend.pricing import fare_breakdown
from backend.security import create_token, hash_password


@pytest.mark.parametrize(("distance", "additional", "fare"), [
    (0, 0, 25), (1.19, 0, 25), (1.2, 0, 25),
    (1.20025, 0.00025, 25.01), (1.45, 0.25, 30), (3.333, 2.133, 67.66),
])
def test_pricing_boundaries(distance, additional, fare):
    rule = SimpleNamespace(included_km=1.2, per_km=20, base_fare=25, pricing_version="distance-v1")
    result = fare_breakdown(rule, distance)
    assert result["additional_km"] == additional
    assert result["total"] == fare


@pytest.mark.parametrize("distance", [-0.1, float("nan"), float("inf"), "invalid"])
def test_unusable_distance(distance):
    with pytest.raises(ValueError):
        fare_breakdown(None, distance)


@pytest.fixture
def commerce(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'commerce.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)
    with session.begin() as db:
        users = [User(name=role, phone=str(9822000000 + index), role=role,
            password_hash=hash_password("GoCity123")) for index, role in enumerate(("user", "driver", "driver", "admin"))]
        db.add_all(users)
        db.flush()
        ids = [user.id for user in users]
        db.add_all([DriverProfile(user_id=driver, role="ride", city="Ahmedabad", vehicle_category="Sedan",
            document_status="approved", is_online=True, latitude=23.0225, longitude=72.5714,
            location_updated_at=utc_now()) for driver in ids[1:3]])
        db.add(Fare(category="Sedan", base_fare=72, included_km=3, per_km=24, pricing_version="distance-v1"))

    def connect():
        with session() as db:
            yield db

    def headers(index):
        return {"Authorization": "Bearer " + create_token(ids[index])}

    monkeypatch.setitem(main.app.dependency_overrides, get_db, connect)
    try:
        with TestClient(main.app) as client:
            yield client, session, headers, ids
    finally:
        engine.dispose()


def route_payload(**values):
    route = {"pickup": "Ellis Bridge", "dropoff": "Manek Chowk", "distance_km": 3.125,
             "pickup_coordinates": [72.5714, 23.0225], "dropoff_coordinates": [72.5871, 23.0290]}
    return {"service": "ride", "option_name": "Sedan", "pickup": route["pickup"], "dropoff": route["dropoff"],
        "route_token": main.sign_route(route)["route_token"], **values}


def test_fare_version_and_decline_persist_across_logout(commerce):
    client, _, headers, _ = commerce
    payload = route_payload()
    quote = client.post("/api/fares/quote", json={"service": "ride", "route_token": payload["route_token"]},
        headers=headers(0)).json()[0]
    assert quote["total"] == 75
    trip = client.post("/api/bookings", json=payload | {"pricing_version": quote["pricing_version"]}, headers=headers(0))
    assert trip.json()["fare_breakdown"]["additional_km"] == 0.125
    reference = trip.json()["id"]
    assert client.post(f"/api/bookings/{reference}/decline", headers=headers(0)).status_code == 403
    first = client.post("/api/auth/login", json={"phone": "9822000001", "password": "GoCity123"}).json()["access_token"]
    first_headers = {"Authorization": "Bearer " + first}
    assert client.get("/api/drivers/me", headers=first_headers).json()["offers"][0]["id"] == reference
    assert client.post(f"/api/bookings/{reference}/decline", headers=first_headers).status_code == 200
    assert client.post(f"/api/bookings/{reference}/decline", headers=first_headers).status_code == 200
    assert client.post("/api/auth/logout", headers=first_headers).status_code == 200
    second = client.post("/api/auth/login", json={"phone": "9822000001", "password": "GoCity123"}).json()["access_token"]
    fresh_headers = {"Authorization": "Bearer " + second}
    assert client.get("/api/drivers/me", headers=fresh_headers).json()["offers"] == []
    assert client.post(f"/api/bookings/{reference}/accept", headers=fresh_headers).status_code == 409
    assert client.get("/api/drivers/me", headers=headers(2)).json()["offers"][0]["id"] == reference
    assert client.put("/api/admin/fares", headers=headers(3), json={
        "category": "Sedan", "base_fare": 80, "included_km": 3, "per_km": 24}).status_code == 200
    assert client.post("/api/bookings", json=payload | {"pricing_version": quote["pricing_version"]},
        headers=headers(0)).status_code == 409
    assert client.get("/api/bookings", headers=headers(0)).json()[0]["price"] == 75


@pytest.fixture
def gateway(monkeypatch):
    secret = "only-test-webhook-secret"
    monkeypatch.setenv("RAZORPAY_MODE", "test")
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_fixture")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "only-test-gateway-secret")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", secret)
    calls = []

    def fake_provider(method, path, body=None, headers=None):
        calls.append((method, path, body, headers))
        if path == "/orders":
            return body | {"id": "order_" + str(len(calls))}
        assert method == "POST" and path.endswith("/refund")
        assert headers["X-Refund-Idempotency"] == body["receipt"]
        return {"id": "rfnd_1", "amount": body["amount"], "payment_id": path.split("/")[-2], "status": "pending"}

    monkeypatch.setattr(billing, "provider_request", fake_provider)

    def notify(client, order, event_id, *, kind="payment.captured", amount=None, signed=True, payment_id=None):
        entity = {"id": payment_id or "pay_" + order["provider_order_id"],
            "order_id": order["provider_order_id"], "amount": order["amount_paise"] if amount is None else amount,
            "currency": "INR"}
        name = kind.split(".")[0]
        if name == "refund":
            entity.update(id="rfnd_1", payment_id="pay_" + order["provider_order_id"])
        body = json.dumps({"event": kind, "payload": {name: {"entity": entity}}}).encode()
        signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest() if signed else "forged"
        return client.post("/api/payments/webhooks/razorpay", content=body,
            headers={"X-Razorpay-Signature": signature, "X-Razorpay-Event-Id": event_id})

    return notify, calls


def test_subscription_capture_renewal_expiry_and_immutable_commission(commerce, gateway, monkeypatch):
    client, session, headers, ids = commerce
    notify, calls = gateway
    path = "/api/drivers/subscriptions/orders/" + "b" * 32
    assert client.get("/api/admin/subscriptions", headers=headers(0)).status_code == 403
    assert client.post(path, headers=headers(0)).status_code == 403
    assert client.get("/api/drivers/subscriptions", headers=headers(1)).json()["plan"] == "basic"
    first = client.post("/api/bookings", json=route_payload(), headers=headers(0)).json()["id"]
    assert client.post(f"/api/bookings/{first}/accept", headers=headers(1)).status_code == 200
    order = client.post(path, headers=headers(1)).json()
    assert order["amount_paise"] == 49900
    assert client.post(path, headers=headers(1)).json()["id"] == order["id"]
    assert len(calls) == 1
    assert notify(client, order, "invalid", signed=False).status_code == 401
    assert notify(client, order, "wrong-amount", amount=17900).status_code == 422
    assert notify(client, order, "capture").status_code == 200
    assert notify(client, order, "capture").status_code == 200
    assert notify(client, order, "capture-other-id").status_code == 200
    assert notify(client, order, "different-payment", payment_id="pay_unexpected").status_code == 409
    with session() as db:
        trip = db.query(Booking).filter_by(reference=first).one()
        assert trip.commission_snapshot["commission"] == 7.5
        assert trip.commission_snapshot["driver_payout"] == 67.5
        assert db.query(DriverSubscription).count() == 1
        assert db.query(PaymentEvent).count() == 2
    assert client.post(path, headers=headers(1)).json()["status"] == "paid"
    assert client.post(f"/api/bookings/{first}/cancel", headers=headers(3)).status_code == 405
    assert client.patch(f"/api/bookings/{first}/cancel", headers=headers(3)).status_code == 200

    second = client.post("/api/bookings", json=route_payload(), headers=headers(0)).json()["id"]
    assert client.post(f"/api/bookings/{second}/accept", headers=headers(1)).status_code == 200
    renewed = client.post(path.replace("b" * 32, "c" * 32), headers=headers(1)).json()
    assert notify(client, renewed, "renewal").status_code == 200
    status = client.get("/api/drivers/subscriptions", headers=headers(1)).json()
    assert status["plan"] == "pro"
    assert [row["status"] for row in status["history"]] == ["scheduled", "active"]
    assert status["history"][0]["starts_at"] == status["history"][1]["expires_at"]
    assert client.post("/api/support", json={"subject": "Support", "message": "Please help me."}, headers=headers(1)).json()["priority"]
    monkeypatch.setenv("APP_ENV", "production")
    with session() as db:
        assert billing.active_subscription(db, ids[1], "Sedan", utc_now()) is None
    monkeypatch.delenv("APP_ENV")
    revoke = f"/api/admin/subscriptions/{status['history'][0]['id']}/revoke"
    assert client.post(revoke, json={"reason": "Duplicate renewal investigation"}, headers=headers(1)).status_code == 403
    assert client.post(revoke, json={"reason": "Duplicate renewal investigation"}, headers=headers(3)).json()["status"] == "revoked"
    assert client.get("/api/drivers/subscriptions", headers=headers(1)).json()["plan"] == "pro"
    expires = datetime.fromisoformat(status["history"][0]["expires_at"].removesuffix("Z"))
    monkeypatch.setattr(main, "utc_now", lambda: expires)
    monkeypatch.setattr(billing, "utc_now", lambda: expires)
    assert client.get("/api/drivers/subscriptions", headers=headers(1)).json()["plan"] == "basic"
    assert client.put("/api/admin/commission/1500", headers=headers(3)).status_code == 200
    with session() as db:
        assert db.query(Booking).filter_by(reference=second).one().commission_snapshot["commission"] == 0
        assert billing.active_subscription(db, ids[1], "Sedan", expires) is None
        assert billing.commission_snapshot(db, db.query(Booking).first(), ids[1])["rate_bps"] == 1500
    assert billing.term_end(datetime(2028, 1, 31)) == datetime(2028, 2, 29)


def test_booking_payment_and_cancellation_refund(commerce, gateway):
    client, session, headers, _ = commerce
    notify, calls = gateway
    row = client.post("/api/bookings", json=route_payload(payment_method="online"), headers=headers(0)).json()
    reference = row["id"]
    assert client.post(f"/api/bookings/{reference}/payment", headers=headers(1)).status_code == 404
    order = client.post(f"/api/bookings/{reference}/payment", headers=headers(0)).json()
    assert client.post(f"/api/bookings/{reference}/payment", headers=headers(0)).json()["id"] == order["id"]
    assert order["amount_paise"] == 7500
    assert client.patch(f"/api/bookings/{reference}/cancel", headers=headers(0)).status_code == 200
    assert notify(client, order, "late-capture").status_code == 200
    report = client.get("/api/admin/payments", headers=headers(3)).json()
    assert report["refunds"][0]["status"] == "requested"
    path = "/api/admin/refunds/" + order["id"]
    assert client.post(path, headers=headers(0)).status_code == 403
    assert client.post(path, headers=headers(3)).json()["status"] == "submitted"
    assert client.post(path, headers=headers(3)).json()["status"] == "submitted"
    assert notify(client, order, "refund-event", kind="refund.processed").status_code == 200
    assert client.get("/api/payments", headers=headers(0)).json()[0]["status"] == "refunded"
    assert len(calls) == 2
    with session() as db:
        assert db.query(PaymentOrder).count() == 1


def test_health_database_failure(monkeypatch):
    def unavailable():
        def fail(_):
            raise OperationalError("SELECT 1", {}, Exception("private host name"))
        yield SimpleNamespace(execute=fail)

    monkeypatch.setitem(main.app.dependency_overrides, get_db, unavailable)
    response = TestClient(main.app).get("/api/health")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}


def test_twilio_binding_and_throttle(commerce, monkeypatch):
    client, _, _, _ = commerce
    config = ("AC-test", "test-secret", "VA-test")
    monkeypatch.setattr(main, "otp_provider", lambda _: config)
    monkeypatch.setattr(otp, "provider", lambda _: config)
    sent = []

    def provider(_, resource, payload):
        sent.append((resource, payload))
        return {"sid": "VEtest", "status": "pending" if resource == "Verifications" else "approved", "to": "+919822000000"}

    monkeypatch.setattr(main, "twilio", provider)
    monkeypatch.setattr(otp, "twilio", provider)
    request = {"phone": "9822000000", "purpose": "login"}
    assert client.post("/api/auth/otp/request", json=request).json() == {"detail": "OTP created"}
    assert client.post("/api/auth/otp/request", json=request | {"purpose": "reset"}).status_code == 429
    assert client.post("/api/auth/otp/verify", json=request | {"otp": "123456"}).json()["access_token"]
    assert client.post("/api/auth/otp/verify", json=request | {"otp": "123456"}).status_code == 400
    assert sent[-1][1]["VerificationSid"] == "VEtest"


def test_google_route_uses_server_distance_and_geocode(monkeypatch):
    monkeypatch.setenv("ROUTE_PROVIDER", "google")
    monkeypatch.setenv("GOOGLE_MAPS_APPROVED_FOR_BOOKING", "1")
    monkeypatch.setenv("GOOGLE_MAPS_SERVER_KEY", "only-test-maps-key")
    from backend.google_maps import google_route

    class Google:
        def get(self, url, **options):
            assert url.endswith("Ellis%20Bridge")
            assert options["headers"]["X-Goog-Api-Key"] == "only-test-maps-key"
            return self.response({"results": [{"location": {"latitude": 23.0225, "longitude": 72.5714}}]})

        def post(self, url, **options):
            assert url.endswith(":computeRoutes")
            assert options["json"]["origin"]["location"]["latLng"]["longitude"] == 72.5714
            return self.response({"routes": [{"distanceMeters": 3125, "duration": "180s"}]})

        @staticmethod
        def response(body):
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)

    route = google_route(Google(), "only-test-maps-key", "Ellis Bridge", "23.0290, 72.5871")
    assert route["distance_km"] == 3.125
    assert route["duration_minutes"] == 3
    assert "geometry" not in route
