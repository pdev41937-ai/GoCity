import os
from base64 import b64decode, urlsafe_b64encode
from binascii import Error
from hashlib import sha256

from cryptography.fernet import Fernet
from fastapi import HTTPException

from backend.models import PrivateFile
from backend.security import SECRET_KEY

DRIVER_FILES = {
    "pan", "identity", "licence", "registration", "insurance", "puc", "permit", "vehicle-front", "vehicle-rear",
}
PHOTO_SIGNATURES = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n"}


def cipher():
    key = os.getenv("DOCUMENT_ENCRYPTION_KEY")
    if not key:
        if os.getenv("APP_ENV") == "production":
            raise HTTPException(status_code=503, detail="Private file storage is unavailable")
        key = urlsafe_b64encode(sha256((SECRET_KEY + ":gocity-files").encode()).digest())
    try:
        return Fernet(key)
    except (TypeError, ValueError):
        raise HTTPException(status_code=503, detail="Private file storage is unavailable")


def save_file(db, owner_id, kind, upload, booking_reference=None, photo=False):
    signatures = PHOTO_SIGNATURES if photo else PHOTO_SIGNATURES | {"application/pdf": b"%PDF-"}
    expected = signatures.get(upload.media_type)
    try:
        data = b64decode(upload.data, validate=True)
    except (Error, ValueError):
        raise HTTPException(status_code=422, detail="Invalid file contents")
    if not expected or not data.startswith(expected) or len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="Choose a supported file under 5 MB")
    row = db.query(PrivateFile).filter_by(owner_id=owner_id, kind=kind).first()
    if row is None:
        row = PrivateFile(owner_id=owner_id, kind=kind, booking_reference=booking_reference)
        db.add(row)
    row.content = cipher().encrypt(data)
    row.media_type = upload.media_type
    return row
