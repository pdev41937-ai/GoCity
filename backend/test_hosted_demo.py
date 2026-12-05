"""Tests for the opt-in sandbox. A separate PostgreSQL role/database is required for integration tests."""
from datetime import datetime, timedelta, timezone
import os

import jwt
import pytest

from backend.hosted_demo_config import hosted_demo_database_url, hosted_demo_origin, hosted_demo_signing_key


def test_hosted_demo_rejects_production_connection_settings(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://production/production")
    with pytest.raises(RuntimeError, match="dedicated database"):
        hosted_demo_database_url()
    monkeypatch.delenv("DATABASE_URL")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.setenv("GOCITY_AUTH_MODE", "sms")
    monkeypatch.setenv("OTP_PROVIDER", "hosted-demo")
    monkeypatch.setenv("HOSTED_DEMO_DATABASE_URL", "postgresql://gocity_hosted_demo_app:test@db/production")
    with pytest.raises(RuntimeError, match="dedicated gocity_hosted_demo"):
        hosted_demo_database_url()


def test_hosted_demo_accepts_separate_https_origin(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("HOSTED_DEMO_FRONTEND_ORIGIN", "https://gocity-demo-example.vercel.app")
    assert hosted_demo_origin() == "https://gocity-demo-example.vercel.app"
    monkeypatch.setenv("HOSTED_DEMO_FRONTEND_ORIGIN", "https://gocity-pi.vercel.app")
    with pytest.raises(RuntimeError, match="separate demo origin"):
        hosted_demo_origin()


@pytest.mark.skipif(os.getenv("APP_ENV") != "hosted-demo", reason="requires isolated hosted demo settings")
def test_invite_otp_and_disabled_payment_and_dispatch():
    from fastapi.testclient import TestClient
    from backend.hosted_demo import ACCESS_AUDIENCE
    from backend.main import app

    origin = hosted_demo_origin()
    client = TestClient(app)
    assert client.get("/api/health").json()["hosted_demo"] is True
    assert client.get("/api/auth/options").json()["code"] == "demo_access_required"
    request = {"phone": "+12025550197", "role": "user"}
    assert client.post("/api/auth/mobile/request", json=request).status_code == 403

    invite = {"access_key": os.environ["HOSTED_DEMO_ACCESS_KEY"]}
    assert client.post("/api/demo/access", json=invite, headers={"Origin": "https://wrong.example"}).status_code == 403
    assert client.post("/api/demo/access", json={"access_key": "123456"}, headers={"Origin": origin}).status_code == 401
    grant = client.post("/api/demo/access", json=invite, headers={"Origin": origin})
    assert grant.status_code == 200 and grant.headers["access-control-allow-origin"] == origin
    access = {"X-GoCity-Demo-Access": grant.json()["access_token"]}
    headers = {**access, "Origin": origin}
    options = client.get("/api/auth/options", headers=headers).json()
    assert options["mobile_demo"] and options["mobile_sms_available"]
    assert not options["email_otp"] and options["mobile_auth"] == "sms"

    challenge = client.post("/api/auth/mobile/request", json=request, headers=headers)
    assert challenge.status_code == 200
    proof = {"challenge_id": challenge.json()["challenge_id"], "otp": "123456"}
    assert client.post("/api/auth/mobile/verify", json=proof).status_code == 403
    assert client.post("/api/auth/mobile/verify", json={**proof, "otp": "000000"}, headers=headers).status_code == 400
    session = client.post("/api/auth/mobile/verify", json=proof, headers=headers)
    assert session.status_code == 200
    assert session.json()["user"]["name"] == "Demo User"
    assert not session.json()["user"]["phone_verified"]
    assert client.post("/api/auth/mobile/verify", json=proof, headers=headers).status_code == 400
    token = session.json()["access_token"]
    with pytest.raises(jwt.InvalidTokenError):
        jwt.decode(token, os.environ["HOSTED_DEMO_JWT_SECRET"], algorithms=["HS256"])

    account = {**headers, "Authorization": "Bearer " + token}
    assert client.get("/api/auth/me", headers=account).status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": account["Authorization"]}).status_code == 403
    assert client.get("/api/payments/config", headers=account).json() == {"enabled": False}
    for path in ("/api/bookings", "/api/bookings/test/payment", "/api/bookings/test/accept", "/api/payments/webhooks/razorpay"):
        assert client.post(path, headers=account, json={}).status_code == 403
    assert client.patch("/api/drivers/location", headers=account, json={}).status_code == 403
    assert client.post("/api/auth/login", headers=account, json={}).status_code == 403

    rider_challenge = client.post("/api/auth/mobile/request", json={"phone": "+14165550198", "role": "driver"}, headers=headers)
    assert rider_challenge.status_code == 200
    rider_proof = {"challenge_id": rider_challenge.json()["challenge_id"], "otp": "123456"}
    rider_registration = client.post("/api/auth/mobile/verify", json=rider_proof, headers=headers).json()
    rider = client.post("/api/auth/mobile/register", json={**rider_registration, "name": "Demo Rider", "role": "driver"}, headers=headers)
    assert rider.status_code == 201
    rider_headers = {**headers, "Authorization": "Bearer " + rider.json()["access_token"]}
    assert client.get("/api/drivers/me", headers=rider_headers).json()["is_online"] is False
    assert client.patch("/api/drivers/location", headers=rider_headers, json={"is_online": True}).status_code == 403

    expired = jwt.encode({"aud": ACCESS_AUDIENCE, "exp": datetime.now(timezone.utc) - timedelta(seconds=1)},
                         hosted_demo_signing_key("access"), algorithm="HS256")
    assert client.get("/api/auth/options", headers={"X-GoCity-Demo-Access": expired}).status_code == 403
