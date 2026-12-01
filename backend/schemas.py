from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, EmailStr, Field


class OTPRequest(BaseModel):
    phone: str = Field(min_length=10, max_length=16)
    purpose: str = "login"


class OTPVerify(BaseModel):
    phone: str
    otp: str = Field(min_length=4, max_length=6)
    purpose: str = "login"


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    phone: str = Field(min_length=10, max_length=16)
    password: str = Field(min_length=8, max_length=128)
    role: str = "user"


class LoginRequest(BaseModel):
    phone: str
    password: str


class EmailOTPRequest(BaseModel):
    email: EmailStr = Field(max_length=254)
    purpose: Literal["register", "login", "reset"]


class EmailOTPProof(BaseModel):
    email: EmailStr = Field(max_length=254)
    challenge_id: UUID
    otp: str = Field(pattern=r"^[0-9]{6}$")


class EmailRegisterRequest(RegisterRequest, EmailOTPProof):
    pass


class EmailPasswordResetRequest(EmailOTPProof):
    new_password: str = Field(min_length=8, max_length=128)


class EmailEnrollmentRequest(BaseModel):
    email: EmailStr = Field(max_length=254)
    current_password: str = Field(min_length=1, max_length=128)


class EmailEnrollmentProof(EmailOTPProof):
    current_password: str = Field(min_length=1, max_length=128)


class BookingRequest(BaseModel):
    service: str
    option_name: str = Field(min_length=2, max_length=50)
    pickup: str = Field(min_length=3, max_length=255)
    dropoff: str = Field(min_length=3, max_length=255)
    payment_method: str = "cash"
    price: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    pricing_version: str | None = Field(default=None, max_length=36)
    recipient_name: str | None = None
    recipient_phone: str | None = None
    notes: str | None = Field(default=None, max_length=1000)
    route_token: str | None = Field(default=None, max_length=300000)
    scheduled_at: datetime | None = None
    sender_name: str | None = Field(default=None, max_length=100)
    sender_phone: str | None = Field(default=None, pattern=r"^\d{10}$")
    package_type: str | None = Field(default=None, max_length=50)
    weight_kg: float | None = Field(default=None, gt=0, le=12000)
    length_cm: float | None = Field(default=None, gt=0, le=1200)
    width_cm: float | None = Field(default=None, gt=0, le=1200)
    height_cm: float | None = Field(default=None, gt=0, le=1200)
    package_photo: "FileUpload | None" = None


class BookingCode(BaseModel):
    otp: str = Field(pattern=r"^\d{4}$")
    proof_photo: "FileUpload | None" = None


class FileUpload(BaseModel):
    media_type: str = Field(max_length=40)
    data: str = Field(min_length=8, max_length=6990508)


class SupportRequest(BaseModel):
    subject: str = Field(min_length=3, max_length=120)
    message: str = Field(min_length=5, max_length=2000)


class DriverRequest(BaseModel):
    city: str = Field(min_length=2)
    role: str
    licence_number: str | None = None


class FareRequest(BaseModel):
    category: str
    base_fare: float = Field(ge=0.01, le=100000, allow_inf_nan=False)
    per_km: float = Field(ge=0, le=100000, allow_inf_nan=False)
    included_km: float | None = Field(default=None, ge=0, le=100000, allow_inf_nan=False)


class FareQuoteRequest(BaseModel):
    service: str
    route_token: str = Field(max_length=300000)


class SubscriptionRevokeRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=250)


class PasswordResetRequest(BaseModel):
    phone: str
    otp: str = Field(min_length=4, max_length=6)
    new_password: str = Field(min_length=8, max_length=128)


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    phone: str | None = Field(default=None, min_length=10, max_length=16)
    language: str | None = None
    photo_url: str | None = None


class DriverOnboardingRequest(BaseModel):
    city: str = Field(min_length=2)
    role: str
    licence_number: str
    vehicle_category: str
    vehicle_number: str
    rc_number: str
    insurance_number: str
    pan_number: str | None = None
    aadhaar_last4: str | None = Field(default=None, pattern=r"^\d{4}$")


class DriverLocationRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    is_online: bool | None = None


class RatingRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    feedback: str | None = Field(default=None, max_length=1000)
