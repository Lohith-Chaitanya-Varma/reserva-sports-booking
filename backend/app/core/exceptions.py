"""
RESERVA Domain Exceptions and RFC 9457 Problem Details Envelope
"""
from typing import Any, Dict, Optional
from fastapi import Request
from fastapi.responses import JSONResponse

class ReservaException(Exception):
    """Base domain exception for RESERVA."""
    def __init__(
        self,
        message: str,
        status_code: int = 400,
        error_type: str = "about:blank",
        title: str = "Bad Request",
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_type = error_type
        self.title = title
        self.details = details or {}

class DatabaseConnectionException(ReservaException):
    def __init__(self, message: str = "Database connection unavailable"):
        super().__init__(
            message=message,
            status_code=503,
            error_type="https://reserva.internal/errors/database-unavailable",
            title="Service Unavailable"
        )

class EntityNotFoundException(ReservaException):
    def __init__(self, entity: str, identifier: Any):
        super().__init__(
            message=f"{entity} with identifier '{identifier}' was not found.",
            status_code=404,
            error_type="https://reserva.internal/errors/not-found",
            title="Entity Not Found"
        )

class ConflictException(ReservaException):
    def __init__(self, message: str):
        super().__init__(
            message=message,
            status_code=409,
            error_type="https://reserva.internal/errors/conflict",
            title="Resource Conflict"
        )

class ForbiddenException(ReservaException):
    def __init__(self, message: str = "You do not have permission to perform this action."):
        super().__init__(
            message=message,
            status_code=403,
            error_type="https://reserva.internal/errors/forbidden",
            title="Forbidden"
        )

class ValidationException(ReservaException):
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            status_code=422,
            error_type="https://reserva.internal/errors/unprocessable-entity",
            title="Unprocessable Entity",
            details=details
        )

class BookingConflictException(ReservaException):
    def __init__(self, message: str = "This time slot is no longer available."):
        super().__init__(
            message=message,
            status_code=409,
            error_type="https://reserva.internal/errors/booking-conflict",
            title="Booking Conflict"
        )

class IdempotencyConflictException(ReservaException):
    def __init__(self, message: str = "Idempotency key already used with different request parameters."):
        super().__init__(
            message=message,
            status_code=422,
            error_type="https://reserva.internal/errors/idempotency-conflict",
            title="Idempotency Conflict"
        )

class InvalidStateTransitionException(ReservaException):
    def __init__(self, current_status: str, requested_status: str):
        super().__init__(
            message=f"Cannot transition booking from '{current_status}' to '{requested_status}'.",
            status_code=409,
            error_type="https://reserva.internal/errors/invalid-state-transition",
            title="Invalid State Transition",
            details={"current_status": current_status, "requested_status": requested_status}
        )


async def reserva_exception_handler(request: Request, exc: ReservaException) -> JSONResponse:
    """Format domain exceptions according to RFC 9457 Problem Details for HTTP APIs."""
    problem_details = {
        "type": exc.error_type,
        "title": exc.title,
        "status": exc.status_code,
        "detail": exc.message,
        "instance": str(request.url),
    }
    if exc.details:
        problem_details["invalid_params"] = exc.details
    return JSONResponse(status_code=exc.status_code, content=problem_details)

