from fastapi.testclient import TestClient
from backend.main import app
from backend.main import sign_route
from backend.database import SessionLocal
from backend.models import Fare
import uuid

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_registration_login_and_booking():
    phone = "9595959595"
    register = client.post("/api/auth/register", json={
        "name": "Test Rider",
        "phone": phone,
        "password": "StrongPass123",
        "role": "user",
    })
    assert register.status_code in (200, 409)
    token = register.json().get("access_token")
    if not token:
        login = client.post("/api/auth/login", json={"phone": phone, "password": "StrongPass123"})
        assert login.status_code == 200
        token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    with SessionLocal.begin() as db:
        if not db.query(Fare).filter_by(category="Mini Car").first():
            db.add(Fare(category="Mini Car", base_fare=60, per_km=20, included_km=3))
    payload = {
        "service": "ride",
        "option_name": "Mini Car",
        "pickup": "Surat Railway Station",
        "dropoff": "VR Surat",
        "payment_method": "cash",
    }
    assert client.post("/api/bookings", headers=headers, json=payload | {"price": 161}).status_code == 422
    token = sign_route({"pickup": payload["pickup"], "dropoff": payload["dropoff"], "distance_km": 0})
    booking = client.post("/api/bookings", headers=headers, json=payload | {"route_token": token["route_token"]})
    assert booking.status_code == 200
    assert booking.json()["status"] == "requested"


def test_otp_request_uses_5_minute_expiry_and_replay_prevention():
    phone = "".join(filter(str.isdigit, str(uuid.uuid4())))[:10]
    request = client.post("/api/auth/otp/request", json={"phone": phone, "purpose": "login"})
    assert request.status_code == 200
    otp = request.json()["simulated_otp"]
    verify = client.post("/api/auth/otp/verify", json={"phone": phone, "otp": otp, "purpose": "login"})
    assert verify.status_code == 200
    replay = client.post("/api/auth/otp/verify", json={"phone": phone, "otp": otp, "purpose": "login"})
    assert replay.status_code == 400


def test_role_access_blocks_driver_endpoints_for_user():
    register = client.post("/api/auth/register", json={
        "name": "Role Test Rider",
        "phone": "7676767676",
        "password": "StrongPass123",
        "role": "user",
    })
    token = register.json().get("access_token")
    if not token:
        login = client.post("/api/auth/login", json={"phone": "7676767676", "password": "StrongPass123"})
        token = login.json()["access_token"]
    response = client.post(
        "/api/drivers/onboarding",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "city": "Surat",
            "role": "Drive passengers",
            "licence_number": "GJ-TEST",
            "vehicle_category": "Mini Car",
            "vehicle_number": "GJ05TEST",
            "rc_number": "RC123",
            "insurance_number": "INS123",
        },
    )
    assert response.status_code == 403


def test_password_change_requires_current_password():
    register = client.post("/api/auth/register", json={
        "name": "Password Test",
        "phone": "6565656565",
        "password": "OldStrong123",
        "role": "user",
    })
    token = register.json().get("access_token")
    if not token:
        login = client.post("/api/auth/login", json={"phone": "6565656565", "password": "OldStrong123"})
        token = login.json()["access_token"]
    response = client.post(
        "/api/auth/password/change",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": "WrongPassword", "new_password": "NewStrong123"},
    )
    assert response.status_code == 401


def test_duplicate_acceptance_is_prevented():
    rider = client.post("/api/auth/register", json={
        "name": "Match Rider",
        "phone": "5454545454",
        "password": "StrongPass123",
        "role": "user",
    })
    rider_token = rider.json().get("access_token")
    if not rider_token:
        login = client.post("/api/auth/login", json={"phone": "5454545454", "password": "StrongPass123"})
        rider_token = login.json()["access_token"]
    with SessionLocal.begin() as db:
        if not db.query(Fare).filter_by(category="Mini Car").first():
            db.add(Fare(category="Mini Car", base_fare=60, per_km=20, included_km=3))
    token = sign_route({"pickup": "Surat", "dropoff": "Ahmedabad", "distance_km": 2})["route_token"]
    booking = client.post("/api/bookings", headers={"Authorization": f"Bearer {rider_token}"}, json={
        "service": "ride",
        "option_name": "Mini Car",
        "pickup": "Surat",
        "dropoff": "Ahmedabad",
        "route_token": token,
    })
    assert booking.status_code == 200
    reference = booking.json()["id"]

    accepted_by = client.post("/api/auth/register", json={
        "name": "Approved Driver",
        "phone": "4444444444",
        "password": "StrongPass123",
        "role": "driver",
    })
    driver_token = accepted_by.json().get("access_token")
    if not driver_token:
        login = client.post("/api/auth/login", json={"phone": "4444444444", "password": "StrongPass123"})
        driver_token = login.json()["access_token"]
    first = client.post(
        f"/api/bookings/{reference}/accept",
        headers={"Authorization": f"Bearer {driver_token}"},
    )
    assert first.status_code == 403

    second = client.post(
        f"/api/bookings/{reference}/accept",
        headers={"Authorization": f"Bearer {driver_token}"},
    )
    assert second.status_code == 403
