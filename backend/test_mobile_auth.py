from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
import secrets
import subprocess
import sys
from types import SimpleNamespace
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from backend import dev_demo, mobile_auth, otp
from backend.database import SessionLocal, engine
from backend.main import app
from backend.models import DriverProfile, MobileChallenge, User
from backend.security import hash_password

CODE = "206481"
BASE = "/api/auth/mobile"


def number() -> str:
    return str(9870000000 + uuid4().int % 10000000)


def authorization(session: dict) -> dict[str, str]:
    return {"Authorization": "Bearer " + session["access_token"]}


@pytest.fixture
def pilot(monkeypatch):
    monkeypatch.setenv("GOCITY_AUTH_MODE", "pilot")
    monkeypatch.setenv("OTP_PROVIDER", "twilio")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC" + "a" * 32)
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "transport-test-only")
    monkeypatch.setenv("TWILIO_VERIFY_LOGIN_SID", "VA" + "b" * 32)
    clock = [mobile_auth.utc_now()]
    monkeypatch.setattr(mobile_auth, "utc_now", lambda: clock[0])
    monkeypatch.setattr(otp, "utc_now", lambda: clock[0])
    verifications = {}
    requests = []

    def transport(request):
        assert request.url.host == "verify.twilio.com"
        assert request.url.path.startswith("/v2/Services/VA" + "b" * 32)
        assert request.headers["authorization"].startswith("Basic ")
        form = parse_qs(request.content.decode())
        requests.append(form)
        if request.url.path.endswith("/Verifications"):
            phone = form["To"][0]
            assert phone.startswith("+") and form["Channel"] == ["sms"]
            if phone == "+971501234567":
                return httpx.Response(403, json={"code": 60605})
            sid = next((sid for sid, value in verifications.items() if value == phone), None)
            if not sid:
                sid = "VE" + uuid4().hex
                verifications[sid] = phone
            return httpx.Response(201, json={"sid": sid, "status": "pending", "to": phone})
        sid = form["VerificationSid"][0]
        phone = verifications.get(sid)
        if not phone:
            return httpx.Response(404)
        approved = form["Code"] == [CODE]
        if approved:
            del verifications[sid]
        return httpx.Response(200, json={"sid": sid, "status": "approved" if approved else "pending", "to": phone})

    pilot_app = FastAPI()
    pilot_app.include_router(app.router)
    pilot_app.include_router(mobile_auth.enrollment_router)
    with httpx.Client(transport=httpx.MockTransport(transport)) as twilio:
        monkeypatch.setattr(otp.httpx, "post", twilio.post)
        with TestClient(pilot_app, client=(uuid4().hex, 1)) as client:
            yield client, clock, requests


def request_code(client, phone, path=BASE, headers=None, role=None):
    payload = {"phone": phone, "role": role} if role else {"phone": phone}
    response = client.post(path + "/request", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert set(response.json()) == {"challenge_id", "resend_after_seconds"}
    assert response.json()["resend_after_seconds"] == 60
    return {"challenge_id": response.json()["challenge_id"], "otp": CODE}


@pytest.mark.parametrize("invalid", ["5123456789", "912345678", "91234567890", "+44123", "९१२३४५६७८९", "9aaaaaaaaa"])
def test_indian_number_validation(pilot, invalid):
    client, _, transport = pilot
    assert client.post(BASE + "/request", json={"phone": invalid}).status_code == 422
    assert not transport


def test_international_signup_and_role_binding(pilot):
    client, clock, transport = pilot
    phone = "+447400123456"
    proof = request_code(client, "+44 7400 123456", role="user")
    assert transport[-1]["To"] == [phone]
    assert client.post(BASE + "/request", json={"phone": phone}).status_code == 429
    token = client.post(BASE + "/verify", json=proof).json()
    assert set(token) == {"registration_token"}
    profile = {**token, "name": "International User", "role": "user"}
    assert client.post(BASE + "/register", json={**profile, "role": "driver"}).status_code == 400
    session = client.post(BASE + "/register", json=profile).json()
    assert session["user"]["phone"] == phone
    assert client.get("/api/drivers/me", headers=authorization(session)).status_code == 403
    clock[0] += timedelta(seconds=60)
    wrong_role = request_code(client, phone, role="driver")
    assert client.post(BASE + "/verify", json=wrong_role).status_code == 409


def test_provider_reports_unsupported_destination(pilot):
    client, _, transport = pilot
    response = client.post(BASE + "/request", json={"phone": "+971501234567"})
    assert response.status_code == 422
    assert "country or number" in response.json()["detail"]
    assert transport[-1]["To"] == ["+971501234567"]


def test_account_formats_share_one_database_identity(pilot):
    client, _, _ = pilot
    phone = number()
    with SessionLocal.begin() as db:
        user = User(phone=phone, name="Existing User", role="user", is_verified=True)
        db.add(user)
        db.flush()
        user_id = user.id
    with pytest.raises(IntegrityError), SessionLocal.begin() as db:
        db.add(User(phone="+91" + phone, name="Duplicate User", role="user"))
    proof = request_code(client, "+91" + phone, role="user")
    login = client.post(BASE + "/verify", json=proof).json()
    assert login["user"]["id"] == user_id


@pytest.mark.parametrize("role", ["user", "driver"])
def test_signup_then_signin_preserves_identity_and_role(pilot, role):
    client, clock, _ = pilot
    phone = number()
    proof = request_code(client, phone)
    assert client.post(BASE + "/verify", json={**proof, "otp": "000000"}).status_code == 400
    assert client.post(BASE + "/verify", json={**proof, "otp": "12345"}).status_code == 422
    verified = client.post(BASE + "/verify", json=proof)
    assert set(verified.json()) == {"registration_token"}
    token = verified.json()["registration_token"]
    payload = {"registration_token": token, "name": "  SMS account  ", "role": role, "language": "gu"}
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + token}).status_code == 401
    assert client.post(BASE + "/verify", json=proof).status_code == 400
    assert client.post(BASE + "/register", json={**payload, "role": "admin"}).status_code == 422
    assert client.post(BASE + "/register", json={**payload, "registration_token": "A" * 43}).status_code == 400
    created = client.post(BASE + "/register", json=payload)
    assert created.status_code == 201
    session = created.json()
    assert session["user"]["phone_verified"] and session["user"]["language"] == "gu"
    assert session["user"]["phone"] == "+91" + phone and session["user"]["name"] == "SMS account"
    assert client.post(BASE + "/register", json=payload).status_code == 400
    assert client.get("/api/auth/me", headers=authorization(session)).json() == session["user"]
    assert client.get("/api/drivers/me", headers=authorization(session)).status_code == (200 if role == "driver" else 403)
    if role == "driver":
        assert client.get("/api/drivers/me", headers=authorization(session)).json()["document_status"] == "not_uploaded"
    with SessionLocal() as db:
        user = db.get(User, session["user"]["id"])
        assert user.password_hash is None and user.email is None

    clock[0] += timedelta(seconds=60)
    login = client.post(BASE + "/verify", json=request_code(client, phone)).json()
    assert login["user"] == session["user"]
    assert login["access_token"] != session["access_token"]


def test_resend_cooldown_attempt_limit_and_expiry(pilot):
    client, clock, calls = pilot
    phone = number()
    proof = request_code(client, phone)
    assert client.post(BASE + "/request", json={"phone": phone}).status_code == 429
    for _ in range(4):
        assert client.post(BASE + "/verify", json={**proof, "otp": "999999"}).status_code == 400
    clock[0] += timedelta(minutes=1)
    assert request_code(client, phone) == proof
    assert client.post(BASE + "/verify", json={**proof, "otp": "999999"}).status_code == 400
    assert client.post(BASE + "/verify", json=proof).status_code == 429
    assert len(calls) == 7
    clock[0] += timedelta(minutes=9)
    assert client.post(BASE + "/verify", json=proof).status_code == 400


def test_registration_proof_expires(pilot):
    client, clock, _ = pilot
    proof = request_code(client, number())
    verified = client.post(BASE + "/verify", json=proof).json()
    clock[0] += timedelta(minutes=10)
    response = client.post(BASE + "/register", json={**verified, "name": "Expired proof", "role": "user"})
    assert response.status_code == 400
    with SessionLocal() as db:
        row = db.get(MobileChallenge, proof["challenge_id"])
        assert row.registration_hash and row.registration_hash != verified["registration_token"]
        assert db.scalar(select(User.id).where(User.phone == row.phone)) is None


def test_existing_legacy_account_requires_enrollment(pilot):
    client, clock, _ = pilot
    phone = number()
    password = "LegacyAccount123"
    with SessionLocal.begin() as db:
        user = User(phone=phone, email="legacy-" + uuid4().hex + "@example.com", name="Legacy Driver",
                    password_hash=hash_password(password), role="driver")
        db.add(user)
        db.flush()
        user_id = user.id
        db.add(DriverProfile(user_id=user_id, city="Ahmedabad", role="ride", document_status="approved"))
    response = client.post(BASE + "/verify", json=request_code(client, phone))
    assert response.status_code == 409
    assert "access_token" not in response.json()
    session = client.post("/api/auth/login", json={"phone": phone, "password": password}).json()
    headers = authorization(session)
    assert client.post(BASE + "/enroll/request", json={"phone": phone}).status_code in {401, 403}

    clock[0] += timedelta(minutes=1)
    enrollment = request_code(client, phone, BASE + "/enroll", headers)
    assert client.post(BASE + "/verify", json=enrollment).status_code == 400
    verified = client.post(BASE + "/enroll/verify", json=enrollment, headers=headers)
    assert verified.status_code == 200 and verified.json()["phone_verified"]
    assert verified.json()["id"] == user_id
    clock[0] += timedelta(minutes=1)
    login = client.post(BASE + "/verify", json=request_code(client, phone)).json()
    assert login["user"]["id"] == user_id and login["user"]["role"] == "driver"
    assert client.get("/api/drivers/me", headers=authorization(login)).json()["document_status"] == "approved"


def test_pilot_mobile_change_revokes_previous_sessions(pilot):
    client, _, _ = pilot
    phone, new_phone = number(), number()
    password = "LegacyAccount123"
    with SessionLocal.begin() as db:
        db.add(User(phone=phone, name="Existing Rider", password_hash=hash_password(password), role="user"))
    session = client.post("/api/auth/login", json={"phone": phone, "password": password}).json()
    headers = authorization(session)
    proof = request_code(client, new_phone, BASE + "/enroll", headers)
    changed = client.post(BASE + "/enroll/verify", json=proof, headers=headers)
    assert changed.status_code == 200
    new_session = changed.json()
    assert new_session["user"]["id"] == session["user"]["id"]
    assert new_session["user"]["phone"] == "+91" + new_phone
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    assert client.get("/api/auth/me", headers=authorization(new_session)).status_code == 200


def test_registration_grant_is_atomic(pilot):
    client, _, _ = pilot
    verified = client.post(BASE + "/verify", json=request_code(client, number())).json()
    payload = {**verified, "name": "Concurrent registration", "role": "user"}

    def submit(_):
        return client.post(BASE + "/register", json=payload).status_code

    with ThreadPoolExecutor(2) as workers:
        assert sorted(workers.map(submit, range(2))) == [201, 400]


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="Requires PostgreSQL row locks")
def test_postgres_concurrent_verification_consumes_the_challenge_once(pilot):
    client, _, calls = pilot
    proof = request_code(client, number())

    def submit(_):
        return client.post(BASE + "/verify", json=proof).status_code

    with ThreadPoolExecutor(2) as workers:
        assert sorted(workers.map(submit, range(2))) == [200, 400]
    assert len(calls) == 2


def test_sms_provider_configuration_fails_closed(pilot, monkeypatch):
    client, _, calls = pilot
    monkeypatch.delenv("TWILIO_VERIFY_LOGIN_SID")
    monkeypatch.setenv("OTP_PROVIDER", "mock")
    assert client.get("/api/auth/options").json()["mobile_sms_available"] is False
    response = client.post(BASE + "/request", json={"phone": number()})
    assert response.status_code == 503 and "Twilio Verify" in response.json()["detail"]
    assert len(calls) == 0


def test_legacy_default_keeps_password_routes_and_disables_new_sms(monkeypatch):
    monkeypatch.delenv("GOCITY_AUTH_MODE", raising=False)
    client = TestClient(app)
    assert client.post(BASE + "/request", json={"phone": number()}).status_code == 404
    assert client.post("/api/auth/login", json={"phone": number(), "password": "unknown"}).status_code == 401


def test_sms_mode_does_not_mount_legacy_authentication():
    subprocess.run([sys.executable, "-c", """
import sys
from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)
paths = client.get("/openapi.json").json()["paths"]
assert "backend.email_otp" not in sys.modules
assert "/api/auth/me" in paths
assert "/api/auth/mobile/request" in paths
assert "/api/auth/mobile/verify" in paths
assert "/api/auth/mobile/register" in paths
assert not any(path.startswith(("/api/auth/email/", "/api/auth/password/", "/api/auth/phone/",
                                "/api/auth/otp/", "/api/auth/mobile/enroll/")) for path in paths)
for path in ("/api/auth/login", "/api/auth/register"):
    assert client.post(path, json={}).status_code == 404
assert client.get("/api/auth/options").json()["mobile_auth"] == "sms"
"""], env={**os.environ, "GOCITY_AUTH_MODE": "sms"}, check=True)


@pytest.fixture
def demo(monkeypatch):
    if not mobile_auth.is_demo_database(engine.url):
        pytest.skip("Requires the isolated localhost gocity_demo PostgreSQL database")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("GOCITY_AUTH_MODE", "sms")
    monkeypatch.setenv("OTP_PROVIDER", "mock")
    monkeypatch.setenv("DEMO_OTP", "123456")
    clock = [mobile_auth.utc_now()]
    monkeypatch.setattr(mobile_auth, "utc_now", lambda: clock[0])
    monkeypatch.setattr(otp, "utc_now", lambda: clock[0])
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 1)) as client:
        yield client, clock


@pytest.mark.parametrize("role", [None, "user", "driver"])
def test_demo_registration_signin_and_logout(demo, role):
    client, clock = demo
    phone = number()
    assert client.get("/api/auth/options").json()["mobile_sms_available"] is True
    assert client.get("/api/auth/options").json()["mobile_demo"] is True
    proof = {**request_code(client, phone, role=role), "otp": "123456"}
    assert client.post(BASE + "/verify", json={**proof, "otp": CODE}).status_code == 400
    with SessionLocal() as db:
        assert db.scalar(select(User.id).where(User.phone == "+91" + phone)) is None
    response = client.post(BASE + "/verify", json=proof)
    assert response.status_code == 200
    assert client.post(BASE + "/verify", json=proof).status_code == 400
    if role == "driver":
        assert set(response.json()) == {"registration_token"}
        payload = {**response.json(), "name": "Demo Rider", "role": role}
        registration = client.post(BASE + "/register", json=payload)
        assert registration.status_code == 201
        session = registration.json()
    else:
        session = response.json()
        assert session["user"]["name"] == "Demo User"
    assert session["user"]["role"] == (role or "user") and session["user"]["phone_verified"] is False
    assert client.get("/api/auth/me", headers=authorization(session)).json() == session["user"]
    assert client.get("/api/drivers/me", headers=authorization(session)).status_code == (200 if role == "driver" else 403)
    assert client.post("/api/auth/logout", headers=authorization(session)).status_code == 200
    assert client.get("/api/auth/me", headers=authorization(session)).status_code == 401
    clock[0] += timedelta(seconds=60)
    existing = client.post(BASE + "/verify", json={**request_code(client, phone), "otp": "123456"})
    assert existing.json()["user"] == session["user"]


def test_demo_resend_expiry_and_attempt_limit(demo):
    client, clock = demo
    phone = number()
    assert client.post(BASE + "/request", json={"phone": "5123456789"}).status_code == 422
    proof = {**request_code(client, f" {phone} "), "otp": "123456"}
    assert client.post(BASE + "/request", json={"phone": phone}).status_code == 429
    clock[0] += timedelta(seconds=60)
    replacement = {**request_code(client, phone), "otp": "123456"}
    assert client.post(BASE + "/verify", json=proof).status_code == 400
    for _ in range(5):
        assert client.post(BASE + "/verify", json={**replacement, "otp": "000000"}).status_code == 400
    assert client.post(BASE + "/verify", json=replacement).status_code == 429
    clock[0] += timedelta(seconds=60)
    expiring = {**request_code(client, phone), "otp": "123456"}
    clock[0] += timedelta(minutes=5)
    assert client.post(BASE + "/verify", json=expiring).status_code == 400


def test_demo_refuses_non_demo_accounts(demo):
    client, _ = demo
    phone = number()
    with SessionLocal.begin() as db:
        db.add(User(phone=phone, name="Imported User", role="user", is_verified=True))
    proof = {**request_code(client, phone), "otp": "123456"}
    response = client.post(BASE + "/verify", json=proof)
    assert response.status_code == 403
    assert "access_token" not in response.json()


def test_demo_launcher_uses_only_the_dedicated_database_and_local_proxy(monkeypatch, tmp_path):
    monkeypatch.setattr(dev_demo, "ROOT", tmp_path)
    monkeypatch.setenv("DATABASE_URL", "postgresql://production.example/production")
    monkeypatch.setenv("VITE_API_URL", "https://production.example")
    monkeypatch.setenv("PGHOSTADDR", "192.0.2.1")
    monkeypatch.setenv("GOCITY_DEMO_DATABASE_URL", "postgresql://production.example/gocity_demo")
    with pytest.raises(SystemExit, match="localhost PostgreSQL database gocity_demo"):
        dev_demo.demo_environment()

    monkeypatch.delenv("GOCITY_DEMO_DATABASE_URL")
    (tmp_path / ".env.demo.local").write_text("GOCITY_DEMO_DATABASE_URL=postgresql://local@127.0.0.1:55437/gocity_demo\n")
    env = dev_demo.demo_environment()
    assert env["DATABASE_URL"] == "postgresql+psycopg://local@127.0.0.1:55437/gocity_demo"
    assert env["GOCITY_LOCAL_API_ORIGIN"] == "http://127.0.0.1:8000" and env["VITE_API_URL"] == ""
    assert (env["APP_ENV"], env["GOCITY_AUTH_MODE"], env["OTP_PROVIDER"], env["DEMO_OTP"]) == ("development", "sms", "mock", "123456")
    assert "PGHOSTADDR" not in env


def test_demo_api_reports_a_misconfigured_database(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("GOCITY_AUTH_MODE", "sms")
    monkeypatch.setenv("OTP_PROVIDER", "mock")
    monkeypatch.setenv("DEMO_OTP", "123456")
    monkeypatch.setattr(mobile_auth, "engine", SimpleNamespace(url=make_url("sqlite://")))
    options = TestClient(app).get("/api/auth/options").json()
    assert options["mobile_auth"] == "sms" and not options["mobile_demo"] and not options["mobile_sms_available"]
    assert options["mobile_sms_error"] == "Demo OTP requires the localhost PostgreSQL database gocity_demo."


def test_demo_rejects_nonlocal_and_hosted_use(demo, monkeypatch):
    client, _ = demo
    proof = {**request_code(client, number()), "otp": "123456"}
    with TestClient(app, client=("192.0.2.1", 1)) as remote:
        assert remote.get("/api/auth/options").json()["mobile_sms_available"] is False
        assert remote.post(BASE + "/verify", json=proof).status_code == 503
    assert client.post(BASE + "/verify", json=proof, headers={"Origin": "https://public.example"}).status_code == 503
    monkeypatch.setenv("DEMO_OTP", CODE)
    assert client.get("/api/auth/options").json()["mobile_sms_available"] is False
    monkeypatch.setenv("DEMO_OTP", "123456")
    monkeypatch.setenv("RENDER", "true")
    assert client.post(BASE + "/verify", json=proof).status_code == 503
    monkeypatch.delenv("RENDER")
    monkeypatch.setenv("VERCEL", "1")
    assert client.post(BASE + "/verify", json=proof).status_code == 503
    monkeypatch.delenv("VERCEL")
    monkeypatch.setenv("APP_ENV", "production")
    assert client.post(BASE + "/verify", json=proof).status_code == 503
    production = subprocess.run([sys.executable, "-c", "import backend.main"], capture_output=True, text=True,
                                env={**os.environ, "JWT_SECRET": secrets.token_urlsafe(48)})
    assert production.returncode != 0 and "disables mock OTP" in production.stderr
