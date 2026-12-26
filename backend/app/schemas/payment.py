"""
Pydantic v2 Schemas for Payments and Webhook Ingestion adhering to Milestone 5 Blueprint.
"""
from datetime import datetime
from decimal import Decimal
import re
from typing import Any, Dict, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field, field_validator


class PaymentInitiateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_id: uuid.UUID


class PaymentInitiateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    payment_id: uuid.UUID
    booking_id: uuid.UUID
    amount: Decimal
    currency: str
    status: str
    idempotency_key: str


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    booking_id: uuid.UUID
    amount: Decimal
    currency: str
    status: str
    idempotency_key: str
    mock_provider_ref: Optional[str] = None
    processed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class WebhookPaymentData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_id: uuid.UUID
    booking_id: uuid.UUID
    amount: str = Field(..., pattern=r"^\d+\.\d{2}$")
    currency: str = Field(..., pattern=r"^[A-Za-z]{3}$")
    status: str = Field(..., pattern=r"^(succeeded|failed)$")
    mock_provider_ref: str = Field(..., min_length=1, max_length=255)
    failure_reason: Optional[str] = Field(default=None, max_length=500)

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_string(cls, v: object) -> str:
        if isinstance(v, (float, int)):
            raise ValueError("Amount must be represented strictly as a decimal string, not a float or integer.")
        if not isinstance(v, str):
            raise ValueError("Amount must be a decimal string.")
        if not re.fullmatch(r"^\d+\.\d{2}$", v):
            raise ValueError("Amount must be a decimal string formatted with exactly two decimal places (e.g. '125.50').")
        try:
            val_dec = Decimal(v)
        except Exception:
            raise ValueError("Amount string could not be parsed to Decimal.")
        if val_dec <= Decimal("0.00"):
            raise ValueError("Amount must be strictly positive and greater than zero.")
        return v

    @field_validator("currency")
    @classmethod
    def normalize_currency_uppercase(cls, v: str) -> str:
        return v.upper()


class WebhookPaymentPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(..., min_length=1, max_length=255)
    type: str = Field(..., min_length=1, max_length=100)
    created: int = Field(..., ge=0)
    data: WebhookPaymentData


class PaymentSimulateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_id: uuid.UUID
    action: str = Field(..., pattern=r"^(succeeded|failed)$")
    failure_reason: Optional[str] = Field(default=None, max_length=500)


class PaymentSimulateResponse(BaseModel):
    event_id: str
    event_type: str
    action: str
    signature_header: str
    ingestion_result: dict[str, Any]


class WebhookIngestResponse(BaseModel):
    status: str
    event_id: Optional[str] = None
    payment_status: Optional[str] = None
    booking_status: Optional[str] = None
    next_retry_at: Optional[str] = None
    attempts: Optional[int] = None

