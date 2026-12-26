"""
Master Router for API v1
Mounts sub-routers (health, auth, facilities, etc.)
"""
from fastapi import APIRouter
from app.api.v1.health import router as health_router
from app.api.v1.auth import router as auth_router
from app.api.v1.facilities import router as facilities_router
from app.api.v1.availability import router as availability_router
from app.api.v1.pricing_rules import router as pricing_rules_router
from app.api.v1.bookings import router as bookings_router
from app.api.v1.payments import router as payments_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.admin import router as admin_router

api_v1_router = APIRouter(prefix="/api/v1")

# Mount health probe router
api_v1_router.include_router(health_router)

# Mount authentication router
api_v1_router.include_router(auth_router)

# Mount facilities and resources router
api_v1_router.include_router(facilities_router)

# Mount availability router
api_v1_router.include_router(availability_router)

# Mount pricing rules router
api_v1_router.include_router(pricing_rules_router)

# Mount bookings router
api_v1_router.include_router(bookings_router)

# Mount payments router
api_v1_router.include_router(payments_router)

# Mount analytics router
api_v1_router.include_router(analytics_router)

# Mount platform admin governance router
api_v1_router.include_router(admin_router)


