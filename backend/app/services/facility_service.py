"""
Facility, Resource, OperatingHours, and BlackoutDate domain services.
Adheres to RESERVA v2.11 Section 7 and 10.
"""
import logging
import re
import secrets
import uuid
from typing import List, Optional, Tuple
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.exceptions import (
    ConflictException,
    EntityNotFoundException,
)
from app.models.blackout_date import BlackoutDate
from app.models.facility import Facility
from app.models.operating_hours import OperatingHours
from app.models.resource import Resource
from app.schemas.blackout_date import BlackoutDateCreate
from app.schemas.facility import FacilityCreate, FacilityUpdate
from app.schemas.operating_hours import OperatingHoursUpdate
from app.schemas.resource import ResourceCreate, ResourceUpdate

logger = logging.getLogger(__name__)
MAX_SLUG_ATTEMPTS: int = 3


def generate_facility_slug(name: str) -> str:
    """Derives a URL-safe slug with a cryptographically random 6-character hex suffix."""
    clean_name = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not clean_name:
        clean_name = "facility"
    random_suffix = secrets.token_hex(3)
    return f"{clean_name[:200]}-{random_suffix}"


async def create_facility(
    db: AsyncSession,
    owner_id: uuid.UUID,
    data: FacilityCreate,
) -> Facility:
    """
    Creates a facility with automatic 3-attempt collision resolution.
    Strictly establishes the SAVEPOINT before adding or flushing the facility.
    Guarantees outer transaction health and propagates unrelated errors immediately.
    """
    if db.new or db.dirty or db.deleted:
        await db.flush()

    for attempt in range(1, MAX_SLUG_ATTEMPTS + 1):
        slug = generate_facility_slug(data.name)

        try:
            async with db.begin_nested():
                facility = Facility(
                    owner_id=owner_id,
                    slug=slug,
                    **data.model_dump(),
                )
                db.add(facility)
                await db.flush()

            await db.commit()
            await db.refresh(facility)
            logger.info("Facility '%s' created with slug '%s' on attempt %d.", data.name, slug, attempt)
            return facility

        except IntegrityError as exc:
            if "facility" in locals() and facility in db:
                db.expunge(facility)

            orig_error = getattr(exc, "orig", None)
            asyncpg_err = getattr(orig_error, "__cause__", orig_error)
            constraint_name = getattr(asyncpg_err, "constraint_name", None) or getattr(orig_error, "constraint_name", None)
            sqlstate = getattr(asyncpg_err, "sqlstate", None) or getattr(orig_error, "sqlstate", None)

            is_slug_collision = (
                sqlstate == "23505"
                and constraint_name == "idx_facilities_slug_per_owner"
            )

            if is_slug_collision:
                logger.warning(
                    "Slug collision on '%s' (attempt %d/%d). Retrying with fresh random suffix.",
                    slug, attempt, MAX_SLUG_ATTEMPTS
                )
                if attempt < MAX_SLUG_ATTEMPTS:
                    continue

                raise ConflictException(
                    "Unable to generate a unique facility slug after 3 attempts. Please choose a different name."
                )

            raise


async def list_facilities(
    db: AsyncSession,
    sport: Optional[str] = None,
    city: Optional[str] = None,
    page: int = 1,
    limit: int = 20,
) -> Tuple[List[Facility], int]:
    """Lists active facilities with optional sport category and city filters."""
    query = select(Facility).where(Facility.is_active == True)  # noqa: E712
    count_query = select(func.count(Facility.id)).where(Facility.is_active == True)  # noqa: E712

    if sport:
        clean_sport = sport.strip().lower()
        query = query.where(Facility.sport_categories.any(clean_sport))
        count_query = count_query.where(Facility.sport_categories.any(clean_sport))

    if city:
        city_pattern = f"%{city.strip().lower()}%"
        query = query.where(func.lower(Facility.city).like(city_pattern))
        count_query = count_query.where(func.lower(Facility.city).like(city_pattern))

    total = (await db.execute(count_query)).scalar_one()

    offset = (page - 1) * limit
    query = query.order_by(Facility.created_at.desc()).offset(offset).limit(limit)
    items = list((await db.execute(query)).scalars().all())

    return items, total


async def list_owner_facilities(
    db: AsyncSession,
    owner_id: uuid.UUID,
    is_active: Optional[bool] = None,
    page: int = 1,
    limit: int = 20,
) -> Tuple[List[Facility], int]:
    """Lists all facilities owned by a specific owner, including inactive ones."""
    query = select(Facility).where(Facility.owner_id == owner_id)
    count_query = select(func.count(Facility.id)).where(Facility.owner_id == owner_id)

    if is_active is not None:
        query = query.where(Facility.is_active == is_active)
        count_query = count_query.where(Facility.is_active == is_active)

    total = (await db.execute(count_query)).scalar_one()

    offset = (page - 1) * limit
    query = query.order_by(Facility.created_at.desc()).offset(offset).limit(limit)
    items = list((await db.execute(query)).scalars().all())

    return items, total


async def get_facility(db: AsyncSession, facility_id: uuid.UUID) -> Facility:
    """Fetches an active facility by its ID, raising 404 if not found or inactive."""
    stmt = select(Facility).where(Facility.id == facility_id, Facility.is_active == True)  # noqa: E712
    facility = (await db.execute(stmt)).scalar_one_or_none()
    if not facility:
        raise EntityNotFoundException("Facility", facility_id)
    return facility


async def update_facility(
    db: AsyncSession,
    facility: Facility,
    data: FacilityUpdate,
) -> Facility:
    """
    Applies partial updates to a facility.
    Deactivating via PATCH cascades to child resources; reactivating does not auto-reactivate children.
    """
    update_data = data.model_dump(exclude_unset=True)
    deactivating = update_data.get("is_active") is False

    for field, val in update_data.items():
        setattr(facility, field, val)

    if deactivating:
        await db.execute(
            update(Resource)
            .where(Resource.facility_id == facility.id)
            .values(is_active=False)
        )

    await db.commit()
    await db.refresh(facility)
    return facility


async def reactivate_facility(db: AsyncSession, facility: Facility) -> Facility:
    """Reactivates a deactivated facility without automatically reactivating child resources."""
    facility.is_active = True
    await db.commit()
    await db.refresh(facility)
    return facility


async def soft_delete_facility(db: AsyncSession, facility: Facility) -> None:
    """Soft-deletes a facility and cascades deactivation to its child resources."""
    facility.is_active = False

    # Atomically deactivate all child resources
    await db.execute(
        update(Resource)
        .where(Resource.facility_id == facility.id)
        .values(is_active=False)
    )

    await db.commit()


# ==============================================================================
# Resource Service Functions
# ==============================================================================

async def create_resource(
    db: AsyncSession,
    facility: Facility,
    data: ResourceCreate,
) -> Resource:
    """Creates a new bookable resource under a facility."""
    resource = Resource(
        facility_id=facility.id,
        **data.model_dump(),
    )
    db.add(resource)
    await db.commit()
    await db.refresh(resource)
    return resource


async def list_resources(
    db: AsyncSession,
    facility_id: uuid.UUID,
) -> List[Resource]:
    """Lists all active resources belonging to an active facility."""
    # Ensure parent facility exists and is active
    await get_facility(db, facility_id)

    stmt = (
        select(Resource)
        .where(Resource.facility_id == facility_id, Resource.is_active == True)  # noqa: E712
        .order_by(Resource.name.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def list_resources_for_owner(
    db: AsyncSession,
    facility_id: uuid.UUID,
    is_active: Optional[bool] = None,
) -> List[Resource]:
    """Lists resources under an owned facility, including inactive resources by default."""
    stmt = select(Resource).where(Resource.facility_id == facility_id)
    if is_active is not None:
        stmt = stmt.where(Resource.is_active == is_active)
    stmt = stmt.order_by(Resource.name.asc())
    return list((await db.execute(stmt)).scalars().all())


async def get_resource(
    db: AsyncSession,
    facility_id: uuid.UUID,
    resource_id: uuid.UUID,
    *,
    include_inactive: bool = False,
) -> Resource:
    """Fetches a specific resource under a facility."""
    stmt = select(Resource).where(
        Resource.id == resource_id,
        Resource.facility_id == facility_id,
    )
    if not include_inactive:
        stmt = stmt.where(Resource.is_active == True)  # noqa: E712

    resource = (await db.execute(stmt)).scalar_one_or_none()
    if not resource:
        raise EntityNotFoundException("Resource", resource_id)
    return resource


async def update_resource(
    db: AsyncSession,
    resource: Resource,
    data: ResourceUpdate,
) -> Resource:
    """Updates a resource."""
    update_data = data.model_dump(exclude_unset=True)
    for field, val in update_data.items():
        setattr(resource, field, val)

    await db.commit()
    await db.refresh(resource)
    return resource


async def reactivate_resource(
    db: AsyncSession,
    resource: Resource,
) -> Resource:
    """Reactivates a deactivated resource by setting is_active = True."""
    resource.is_active = True
    await db.commit()
    await db.refresh(resource)
    return resource


async def soft_delete_resource(
    db: AsyncSession,
    resource: Resource,
) -> None:
    """Soft-deletes a resource by setting is_active = False."""
    resource.is_active = False
    await db.commit()


# ==============================================================================
# Operating Hours Service Functions
# ==============================================================================

async def get_operating_hours_for_owner(
    db: AsyncSession,
    facility_id: uuid.UUID,
) -> List[OperatingHours]:
    """Fetches the 7-day operating schedule for an owned facility regardless of active status."""
    stmt = (
        select(OperatingHours)
        .where(OperatingHours.facility_id == facility_id)
        .order_by(OperatingHours.day_of_week.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def get_operating_hours(
    db: AsyncSession,
    facility_id: uuid.UUID,
) -> List[OperatingHours]:
    """Fetches the 7-day operating schedule for an active facility."""
    await get_facility(db, facility_id)
    return await get_operating_hours_for_owner(db, facility_id)


async def set_operating_hours(
    db: AsyncSession,
    facility_id: uuid.UUID,
    data: OperatingHoursUpdate,
) -> List[OperatingHours]:
    """
    Atomically replaces the full 7-day weekly schedule for a facility.
    """
    # Delete existing rows
    await db.execute(
        delete(OperatingHours).where(OperatingHours.facility_id == facility_id)
    )

    # Insert all 7 validated rows
    new_entries = [
        OperatingHours(facility_id=facility_id, **entry.model_dump())
        for entry in data.hours
    ]
    db.add_all(new_entries)
    await db.commit()

    return await get_operating_hours_for_owner(db, facility_id)


# ==============================================================================
# Blackout Dates Service Functions
# ==============================================================================

async def list_blackout_dates_for_owner(
    db: AsyncSession,
    facility_id: uuid.UUID,
) -> List[BlackoutDate]:
    """Lists blackout dates for an owned facility regardless of active status."""
    stmt = (
        select(BlackoutDate)
        .where(BlackoutDate.facility_id == facility_id)
        .order_by(BlackoutDate.date.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def list_blackout_dates(
    db: AsyncSession,
    facility_id: uuid.UUID,
) -> List[BlackoutDate]:
    """Lists blackout dates for an active facility."""
    await get_facility(db, facility_id)
    return await list_blackout_dates_for_owner(db, facility_id)


async def create_blackout_date(
    db: AsyncSession,
    facility_id: uuid.UUID,
    data: BlackoutDateCreate,
) -> BlackoutDate:
    """Adds a blackout date for a facility, rejecting duplicate dates with 409 Conflict."""
    blackout = BlackoutDate(
        facility_id=facility_id,
        **data.model_dump(),
    )
    db.add(blackout)
    try:
        await db.commit()
        await db.refresh(blackout)
        return blackout
    except IntegrityError as exc:
        await db.rollback()
        orig = getattr(exc, "orig", None)
        constraint = getattr(orig, "constraint_name", None)
        sqlstate = getattr(orig, "sqlstate", None)
        if constraint == "idx_blackout_dates_facility_date" or sqlstate == "23505":
            raise ConflictException(f"Blackout date '{data.date}' already exists for this facility.")
        raise


async def delete_blackout_date(
    db: AsyncSession,
    facility_id: uuid.UUID,
    blackout_id: uuid.UUID,
) -> None:
    """Removes a blackout date record."""
    stmt = select(BlackoutDate).where(
        BlackoutDate.id == blackout_id,
        BlackoutDate.facility_id == facility_id,
    )
    blackout = (await db.execute(stmt)).scalar_one_or_none()
    if not blackout:
        raise EntityNotFoundException("BlackoutDate", blackout_id)

    await db.delete(blackout)
    await db.commit()
