from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import otp
from backend.database import SessionLocal
from backend.main import app
from backend.models import User
from backend.security import hash_password


@pytest.mark.parametrize("purpose", ["login", "reset"])
def test_twilio_auth_flow(monkeypatch, purpose):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("OTP_PROVIDER", "twilio")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC" + "1" * 32)
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-token")
    services = {"login": "VA" + "2" * 32, "reset": "VA" + "3" * 32, "phone": "VA" + "4" * 32}
    for use, sid in services.items():
        monkeypatch.setenv(f"TWILIO_VERIFY_{use.upper()}_SID", sid)

    client = TestClient(app)
    credentials = {"phone": str(9000000000 + uuid4().int % 1000000000), "password": "GoCity123"}
    with SessionLocal.begin() as db:
        account = User(phone=credentials["phone"], name="Auth Test", role="user",
                       password_hash=hash_password(credentials["password"]))
        db.add(account)
        db.flush()
        user_id = account.id
    login = client.post("/api/auth/login", json=credentials)
    assert login.status_code == 200
    original_session = {"Authorization": "Bearer " + login.json()["access_token"]}
    verification_sid = "VE" + "5" * 32
    code = "381604"
    target = "+91" + credentials["phone"]
    provider_requests = []

    def verify_service(request):
        assert request.url.host == "verify.twilio.com"
        assert request.url.path.startswith(f"/v2/Services/{services[purpose]}/")
        assert request.headers["authorization"].startswith("Basic ")
        form = parse_qs(request.content.decode())
        action = request.url.path.rsplit("/", 1)[-1]
        provider_requests.append(action)
        if action == "Verifications":
            assert form == {"To": [target], "Channel": ["sms"]}
            return httpx.Response(201, json={"sid": verification_sid, "status": "pending", "to": target})
        assert action == "VerificationCheck"
        assert form["VerificationSid"] == [verification_sid]
        status = "approved" if form["Code"] == [code] else "pending"
        return httpx.Response(200, json={"sid": verification_sid, "status": status, "to": target})

    with httpx.Client(transport=httpx.MockTransport(verify_service)) as twilio_client:
        monkeypatch.setattr(otp.httpx, "post", twilio_client.post)
        phone = credentials["phone"]
        sent = client.post("/api/auth/otp/request", json={"phone": phone, "purpose": purpose})
        assert sent.status_code == 200
        assert "simulated_otp" not in sent.json()
        assert client.post("/api/auth/otp/request", json={"phone": phone, "purpose": purpose}).status_code == 429

        if purpose == "login":
            path = "/api/auth/otp/verify"
            payload = {"phone": phone, "purpose": "login"}
        else:
            path = "/api/auth/password/reset"
            payload = {"phone": phone, "new_password": "NewGoCity123"}
        assert client.post(path, json={**payload, "otp": "000000"}).status_code == 400
        verified = client.post(path, json={**payload, "otp": code})
        assert verified.status_code == 200
        assert client.post(path, json={**payload, "otp": code}).status_code == 400
        assert provider_requests == ["Verifications", "VerificationCheck", "VerificationCheck"]

    if purpose == "login":
        session = {"Authorization": "Bearer " + verified.json()["access_token"]}
        assert client.get("/api/auth/me", headers=session).json()["id"] == user_id
    else:
        assert client.get("/api/auth/me", headers=original_session).status_code == 401
        assert client.post("/api/auth/login", json=credentials).status_code == 401
        assert client.post("/api/auth/login", json={**credentials, "password": "NewGoCity123"}).status_code == 200


def test_production_otp_fails_closed_without_provider(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("OTP_PROVIDER", raising=False)
    result = TestClient(app).post("/api/auth/otp/request", json={"phone": "9000001234", "purpose": "login"})
    assert result.status_code == 503
    assert result.json() == {"detail": "Phone verification provider is unavailable"}


def test_render_disables_development_sms_even_without_app_env(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("OTP_PROVIDER", "mock")
    client = TestClient(app)
    assert client.get("/api/auth/options").json()["sms_otp"] is False
    assert client.post("/api/auth/otp/request", json={"phone": "9000001234"}).status_code == 503
