from datetime import timedelta
import re
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import email_otp, otp
from backend.database import SessionLocal
from backend.main import app
from backend.models import EmailOTPChallenge, User
from backend.security import hash_password

client = TestClient(app)


@pytest.fixture
def mail(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("OTP_PROVIDER", raising=False)
    monkeypatch.setenv("BREVO_API_KEY", "test-key")
    monkeypatch.setenv("BREVO_SENDER_EMAIL", "sender@example.com")
    monkeypatch.setenv("BREVO_SENDER_NAME", "GoCity Test")
    sent = {}

    def transport(url, *, headers, json, timeout):
        assert url == "https://api.brevo.com/v3/smtp/email"
        assert headers["api-key"] == "test-key"
        assert json["sender"] == {"email": "sender@example.com", "name": "GoCity Test"}
        sent[json["to"][0]["email"]] = re.search(r"\b[0-9]{6}\b", json["textContent"]).group()
        return httpx.Response(201, request=httpx.Request("POST", url))

    monkeypatch.setattr(email_otp.httpx, "post", transport)
    return sent


def email_address():
    return f"gocity-{uuid4().hex}@example.com"


def details():
    return {"phone": str(9000000000 + uuid4().int % 1000000000), "password": "GoCityEmail123",
            "role": "user", "name": "Email QA"}


def session(token):
    return {"Authorization": f"Bearer {token}"}


def ask(email, purpose):
    return client.post("/api/auth/email/request", json={"email": email, "purpose": purpose})


def proof(email, response, code):
    assert response.status_code == 200
    assert set(response.json()) == {"challenge_id", "resend_after_seconds"}
    assert response.json()["resend_after_seconds"] == 60
    return {"email": email, "challenge_id": response.json()["challenge_id"], "otp": code}


def test_email_registration_login_and_password_reset(mail, monkeypatch):
    clock = [email_otp.utc_now()]
    monkeypatch.setattr(email_otp, "utc_now", lambda: clock[0])
    monkeypatch.setattr(otp, "utc_now", lambda: clock[0])
    email = email_address()
    account = details()
    options = client.get("/api/auth/options").json()
    assert options == {
        "email_otp": True, "sms_otp": False, "email_registration_required": True,
        "mobile_auth": "legacy", "mobile_sms_available": False, "mobile_demo": False,
        "mobile_sms_error": "Mobile sign-in is disabled on this server.",
    }
    assert client.post("/api/auth/otp/request", json={"phone": account["phone"]}).status_code == 503
    assert client.post("/api/auth/register", json=account).status_code == 400
    sent = ask(email.upper(), "register")
    code = proof(email, sent, mail[email])
    with SessionLocal() as db:
        stored = db.get(EmailOTPChallenge, code["challenge_id"])
        assert stored.otp_hash != code["otp"]
        assert stored.expires_at == clock[0] + timedelta(minutes=5)
    assert ask(email, "register").status_code == 429
    assert client.post("/api/auth/email/login", json=code).status_code == 400
    assert client.post("/api/auth/email/register", json={**account, **code, "email": email_address()}).status_code == 400
    registration = client.post("/api/auth/email/register", json={**account, **code})
    assert registration.status_code == 200, registration.text
    assert client.post("/api/auth/email/register", json={**account, **code}).status_code == 400
    bearer = session(registration.json()["access_token"])
    assert client.get("/api/auth/me", headers=bearer).json()["email"] == email
    assert client.post("/api/auth/login", json=account).status_code == 200

    clock[0] += timedelta(seconds=60)
    sent = ask(email, "login")
    login = client.post("/api/auth/email/login", json=proof(email, sent, mail[email]))
    assert login.status_code == 200
    assert client.get("/api/auth/me", headers=session(login.json()["access_token"])).json()["email"] == email

    clock[0] += timedelta(seconds=60)
    sent = ask(email, "reset")
    payload = {**proof(email, sent, mail[email]), "new_password": "NewGoCityEmail123"}
    assert client.post("/api/auth/email/reset", json=payload).status_code == 200
    assert client.post("/api/auth/email/reset", json=payload).status_code == 400
    assert client.get("/api/auth/me", headers=bearer).status_code == 401
    assert client.post("/api/auth/login", json=account).status_code == 401
    assert client.post("/api/auth/login", json={**account, "password": payload["new_password"]}).status_code == 200


def test_email_resend_expiry_and_attempt_cap(mail, monkeypatch):
    clock = [email_otp.utc_now()]
    monkeypatch.setattr(email_otp, "utc_now", lambda: clock[0])
    monkeypatch.setattr(otp, "utc_now", lambda: clock[0])
    email = email_address()
    account = details()
    sent = ask(email, "register")
    previous = proof(email, sent, mail[email])
    clock[0] += timedelta(seconds=60)
    sent = ask(email, "register")
    current = proof(email, sent, mail[email])
    assert client.post("/api/auth/email/register", json={**account, **previous}).status_code == 400
    wrong = "000000" if current["otp"] != "000000" else "000001"
    for _ in range(5):
        assert client.post("/api/auth/email/register", json={**account, **current, "otp": wrong}).status_code == 400
    assert client.post("/api/auth/email/register", json={**account, **current}).status_code == 400
    clock[0] += timedelta(seconds=60)
    sent = ask(email, "register")
    current = proof(email, sent, mail[email])
    clock[0] += timedelta(minutes=5)
    assert client.post("/api/auth/email/register", json={**account, **current}).status_code == 400


def test_legacy_account_requires_password_and_code_to_link_email(mail):
    email = email_address()
    account = details()
    with SessionLocal.begin() as db:
        db.add(User(name=account["name"], phone=account["phone"], role="user",
                    password_hash=hash_password(account["password"])))
    answer = client.post("/api/auth/login", json=account).json()
    bearer = session(answer["access_token"])
    request = {"email": email, "current_password": account["password"]}
    path = "/api/auth/email/enroll/request"
    assert client.post(path, headers=bearer, json={**request, "current_password": "wrong"}).status_code == 401
    assert client.post(path, json=request).status_code in (401, 403)
    assert email not in mail
    sent = client.post(path, json=request, headers=bearer)
    challenge = proof(email, sent, mail[email])
    verify = "/api/auth/email/enroll/verify"
    assert client.post(verify, json={**challenge, "current_password": "wrong"}, headers=bearer).status_code == 401
    assert client.get("/api/auth/me", headers=bearer).json()["email"] is None
    assert client.post(verify, json={**challenge, **request}, headers=bearer).status_code == 200
    assert client.get("/api/auth/me", headers=bearer).json()["email"] == email


def test_unknown_email_has_same_request_contract_and_missing_brevo_fails_closed(mail, monkeypatch):
    unknown = email_address()
    sent = ask(unknown, "login")
    assert unknown not in mail
    assert client.post("/api/auth/email/login", json=proof(unknown, sent, "000000")).status_code == 400
    monkeypatch.delenv("BREVO_API_KEY")
    assert ask(email_address(), "register").status_code == 503
    assert client.get("/api/auth/options").json()["email_otp"] is False


def test_render_requires_a_private_signing_key_for_email_otp(mail, monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setattr(email_otp, "PRIVATE_JWT_SECRET", False)
    options = client.get("/api/auth/options").json()
    assert options["email_otp"] is False
    assert options["email_registration_required"] is True
    assert ask(email_address(), "register").status_code == 503
    assert client.post("/api/auth/register", json=details()).status_code == 400
    monkeypatch.setattr(email_otp, "PRIVATE_JWT_SECRET", True)
    assert client.get("/api/auth/options").json()["email_otp"] is True
