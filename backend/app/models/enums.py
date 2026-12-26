from enum import Enum


class UserRole(str, Enum):
    CUSTOMER = "customer"
    OWNER = "owner"
    ADMIN = "admin"


class BookingStatus(str, Enum):
    PENDING_HOLD = "pending_hold"
    PENDING_PAYMENT = "pending_payment"
    CONFIRMED = "confirmed"
    EXPIRED = "expired"
    PAYMENT_FAILED = "payment_failed"
    CANCELLED = "cancelled"


class IdempotencyStatus(str, Enum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class PaymentStatus(str, Enum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    DISPUTED = "disputed"
    REFUND_REQUIRED = "refund_required"
    REFUNDED = "refunded"


class WebhookEventStatus(str, Enum):
    RECEIVED = "received"
    CLAIMED = "claimed"
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED_RETRYABLE = "failed_retryable"
    UNRESOLVED = "unresolved"
    DEAD_LETTER = "dead_letter"
    INVALID_PAYLOAD = "invalid_payload"

