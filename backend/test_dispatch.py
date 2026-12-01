"""Dispatch tests run on SQLite by default and can also run on a test PostgreSQL database."""
from concurrent.futures import ThreadPoolExecutor
from base64 import b64encode
from datetime import datetime, timedelta, timezone
from os import getenv
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base, get_db
from backend.main import app
from backend.models import DriverProfile, Fare, User
from backend.security import ALGORITHM, SECRET_KEY, create_token, hash_password


def test_atomic_dispatch_and_booking_transitions(tmp_path, monkeypatch):
    postgres = getenv("GOCITY_TEST_POSTGRES_URL")
    url = postgres.replace("postgresql://", "postgresql+psycopg://") if postgres else f"sqlite:///{tmp_path / 'dispatch.db'}"
    engine = create_engine(url)
    namespace = "gocity_test_" + uuid4().hex
    if postgres:
        from sqlalchemy.schema import CreateSchema, DropSchema
        with engine.begin() as connection:
            connection.execute(CreateSchema(namespace))
        engine = engine.execution_options(schema_translate_map={None: namespace})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)

    def connect():
        with session() as db:
            yield db

    def headers(user_id):
        return {"Authorization": "Bearer " + create_token(user_id)}

    with session() as db:
        people = [User(name=role.title(), phone=str(number), role=role, password_hash=hash_password("GoCity123"))
                  for role, number in [("user", 9999990001), ("driver", 9999990002), ("driver", 9999990003)]]
        db.add_all(people)
        db.flush()
        rider, first, second = [account.id for account in people]
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add_all([DriverProfile(user_id=driver, role="ride", city="Ahmedabad", vehicle_category="Sedan",
            document_status="approved", is_online=True, latitude=23.0225, longitude=72.5714, location_updated_at=now)
            for driver in (first, second)])
        db.add(Fare(category="Sedan", base_fare=55, per_km=16))
        db.add(Fare(category="Bike Courier", base_fare=30, per_km=9))
        db.commit()

    route = {"pickup": "Ellis Bridge", "dropoff": "Manek Chowk", "distance_km": 2.5,
             "pickup_coordinates": [72.5714, 23.0225], "dropoff_coordinates": [72.5871, 23.0290]}
    route_token = jwt.encode({"kind": "route", "route": route, "exp": datetime.now(timezone.utc) + timedelta(minutes=10)}, SECRET_KEY, algorithm=ALGORITHM)
    booking_payload = {"service": "ride", "option_name": "Sedan", "pickup": route["pickup"],
                       "dropoff": route["dropoff"], "price": 95, "route_token": route_token}
    monkeypatch.setitem(app.dependency_overrides, get_db, connect)
    try:
        with TestClient(app) as client:
            forged = client.post("/api/bookings", json=booking_payload | {"price": 1}, headers=headers(rider))
            assert forged.status_code == 409
            create = client.post("/api/bookings", json=booking_payload, headers=headers(rider))
            assert create.status_code == 200
            ref = create.json()["id"]
            second_ref = client.post("/api/bookings", json=booking_payload, headers=headers(rider)).json()["id"]
            assert client.get("/api/drivers/me", headers=headers(first)).json()["offers"]
            race = Barrier(2, timeout=10)

            def accept(driver):
                race.wait()
                return client.post(f"/api/bookings/{ref}/accept", headers=headers(driver))

            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(accept, (first, second)))

            assert sorted(response.status_code for response in responses) == [200, 409]
            winner = (first, second)[next(i for i, response in enumerate(responses) if response.status_code == 200)]
            assert client.post(f"/api/bookings/{ref}/accept", headers=headers(winner)).status_code == 200
            assert client.post(f"/api/bookings/{second_ref}/accept", headers=headers(winner)).status_code == 409

            assert client.post(f"/api/bookings/{ref}/complete", headers=headers(winner)).status_code == 409
            assert client.post(f"/api/bookings/{ref}/arriving", headers=headers(winner)).status_code == 200
            assert client.post(f"/api/bookings/{ref}/arrived", headers=headers(winner)).status_code == 200
            rider_trip = next(row for row in client.get("/api/bookings", headers=headers(rider)).json() if row["id"] == ref)
            assert client.post(f"/api/bookings/{ref}/verify-start", headers=headers(winner), json={"otp": rider_trip["ride_start_otp"]}).status_code == 200
            assert client.patch(f"/api/bookings/{ref}/cancel", headers=headers(rider)).status_code == 409
            assert client.post(f"/api/bookings/{ref}/complete", headers=headers(winner)).json()["status"] == "completed"
            link = client.post(f"/api/bookings/{second_ref}/share", headers=headers(rider)).json()["token"]
            shared = client.get(f"/api/shared/{link}").json()
            assert set(shared) == {"service", "option", "status", "scheduled_at"}
            assert client.patch(f"/api/bookings/{second_ref}/cancel", headers=headers(rider)).json()["status"] == "cancelled"
            assert client.post(f"/api/bookings/{second_ref}/accept", headers=headers(winner)).status_code == 409
            with session() as db:
                profile = db.query(DriverProfile).filter_by(user_id=winner).one()
                profile.role = "delivery"
                profile.vehicle_category = "Bike Courier"
                db.commit()
            photo = {"media_type": "image/png", "data": b64encode(b"\x89PNG\r\n\x1a\nQA sample").decode()}
            delivery_payload = booking_payload | {"service": "delivery", "option_name": "Bike Courier", "price": 52.5,
                "sender_name": "QA Sender", "sender_phone": "9999999001", "recipient_name": "QA Recipient",
                "recipient_phone": "9999999002", "package_type": "Parcel", "weight_kg": 2,
                "length_cm": 12, "width_cm": 12, "height_cm": 12, "package_photo": photo}
            delivery = client.post("/api/bookings", json=delivery_payload, headers=headers(rider))
            assert delivery.status_code == 200
            delivery_url = "/api/bookings/" + delivery.json()["id"]
            for stage in ("accept", "arriving", "arrived"):
                assert client.post(f"{delivery_url}/{stage}", headers=headers(winner)).status_code == 200
            detail = client.get("/api/bookings", headers=headers(rider)).json()[0]
            assert client.post(f"{delivery_url}/verify-start", headers=headers(winner), json={"otp": detail["ride_start_otp"]}).json()["status"] == "package_picked_up"
            assert client.post(f"{delivery_url}/out-for-delivery", headers=headers(winner)).json()["status"] == "out_for_delivery"
            rider_delivery = client.get("/api/bookings", headers=headers(rider)).json()[0]
            assert client.post(f"{delivery_url}/complete", headers=headers(winner), json={"otp": rider_delivery["delivery_otp"]}).status_code == 422
            assert client.post(f"{delivery_url}/complete", headers=headers(winner), json={"otp": rider_delivery["delivery_otp"], "proof_photo": photo}).json()["status"] == "delivered"
    finally:
        if postgres:
            with engine.begin() as connection:
                connection.execute(DropSchema(namespace, cascade=True))
        engine.dispose()
