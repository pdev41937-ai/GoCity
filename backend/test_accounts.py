from base64 import b64encode
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.database import SessionLocal
from backend.main import app
from backend.models import PrivateFile, User

client = TestClient(app)


def phone():
    return str(9000000000 + uuid4().int % 999999999)


def account(role="user"):
    number = phone()
    response = client.post("/api/auth/register", json={"name": "Test account", "phone": number, "role": role, "password": "GoCity123"})
    assert response.status_code == 200
    return number, response.json()["user"]["id"], {"Authorization": "Bearer " + response.json()["access_token"]}


def test_phone_change_revokes_all_sessions():
    original, _, headers = account()
    other = client.post("/api/auth/login", json={"phone": original, "password": "GoCity123"}).json()["access_token"]
    assert sorted(row["current"] for row in client.get("/api/auth/sessions", headers=headers).json()) == [False, True]
    updated = phone()
    request = client.post("/api/auth/phone/request", json={"phone": updated}, headers=headers)
    assert request.status_code == 200
    code = request.json()["simulated_otp"]
    change = client.post("/api/auth/phone/verify", json={"phone": updated, "otp": code}, headers=headers)
    assert change.status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + other}).status_code == 401
    assert client.post("/api/auth/login", json={"phone": original, "password": "GoCity123"}).status_code == 401
    updated_login = client.post("/api/auth/login", json={"phone": updated, "password": "GoCity123"})
    session = {"Authorization": "Bearer " + updated_login.json()["access_token"]}
    assert client.post("/api/auth/logout", headers=session).status_code == 200
    assert client.get("/api/auth/me", headers=session).status_code == 401


def test_encrypted_driver_document_scope_and_support_tickets():
    _, driver_id, driver = account("driver")
    _, _, customer = account()
    admin_number, admin_id, _ = account()
    with SessionLocal() as db:
        db.get(User, admin_id).role = "admin"
        db.commit()
    token = client.post("/api/auth/login", json={"phone": admin_number, "password": "GoCity123"}).json()["access_token"]
    admin = {"Authorization": "Bearer " + token}
    sample = b"%PDF-1.7\nSynthetic QA document.\n%%EOF"
    upload = {"media_type": "application/pdf", "data": b64encode(sample).decode()}
    result = client.put("/api/drivers/documents/licence", json=upload, headers=driver)
    assert result.status_code == 200
    file_id = result.json()["id"]
    with SessionLocal() as db:
        stored = db.get(PrivateFile, file_id)
        assert stored.owner_id == driver_id and sample not in stored.content
    path = f"/api/private-files/{file_id}"
    assert client.get(path, headers=customer).status_code == 404
    response = client.get(path, headers=admin)
    assert response.content == sample and response.headers["cache-control"] == "private, no-store"
    assert client.put("/api/drivers/documents/vehicle-front", json=upload, headers=driver).status_code == 422
    result = client.post("/api/support", json={"subject": "Booking help", "message": "Please check this test booking."}, headers=customer)
    assert result.status_code == 201
    ticket = result.json()["id"]
    assert all(row["id"] != ticket for row in client.get("/api/support", headers=driver).json())
    assert client.patch(f"/api/admin/support/{ticket}", headers=driver).status_code == 403
    assert client.patch(f"/api/admin/support/{ticket}", headers=admin).json()["status"] == "resolved"
    assert client.get("/api/support", headers=customer).json()[0]["status"] == "resolved"
