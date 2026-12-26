"""
RESERVA Payment Domain Exceptions and RFC 9457 Problem Details
"""
from typing import Any, Dict, Optional
import uuid
from app.core.exceptions import ReservaException


class HMACSignatureVerificationError(ReservaException):
    def __init__(self, message: str = "Invalid webhook HMAC signature or malformed signature header."):
        super().__init__(
            message=message,
            status_code=400,
            error_type="https://reserva.internal/errors/invalid-signature",
            title="Invalid Webhook Signature",
        )


class InvalidPaymentStateTransitionException(ReservaException):
    def __init__(self, current_status: str, requested_status: str, payment_id: Optional[uuid.UUID] = None):
        super().__init__(
            message=f"Cannot transition payment from '{current_status}' to '{requested_status}'.",
            status_code=409,
            error_type="https://reserva.internal/errors/invalid-payment-state-transition",
            title="Invalid Payment State Transition",
            details={
                "current_status": current_status,
                "requested_status": requested_status,
                "payment_id": str(payment_id) if payment_id else None,
            },
        )


class FinancialMismatchError(ReservaException):
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            status_code=422,
            error_type="https://reserva.internal/errors/financial-mismatch",
            title="Financial Mismatch",
            details=details,
        )


class FencedWorkerException(ReservaException):
    def __init__(self, message: str = "Worker lease token mismatch or lease expired."):
        super().__init__(
            message=message,
            status_code=409,
            error_type="https://reserva.internal/errors/fenced-worker",
            title="Worker Fencing Error",
        )


class PaymentEventMissingDependencyError(ReservaException):
    def __init__(self, message: str, target: Optional[str] = None):
        super().__init__(
            message=message,
            status_code=422,
            error_type="https://reserva.internal/errors/missing-dependency",
            title="Missing Event Dependency",
            details={"target": target} if target else None,
        )
