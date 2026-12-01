import calendar
import hashlib
import hmac
import json
import os
from uuid import uuid4

import httpx
from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from backend.dispatch import utc_now
from backend.models import CommissionPolicy, DriverSubscription, PaymentEvent, PaymentOrder, Refund
from backend.pricing import money

PRO_PRICES = {
    "Bike Taxi": 179, "Auto Rickshaw": 249, "Mini Car": 399, "Sedan": 499,
    "SUV": 599, "Bike Courier": 199, "Small Parcel": 199,
}
PARCEL_CATEGORIES = {"Bike Courier", "Small Parcel"}


def plan_category(category):
    return "Small Parcel" if category in PARCEL_CATEGORIES else category


def basic_rate(db):
    policy = db.get(CommissionPolicy, 1)
    return policy.basic_bps if policy else 1000


def payment_mode():
    return "live" if os.getenv("APP_ENV") == "production" else "test"


def active_subscription(db, driver_id, category, now):
    return db.query(DriverSubscription).join(PaymentOrder).filter(
        DriverSubscription.driver_id == driver_id, DriverSubscription.category == plan_category(category),
        DriverSubscription.starts_at <= now, DriverSubscription.expires_at > now, DriverSubscription.revoked_at.is_(None),
        PaymentOrder.mode == payment_mode(),
    ).order_by(DriverSubscription.expires_at.desc()).first()


def commission_snapshot(db, booking, driver_id):
    now = utc_now()
    subscription = active_subscription(db, driver_id, booking.option_name, now)
    bps = 0 if subscription else basic_rate(db)
    gross = money(booking.price)
    commission = money(gross * bps / 10000)
    return {"plan": "pro" if subscription else "basic", "subscription_id": subscription.id if subscription else None,
        "rate_bps": bps, "gross_fare": float(gross), "commission": float(commission), "driver_payout": float(gross - commission)}


def term_end(start):
    year, month = start.year + (start.month == 12), start.month % 12 + 1
    return start.replace(year=year, month=month, day=min(start.day, calendar.monthrange(year, month)[1]))


def iso(value):
    return value.isoformat() + "Z" if value else None


def subscription_data(row, now):
    status = "scheduled" if now < row.starts_at else "active" if now < row.expires_at else "expired"
    return {"id": row.id, "driver_id": row.driver_id, "category": row.category,
        "starts_at": iso(row.starts_at), "expires_at": iso(row.expires_at),
        "revoked_at": iso(row.revoked_at), "status": "revoked" if row.revoked_at else status}


def gateway_config():
    mode = os.getenv("RAZORPAY_MODE")
    key = os.getenv("RAZORPAY_KEY_ID", "")
    secret = os.getenv("RAZORPAY_KEY_SECRET")
    webhook = os.getenv("RAZORPAY_WEBHOOK_SECRET")
    required_mode = payment_mode()
    if mode != required_mode or not key.startswith(f"rzp_{required_mode}_") or not secret or not webhook:
        raise HTTPException(status_code=503, detail="Online payments are unavailable")
    return mode, key, secret, webhook


def provider_request(method, path, body=None, headers=None):
    _, key, secret, _ = gateway_config()
    try:
        response = httpx.request(method, "https://api.razorpay.com/v1" + path, auth=(key, secret),
            json=body, headers=headers, timeout=8)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid gateway response")
        return data
    except (httpx.HTTPError, ValueError):
        raise HTTPException(status_code=502, detail="Payment provider could not complete the request") from None


def order_data(order, checkout=False):
    data = {"id": order.id, "owner_id": order.owner_id, "status": order.status, "amount_paise": order.amount_paise,
        "booking_reference": order.booking_reference, "category": order.category, "paid_at": iso(order.paid_at), "mode": order.mode}
    if checkout and order.status == "pending":
        data.update(key_id=gateway_config()[1], provider_order_id=order.provider_order_id)
    return data


def open_order(db, order):
    mode, _, _, _ = gateway_config()
    if order.mode != mode:
        raise HTTPException(status_code=409, detail="Payment environment has changed")
    if not order.provider_order_id and order.status == "pending":
        receipt = order.id
        try:
            result = provider_request("POST", "/orders", {"amount": order.amount_paise, "currency": "INR", "receipt": receipt})
        except HTTPException:
            # Recover an order created before a response or local commit was lost.
            result = provider_request("GET", "/orders?receipt=" + receipt)
            result = next((item for item in result.get("items", []) if item.get("receipt") == receipt), {})
        provider_id = result.get("id")
        if (not isinstance(provider_id, str) or not provider_id.startswith("order_") or
            result.get("receipt") != receipt or result.get("amount") != order.amount_paise or result.get("currency") != "INR"):
            raise HTTPException(status_code=502, detail="Payment provider returned an invalid order")
        order.provider_order_id = provider_id
    result = order_data(order, checkout=True)
    db.commit()
    return result


def queue_refund(db, order):
    refund = db.query(Refund).filter_by(order_id=order.id).first()
    if not refund:
        refund = Refund(id=uuid4().hex, order_id=order.id, status="requested")
        db.add(refund)
    return refund


def refund_data(refund, order):
    return {"id": refund.id, "order_id": order.id, "booking_reference": order.booking_reference,
        "amount_paise": order.amount_paise, "status": refund.status, "created_at": iso(refund.created_at)}


def submit_refund(db, refund, order):
    mode, _, _, _ = gateway_config()
    if order.mode != mode or not order.provider_payment_id or order.status not in {"paid", "refunded"}:
        raise HTTPException(status_code=409, detail="This payment cannot be refunded")
    if not refund.provider_refund_id and refund.status == "requested":
        result = provider_request("POST", f"/payments/{order.provider_payment_id}/refund",
            {"amount": order.amount_paise, "receipt": refund.id}, {"X-Refund-Idempotency": refund.id})
        refund_id = result.get("id")
        if (not isinstance(refund_id, str) or not refund_id.startswith("rfnd_") or
            result.get("amount") != order.amount_paise or result.get("payment_id") != order.provider_payment_id):
            raise HTTPException(status_code=502, detail="Payment provider returned an invalid refund")
        refund.provider_refund_id = refund_id
        apply_refund_status(refund, order, result.get("status"))
    result = refund_data(refund, order)
    db.commit()
    return result


def apply_refund_status(refund, order, status):
    if refund.status == "processed":
        return
    refund.status = {"processed": "processed", "failed": "failed"}.get(status, "submitted")
    if refund.status == "processed":
        order.status = "refunded"


def process_webhook(db, raw, signature, event_id):
    mode, _, _, secret = gateway_config()
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not signature or not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")
    if not event_id or len(event_id) > 120:
        raise HTTPException(status_code=422, detail="Missing or invalid payment event ID")
    try:
        payload = json.loads(raw)
        event = payload["event"]
    except (ValueError, TypeError, KeyError):
        raise HTTPException(status_code=422, detail="Invalid webhook payload") from None
    if event not in {"payment.captured", "refund.processed", "refund.failed"}:
        return
    kind = "payment" if event == "payment.captured" else "refund"
    try:
        entity = payload["payload"][kind]["entity"]
        search = {("provider_order_id" if kind == "payment" else "provider_payment_id"):
            entity["order_id" if kind == "payment" else "payment_id"]}
        payment_id, amount, currency = entity["id"], entity["amount"], entity["currency"]
        if not all(isinstance(value, str) and value for value in (*search.values(), payment_id)):
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise HTTPException(status_code=422, detail="Invalid webhook entity") from None
    order = db.query(PaymentOrder).filter_by(mode=mode, **search).first()
    if not order:
        return
    from backend.models import Booking, DriverProfile
    # Match the lock order used by cancellation, checkout and booking acceptance.
    if order.booking_reference:
        booking = db.query(Booking).filter_by(reference=order.booking_reference).with_for_update().first()
    else:
        db.query(DriverProfile).filter_by(user_id=order.owner_id).with_for_update().first()
        booking = None
    order = db.query(PaymentOrder).filter_by(id=order.id).with_for_update().populate_existing().one()
    if db.get(PaymentEvent, event_id):
        return
    if currency != "INR" or type(amount) is not int or amount != order.amount_paise:
        raise HTTPException(status_code=422, detail="Payment amount or currency does not match the order")
    if kind == "payment":
        now = utc_now()
        changed = db.execute(update(PaymentOrder).where(PaymentOrder.id == order.id, PaymentOrder.status == "pending")
            .values(status="paid", paid_at=now, provider_payment_id=payment_id, pending_scope=None))
        if changed.rowcount != 1:
            db.refresh(order)
            if order.provider_payment_id != payment_id:
                raise HTTPException(status_code=409, detail="Unexpected second capture for the order")
        elif order.category:
            last = db.query(DriverSubscription).join(PaymentOrder).filter(
                DriverSubscription.driver_id == order.owner_id, DriverSubscription.category == order.category,
                DriverSubscription.revoked_at.is_(None), PaymentOrder.mode == mode,
            ).order_by(DriverSubscription.expires_at.desc()).first()
            start = max(now, last.expires_at) if last else now
            db.add(DriverSubscription(driver_id=order.owner_id, category=order.category,
                payment_order_id=order.id, starts_at=start, expires_at=term_end(start)))
        elif booking and booking.status == "cancelled":
            queue_refund(db, order)
    else:
        refund = db.query(Refund).filter_by(order_id=order.id).with_for_update().first()
        if not refund or refund.provider_refund_id != payment_id:
            raise HTTPException(status_code=409, detail="Refund has not been reconciled")
        apply_refund_status(refund, order, event.split(".")[1])
    db.add(PaymentEvent(id=event_id, event=event))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if not db.get(PaymentEvent, event_id):
            raise
