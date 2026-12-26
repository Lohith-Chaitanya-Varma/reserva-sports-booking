"""
Live PostgreSQL Integration Tests for Analytics Endpoints (M5 Phase 4 Plan v2.3).
Covers:
- GET /api/v1/analytics/facility/{id}/overview
- GET /api/v1/analytics/facility/{id}/trends
- GET /api/v1/analytics/admin/overview
"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import logging
from typing import AsyncGenerator, Dict, List, Optional, Tuple
import uuid
from zoneinfo import ZoneInfo

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.db.session import async_session_factory
from app.main import app
from app.models.blackout_date import BlackoutDate
from app.models.booking import Booking
from app.models.enums import BookingStatus, PaymentStatus, UserRole, WebhookEventStatus
from app.models.facility import Facility
from app.models.operating_hours import OperatingHours
from app.models.payment import Payment, PaymentEvent
from app.models.resource import Resource
from app.models.user import User
from app.services import analytics_service


@pytest.fixture(autouse=True)
async def cleanup_db_engine():
    yield
    from app.db.session import engine

    await engine.dispose()


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def _create_user(db: AsyncSession, role: UserRole, *, is_active: bool = True) -> Dict:
    uid = uuid.uuid4()
    suffix = uid.hex[:8]
    user = User(
        id=uid,
        email=f"an_{role.value}_{suffix}@reserva-test.internal",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name=f"Analytics {role.value.title()} {suffix}",
        role=role,
        is_active=is_active,
    )
    db.add(user)
    await db.commit()
    token = create_access_token(user_id=uid, email=user.email, role=role.value)
    return {
        "id": uid,
        "email": user.email,
        "role": role,
        "headers": {"Authorization": f"Bearer {token}"},
    }


async def _cleanup_entities(
    db: AsyncSession,
    *,
    facility_ids: List[uuid.UUID],
    user_ids: List[uuid.UUID],
) -> None:
    if facility_ids:
        await db.execute(
            text(
                "DELETE FROM payment_events WHERE payment_id IN ("
                "  SELECT p.id FROM payments p "
                "  JOIN bookings b ON p.booking_id = b.id "
                "  JOIN resources r ON b.resource_id = r.id "
                "  WHERE r.facility_id = ANY(:fids)"
                ")"
            ),
            {"fids": facility_ids},
        )
        await db.execute(
            text(
                "DELETE FROM payments WHERE booking_id IN ("
                "  SELECT b.id FROM bookings b JOIN resources r ON b.resource_id = r.id "
                "  WHERE r.facility_id = ANY(:fids)"
                ")"
            ),
            {"fids": facility_ids},
        )
        await db.execute(
            text(
                "DELETE FROM idempotency_registry WHERE customer_id = ANY(:uids)"
            ),
            {"uids": user_ids},
        )
        await db.execute(
            text(
                "DELETE FROM bookings WHERE resource_id IN ("
                "  SELECT id FROM resources WHERE facility_id = ANY(:fids)"
                ")"
            ),
            {"fids": facility_ids},
        )
        await db.execute(
            text(
                "DELETE FROM pricing_rules WHERE resource_id IN ("
                "  SELECT id FROM resources WHERE facility_id = ANY(:fids)"
                ")"
            ),
            {"fids": facility_ids},
        )
        await db.execute(
            text("DELETE FROM resources WHERE facility_id = ANY(:fids)"),
            {"fids": facility_ids},
        )
        await db.execute(
            text("DELETE FROM operating_hours WHERE facility_id = ANY(:fids)"),
            {"fids": facility_ids},
        )
        await db.execute(
            text("DELETE FROM blackout_dates WHERE facility_id = ANY(:fids)"),
            {"fids": facility_ids},
        )
        await db.execute(
            text("DELETE FROM facilities WHERE id = ANY(:fids)"),
            {"fids": facility_ids},
        )
    if user_ids:
        await db.execute(
            text("DELETE FROM refresh_tokens WHERE user_id = ANY(:uids)"),
            {"uids": user_ids},
        )
        await db.execute(
            text("DELETE FROM users WHERE id = ANY(:uids)"),
            {"uids": user_ids},
        )
    await db.commit()


def _seed_booking_and_payment(
    db: AsyncSession,
    *,
    customer_id: uuid.UUID,
    resource_id: uuid.UUID,
    start_utc: datetime,
    end_utc: datetime,
    booking_status: BookingStatus,
    total_price: Decimal,
    payment_status: Optional[PaymentStatus] = None,
    payment_amount: Optional[Decimal] = None,
    processed_at: Optional[datetime] = None,
) -> Tuple[Booking, Optional[Payment]]:
    bid = uuid.uuid4()
    booking = Booking(
        id=bid,
        customer_id=customer_id,
        resource_id=resource_id,
        time_range=Range(start_utc, end_utc, bounds="[)"),
        status=booking_status,
        total_price=total_price,
        idempotency_key=f"an-idem-{bid.hex}",
        request_hash=f"{bid.hex}{bid.hex}",
        confirmed_at=processed_at if booking_status == BookingStatus.CONFIRMED else None,
        cancelled_at=datetime.now(timezone.utc) if booking_status == BookingStatus.CANCELLED else None,
    )
    db.add(booking)

    payment = None
    if payment_status is not None:
        payment = Payment(
            id=uuid.uuid4(),
            booking_id=bid,
            amount=payment_amount if payment_amount is not None else total_price,
            currency="USD",
            status=payment_status,
            idempotency_key=f"pay-idem-{bid.hex}",
            processed_at=processed_at,
        )
        db.add(payment)
    return booking, payment


@pytest.mark.anyio
async def test_facility_overview_auth_and_cross_tenant_isolation(
    client: AsyncClient, db_session: AsyncSession
):
    owner_a = await _create_user(db_session, UserRole.OWNER)
    owner_b = await _create_user(db_session, UserRole.OWNER)
    customer = await _create_user(db_session, UserRole.CUSTOMER)
    admin = await _create_user(db_session, UserRole.ADMIN)

    fac_active = Facility(
        id=uuid.uuid4(),
        owner_id=owner_a["id"],
        name="Alpha Arena",
        slug=f"alpha-{uuid.uuid4().hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        is_active=True,
    )
    fac_inactive = Facility(
        id=uuid.uuid4(),
        owner_id=owner_a["id"],
        name="Archived Arena",
        slug=f"archived-{uuid.uuid4().hex[:6]}",
        sport_categories=["padel"],
        timezone="UTC",
        is_active=False,
    )
    db_session.add_all([fac_active, fac_inactive])
    await db_session.commit()

    try:
        # 1. Unauthenticated -> 401
        res_unauth = await client.get(f"/api/v1/analytics/facility/{fac_active.id}/overview")
        assert res_unauth.status_code == 401

        # 2. Customer -> 403
        res_cust = await client.get(
            f"/api/v1/analytics/facility/{fac_active.id}/overview",
            headers=customer["headers"],
        )
        assert res_cust.status_code == 403

        # 3. Unrelated owner_b -> 403 (both overview and trends)
        res_other_ov = await client.get(
            f"/api/v1/analytics/facility/{fac_active.id}/overview",
            headers=owner_b["headers"],
        )
        assert res_other_ov.status_code == 403

        res_other_tr = await client.get(
            f"/api/v1/analytics/facility/{fac_active.id}/trends",
            headers=owner_b["headers"],
        )
        assert res_other_tr.status_code == 403

        # 4. Unknown facility UUID -> 404 (matches get_facility_for_owner)
        res_404 = await client.get(
            f"/api/v1/analytics/facility/{uuid.uuid4()}/overview",
            headers=owner_a["headers"],
        )
        assert res_404.status_code == 404

        # 5. Owning owner -> 200 (for both active and inactive facility)
        res_owner = await client.get(
            f"/api/v1/analytics/facility/{fac_active.id}/overview",
            headers=owner_a["headers"],
        )
        assert res_owner.status_code == 200
        assert res_owner.json()["facility_name"] == "Alpha Arena"

        res_inactive = await client.get(
            f"/api/v1/analytics/facility/{fac_inactive.id}/overview",
            headers=owner_a["headers"],
        )
        assert res_inactive.status_code == 200
        assert res_inactive.json()["facility_id"] == str(fac_inactive.id)

        # 6. Platform admin allowed via get_facility_for_owner -> 200
        res_admin = await client.get(
            f"/api/v1/analytics/facility/{fac_active.id}/overview",
            headers=admin["headers"],
        )
        assert res_admin.status_code == 200
    finally:
        await _cleanup_entities(
            db_session,
            facility_ids=[fac_active.id, fac_inactive.id],
            user_ids=[owner_a["id"], owner_b["id"], customer["id"], admin["id"]],
        )


@pytest.mark.anyio
async def test_facility_overview_calculations_utilisation_and_revenue_exclusions(
    client: AsyncClient, db_session: AsyncSession
):
    owner = await _create_user(db_session, UserRole.OWNER)
    customer = await _create_user(db_session, UserRole.CUSTOMER)

    fid = uuid.uuid4()
    fac = Facility(
        id=fid,
        owner_id=owner["id"],
        name="Metrics Club",
        slug=f"metrics-{fid.hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        is_active=True,
    )
    res_active = Resource(
        id=uuid.uuid4(),
        facility_id=fid,
        name="Court 1",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    res_inactive = Resource(
        id=uuid.uuid4(),
        facility_id=fid,
        name="Retired Court",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=False,
    )
    db_session.add_all([fac, res_active, res_inactive])
    await db_session.flush()

    # 10 hours/day across all 7 weekdays
    for d in range(7):
        db_session.add(
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=fid,
                day_of_week=d,
                is_closed=False,
                is_24_hours=False,
                open_time=time(8, 0),
                close_time=time(18, 0),
            )
        )

    # 1 blackout date inside 30-day window -> 29 open days * 10h * 1 active resource = 290h capacity
    today_utc = datetime.now(timezone.utc).date()
    blackout_day = today_utc - timedelta(days=2)
    db_session.add(BlackoutDate(id=uuid.uuid4(), facility_id=fid, date=blackout_day, reason="Maint"))

    day_a = datetime.combine(today_utc - timedelta(days=1), time(10, 0), tzinfo=timezone.utc)
    day_b = datetime.combine(today_utc, time(12, 0), tzinfo=timezone.utc)
    paid_ts = datetime.now(timezone.utc) - timedelta(hours=1)

    # Confirmed #1: 2h, SUCCEEDED $100.00
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_active.id,
        start_utc=day_a,
        end_utc=day_a + timedelta(hours=2),
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("100.00"),
        payment_status=PaymentStatus.SUCCEEDED,
        processed_at=paid_ts,
    )
    # Confirmed #2: 2h on inactive resource, SUCCEEDED $50.00 (revenue & historical hours count)
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_inactive.id,
        start_utc=day_b,
        end_utc=day_b + timedelta(hours=2),
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("50.00"),
        payment_status=PaymentStatus.SUCCEEDED,
        processed_at=paid_ts,
    )
    # Cancelled + REFUNDED $75.00 (excluded)
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_active.id,
        start_utc=day_a + timedelta(hours=3),
        end_utc=day_a + timedelta(hours=4),
        booking_status=BookingStatus.CANCELLED,
        total_price=Decimal("75.00"),
        payment_status=PaymentStatus.REFUNDED,
        processed_at=paid_ts,
    )
    # Cancelled + DISPUTED $80.00 (excluded)
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_active.id,
        start_utc=day_a + timedelta(hours=4),
        end_utc=day_a + timedelta(hours=5),
        booking_status=BookingStatus.CANCELLED,
        total_price=Decimal("80.00"),
        payment_status=PaymentStatus.DISPUTED,
        processed_at=paid_ts,
    )
    # Expired + REFUND_REQUIRED $90.00 (excluded)
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_active.id,
        start_utc=day_a + timedelta(hours=5),
        end_utc=day_a + timedelta(hours=6),
        booking_status=BookingStatus.EXPIRED,
        total_price=Decimal("90.00"),
        payment_status=PaymentStatus.REFUND_REQUIRED,
        processed_at=paid_ts,
    )
    # Failed payment $60.00 (excluded)
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_active.id,
        start_utc=day_a + timedelta(hours=6),
        end_utc=day_a + timedelta(hours=7),
        booking_status=BookingStatus.PAYMENT_FAILED,
        total_price=Decimal("60.00"),
        payment_status=PaymentStatus.FAILED,
        processed_at=paid_ts,
    )
    # Pending payment $45.00 (excluded)
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_active.id,
        start_utc=day_b + timedelta(hours=3),
        end_utc=day_b + timedelta(hours=4),
        booking_status=BookingStatus.PENDING_PAYMENT,
        total_price=Decimal("45.00"),
        payment_status=PaymentStatus.PENDING,
        processed_at=None,
    )
    await db_session.commit()

    try:
        res = await client.get(
            f"/api/v1/analytics/facility/{fid}/overview",
            headers=owner["headers"],
        )
        assert res.status_code == 200
        body = res.json()
        assert body["facility_id"] == str(fid)
        assert body["facility_timezone"] == "UTC"
        assert body["total_bookings"] == 7
        assert body["confirmed_bookings"] == 2
        assert body["cancelled_bookings"] == 2
        assert Decimal(body["total_revenue"]) == Decimal("150.00")
        assert Decimal(body["total_booking_hours"]) == Decimal("4.00")
        # 4h / 290h = 0.013793... -> 0.0138
        assert Decimal(body["utilisation_rate"]) == Decimal("0.0138")
        assert body["period_days"] == 30
    finally:
        await _cleanup_entities(
            db_session,
            facility_ids=[fid],
            user_ids=[owner["id"], customer["id"]],
        )


@pytest.mark.anyio
async def test_facility_trends_iana_timezone_split_dates_and_zero_fill(
    client: AsyncClient, db_session: AsyncSession
):
    owner = await _create_user(db_session, UserRole.OWNER)
    customer = await _create_user(db_session, UserRole.CUSTOMER)

    fid = uuid.uuid4()
    fac = Facility(
        id=fid,
        owner_id=owner["id"],
        name="Kolkata Padel",
        slug=f"kolkata-{fid.hex[:6]}",
        sport_categories=["padel"],
        timezone="Asia/Kolkata",
        is_active=True,
    )
    res_court = Resource(
        id=uuid.uuid4(),
        facility_id=fid,
        name="Padel 1",
        sport_type="padel",
        slot_duration_minutes=60,
        is_active=True,
    )
    db_session.add_all([fac, res_court])
    await db_session.flush()

    ist = ZoneInfo("Asia/Kolkata")
    today_ist = datetime.now(timezone.utc).astimezone(ist).date()
    d_pay = today_ist - timedelta(days=3)
    d_slot = today_ist - timedelta(days=1)

    # Booking takes place at 01:00 IST on d_slot (which is 19:30 UTC of the previous day)
    slot_start_utc = datetime.combine(d_slot, time(1, 0), tzinfo=ist).astimezone(timezone.utc)
    slot_end_utc = slot_start_utc + timedelta(hours=1)
    # Payment succeeded at 00:30 IST on d_pay (19:00 UTC of the previous day)
    paid_utc = datetime.combine(d_pay, time(0, 30), tzinfo=ist).astimezone(timezone.utc)

    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_court.id,
        start_utc=slot_start_utc,
        end_utc=slot_end_utc,
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("220.00"),
        payment_status=PaymentStatus.SUCCEEDED,
        processed_at=paid_utc,
    )
    # Second unconfirmed hold on d_slot at 02:00 IST
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_court.id,
        start_utc=slot_end_utc,
        end_utc=slot_end_utc + timedelta(hours=1),
        booking_status=BookingStatus.PENDING_HOLD,
        total_price=Decimal("220.00"),
    )
    await db_session.commit()

    try:
        # 1. Default period_days=30 zero-filled ascending series
        res_default = await client.get(
            f"/api/v1/analytics/facility/{fid}/trends",
            headers=owner["headers"],
        )
        assert res_default.status_code == 200
        body_default = res_default.json()
        assert body_default["period_days"] == 30
        assert body_default["facility_timezone"] == "Asia/Kolkata"
        assert len(body_default["trends"]) == 30

        # 2. Custom period_days=7 -> split date attribution verification
        res_7 = await client.get(
            f"/api/v1/analytics/facility/{fid}/trends?period_days=7",
            headers=owner["headers"],
        )
        assert res_7.status_code == 200
        trends = res_7.json()["trends"]
        assert len(trends) == 7
        by_date = {date.fromisoformat(p["date"]): p for p in trends}

        # d_pay receives revenue only (booking slot is on d_slot)
        assert by_date[d_pay]["booking_count"] == 0
        assert by_date[d_pay]["confirmed_bookings"] == 0
        assert Decimal(by_date[d_pay]["daily_revenue"]) == Decimal("220.00")

        # d_slot receives booking counts only (payment settled on d_pay)
        assert by_date[d_slot]["booking_count"] == 2
        assert by_date[d_slot]["confirmed_bookings"] == 1
        assert Decimal(by_date[d_slot]["daily_revenue"]) == Decimal("0.00")

        # Quiet day (today_ist) zero-filled
        assert by_date[today_ist]["booking_count"] == 0
        assert Decimal(by_date[today_ist]["daily_revenue"]) == Decimal("0.00")

        # 3. Boundaries: 1 & 365 allowed; 0, -5, 366 -> 422
        assert (
            await client.get(
                f"/api/v1/analytics/facility/{fid}/trends?period_days=1",
                headers=owner["headers"],
            )
        ).status_code == 200
        res_365 = await client.get(
            f"/api/v1/analytics/facility/{fid}/trends?period_days=365",
            headers=owner["headers"],
        )
        assert res_365.status_code == 200
        assert len(res_365.json()["trends"]) == 365

        for invalid in (0, -5, 366):
            bad_res = await client.get(
                f"/api/v1/analytics/facility/{fid}/trends?period_days={invalid}",
                headers=owner["headers"],
            )
            assert bad_res.status_code == 422
    finally:
        await _cleanup_entities(
            db_session,
            facility_ids=[fid],
            user_ids=[owner["id"], customer["id"]],
        )


@pytest.mark.anyio
async def test_facility_trends_excludes_null_processed_at_and_prevents_join_duplication(
    client: AsyncClient, db_session: AsyncSession, caplog
):
    owner = await _create_user(db_session, UserRole.OWNER)
    customer = await _create_user(db_session, UserRole.CUSTOMER)

    fid = uuid.uuid4()
    fac = Facility(
        id=fid,
        owner_id=owner["id"],
        name="Integrity Arena",
        slug=f"integrity-{fid.hex[:6]}",
        sport_categories=["football"],
        timezone="UTC",
        is_active=True,
    )
    res_pitch = Resource(
        id=uuid.uuid4(),
        facility_id=fid,
        name="Pitch A",
        sport_type="football",
        slot_duration_minutes=60,
        is_active=True,
    )
    db_session.add_all([fac, res_pitch])
    await db_session.flush()

    now_utc = datetime.now(timezone.utc)
    today_utc = now_utc.date()
    slot_start = datetime.combine(today_utc, time(14, 0), tzinfo=timezone.utc)

    # 1. Valid SUCCEEDED payment ($60.00) with 3 attached PaymentEvent rows -> must NOT multiply!
    _, p_valid = _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_pitch.id,
        start_utc=slot_start,
        end_utc=slot_start + timedelta(hours=1),
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("60.00"),
        payment_status=PaymentStatus.SUCCEEDED,
        processed_at=now_utc,
    )
    await db_session.flush()
    for idx in range(3):
        ev_id = f"evt_dup_{fid.hex[:8]}_{idx}"
        db_session.add(
            PaymentEvent(
                id=uuid.uuid4(),
                payment_id=p_valid.id,
                provider_event_id=ev_id,
                event_type="payment.succeeded",
                status=WebhookEventStatus.PROCESSED,
                payload={"event_id": ev_id},
                payload_hash="a" * 64,
            )
        )

    # 2. Anomalous SUCCEEDED payment ($500.00) with processed_at=None -> excluded & logged!
    _, p_null = _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_pitch.id,
        start_utc=slot_start + timedelta(hours=1),
        end_utc=slot_start + timedelta(hours=2),
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("500.00"),
        payment_status=PaymentStatus.SUCCEEDED,
        processed_at=None,
    )
    # 3. Refunded & Disputed -> excluded
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_pitch.id,
        start_utc=slot_start + timedelta(hours=2),
        end_utc=slot_start + timedelta(hours=3),
        booking_status=BookingStatus.CANCELLED,
        total_price=Decimal("120.00"),
        payment_status=PaymentStatus.REFUNDED,
        processed_at=now_utc,
    )
    await db_session.commit()

    try:
        caplog.clear()
        with caplog.at_level(logging.ERROR, logger=analytics_service.logger.name):
            tr_res = await client.get(
                f"/api/v1/analytics/facility/{fid}/trends?period_days=3",
                headers=owner["headers"],
            )
            ov_res = await client.get(
                f"/api/v1/analytics/facility/{fid}/overview",
                headers=owner["headers"],
            )

        assert tr_res.status_code == 200
        assert ov_res.status_code == 200

        today_point = tr_res.json()["trends"][-1]
        assert today_point["date"] == today_utc.isoformat()
        assert today_point["booking_count"] == 3
        assert today_point["confirmed_bookings"] == 2
        assert Decimal(today_point["daily_revenue"]) == Decimal("60.00")
        assert Decimal(ov_res.json()["total_revenue"]) == Decimal("60.00")

        diag_logs = [
            r
            for r in caplog.records
            if r.levelno == logging.ERROR
            and getattr(r, "event", None) == "succeeded_payment_missing_processed_at"
        ]
        assert len(diag_logs) >= 1
        assert str(p_null.id) in diag_logs[0].anomalous_payment_ids
    finally:
        await _cleanup_entities(
            db_session,
            facility_ids=[fid],
            user_ids=[owner["id"], customer["id"]],
        )


@pytest.mark.anyio
async def test_admin_overview_authorization_and_platform_metrics(
    client: AsyncClient, db_session: AsyncSession
):
    admin = await _create_user(db_session, UserRole.ADMIN)
    owner = await _create_user(db_session, UserRole.OWNER)
    cust_active = await _create_user(db_session, UserRole.CUSTOMER, is_active=True)

    # RBAC checks before seeding extra entities
    assert (await client.get("/api/v1/analytics/admin/overview")).status_code == 401
    assert (
        await client.get("/api/v1/analytics/admin/overview", headers=cust_active["headers"])
    ).status_code == 403
    assert (
        await client.get("/api/v1/analytics/admin/overview", headers=owner["headers"])
    ).status_code == 403

    before = (
        await client.get("/api/v1/analytics/admin/overview", headers=admin["headers"])
    ).json()

    # Seed isolated cross-tenant increment
    cust_inactive = await _create_user(db_session, UserRole.CUSTOMER, is_active=False)
    fac1 = Facility(
        id=uuid.uuid4(),
        owner_id=owner["id"],
        name="Plat Fac 1",
        slug=f"plat1-{uuid.uuid4().hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        is_active=True,
    )
    fac2 = Facility(
        id=uuid.uuid4(),
        owner_id=owner["id"],
        name="Plat Fac 2",
        slug=f"plat2-{uuid.uuid4().hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        is_active=False,
    )
    res1 = Resource(
        id=uuid.uuid4(),
        facility_id=fac1.id,
        name="C1",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    db_session.add_all([fac1, fac2, res1])
    await db_session.flush()

    now_utc = datetime.now(timezone.utc)
    _seed_booking_and_payment(
        db_session,
        customer_id=cust_active["id"],
        resource_id=res1.id,
        start_utc=now_utc,
        end_utc=now_utc + timedelta(hours=1),
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("110.00"),
        payment_status=PaymentStatus.SUCCEEDED,
        processed_at=now_utc,
    )
    _seed_booking_and_payment(
        db_session,
        customer_id=cust_active["id"],
        resource_id=res1.id,
        start_utc=now_utc + timedelta(hours=2),
        end_utc=now_utc + timedelta(hours=3),
        booking_status=BookingStatus.CANCELLED,
        total_price=Decimal("90.00"),
        payment_status=PaymentStatus.REFUNDED,
        processed_at=now_utc,
    )
    await db_session.commit()

    try:
        res_after = await client.get(
            "/api/v1/analytics/admin/overview",
            headers=admin["headers"],
        )
        assert res_after.status_code == 200
        after = res_after.json()

        assert after["total_users"] - before["total_users"] == 1
        assert after["active_users"] - before["active_users"] == 0
        assert after["total_customers"] - before["total_customers"] == 1
        assert after["total_owners"] - before["total_owners"] == 0
        assert after["total_facilities"] - before["total_facilities"] == 2
        assert after["active_facilities"] - before["active_facilities"] == 1
        assert after["total_bookings"] - before["total_bookings"] == 2
        assert after["confirmed_bookings"] - before["confirmed_bookings"] == 1
        assert Decimal(after["platform_gmv"]) - Decimal(before["platform_gmv"]) == Decimal("110.00")
    finally:
        await _cleanup_entities(
            db_session,
            facility_ids=[fac1.id, fac2.id],
            user_ids=[admin["id"], owner["id"], cust_active["id"], cust_inactive["id"]],
        )


@pytest.mark.anyio
async def test_facility_overview_period_consistency_and_param(
    client: AsyncClient, db_session: AsyncSession
):
    owner = await _create_user(db_session, UserRole.OWNER)
    customer = await _create_user(db_session, UserRole.CUSTOMER)

    fid = uuid.uuid4()
    fac = Facility(
        id=fid,
        owner_id=owner["id"],
        name="Period Consistency Club",
        slug=f"period-{fid.hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        is_active=True,
    )
    res_court = Resource(
        id=uuid.uuid4(),
        facility_id=fid,
        name="Court A",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    db_session.add_all([fac, res_court])
    await db_session.flush()

    for d in range(7):
        db_session.add(
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=fid,
                day_of_week=d,
                is_closed=False,
                is_24_hours=False,
                open_time=time(8, 0),
                close_time=time(18, 0),
            )
        )

    now_utc = datetime.now(timezone.utc)
    today_utc = now_utc.date()
    # 1. Recent confirmed booking (2h today): included in both 7d and 60d utilisation
    recent_start = datetime.combine(today_utc, time(10, 0), tzinfo=timezone.utc)
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_court.id,
        start_utc=recent_start,
        end_utc=recent_start + timedelta(hours=2),
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("80.00"),
        payment_status=PaymentStatus.SUCCEEDED,
        processed_at=now_utc - timedelta(minutes=10),
    )
    # 2. Historical confirmed booking (4h, 45 days ago): always included in all-time totals,
    #    excluded from 7d utilisation, included in 60d utilisation.
    old_start = datetime.combine(today_utc - timedelta(days=45), time(14, 0), tzinfo=timezone.utc)
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_court.id,
        start_utc=old_start,
        end_utc=old_start + timedelta(hours=4),
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("160.00"),
        payment_status=PaymentStatus.SUCCEEDED,
        processed_at=old_start,
    )
    await db_session.commit()

    try:
        res_7 = await client.get(
            f"/api/v1/analytics/facility/{fid}/overview?period_days=7",
            headers=owner["headers"],
        )
        assert res_7.status_code == 200
        b7 = res_7.json()
        assert b7["period_days"] == 7
        assert b7["totals_scope"] == "all_time"
        assert b7["utilisation_scope"] == "trailing_period_days"
        assert b7["utilisation_window_start_date"] == (today_utc - timedelta(days=6)).isoformat()
        assert b7["utilisation_window_end_date"] == today_utc.isoformat()
        assert b7["total_bookings"] == 2
        assert b7["confirmed_bookings"] == 2
        assert Decimal(b7["total_revenue"]) == Decimal("240.00")
        assert Decimal(b7["total_booking_hours"]) == Decimal("6.00")
        # 2h / (7 * 10h) = 2 / 70 = 0.0286
        assert Decimal(b7["utilisation_rate"]) == Decimal("0.0286")

        res_60 = await client.get(
            f"/api/v1/analytics/facility/{fid}/overview?period_days=60",
            headers=owner["headers"],
        )
        assert res_60.status_code == 200
        b60 = res_60.json()
        assert b60["period_days"] == 60
        assert b60["utilisation_window_start_date"] == (today_utc - timedelta(days=59)).isoformat()
        assert b60["utilisation_window_end_date"] == today_utc.isoformat()
        assert b60["total_bookings"] == 2
        assert Decimal(b60["total_revenue"]) == Decimal("240.00")
        assert Decimal(b60["total_booking_hours"]) == Decimal("6.00")
        # 6h / (60 * 10h) = 6 / 600 = 0.0100
        assert Decimal(b60["utilisation_rate"]) == Decimal("0.0100")

        for invalid in (0, -1, 366):
            assert (
                await client.get(
                    f"/api/v1/analytics/facility/{fid}/overview?period_days={invalid}",
                    headers=owner["headers"],
                )
            ).status_code == 422
    finally:
        await _cleanup_entities(
            db_session,
            facility_ids=[fid],
            user_ids=[owner["id"], customer["id"]],
        )


@pytest.mark.anyio
async def test_facility_peak_hours_auth_and_empty_facility(
    client: AsyncClient, db_session: AsyncSession
):
    owner_a = await _create_user(db_session, UserRole.OWNER)
    owner_b = await _create_user(db_session, UserRole.OWNER)
    customer = await _create_user(db_session, UserRole.CUSTOMER)
    admin = await _create_user(db_session, UserRole.ADMIN)

    fac_active = Facility(
        id=uuid.uuid4(),
        owner_id=owner_a["id"],
        name="Peak Active Arena",
        slug=f"peak-act-{uuid.uuid4().hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        is_active=True,
    )
    fac_inactive = Facility(
        id=uuid.uuid4(),
        owner_id=owner_a["id"],
        name="Peak Inactive Arena",
        slug=f"peak-inact-{uuid.uuid4().hex[:6]}",
        sport_categories=["padel"],
        timezone="UTC",
        is_active=False,
    )
    db_session.add_all([fac_active, fac_inactive])
    await db_session.commit()

    try:
        assert (
            await client.get(f"/api/v1/analytics/facility/{fac_active.id}/peak-hours")
        ).status_code == 401
        assert (
            await client.get(
                f"/api/v1/analytics/facility/{fac_active.id}/peak-hours",
                headers=customer["headers"],
            )
        ).status_code == 403
        assert (
            await client.get(
                f"/api/v1/analytics/facility/{fac_active.id}/peak-hours",
                headers=owner_b["headers"],
            )
        ).status_code == 403
        assert (
            await client.get(
                f"/api/v1/analytics/facility/{uuid.uuid4()}/peak-hours",
                headers=owner_a["headers"],
            )
        ).status_code == 404

        for target_fac in (fac_active, fac_inactive):
            res = await client.get(
                f"/api/v1/analytics/facility/{target_fac.id}/peak-hours",
                headers=owner_a["headers"],
            )
            assert res.status_code == 200
            body = res.json()
            assert body["facility_id"] == str(target_fac.id)
            assert body["period_days"] == 30
            assert body["counted_status"] == "confirmed"
            assert body["total_confirmed_bookings"] == 0
            assert body["peak_hours"] == []
            assert len(body["hourly_distribution"]) == 24
            assert [b["hour"] for b in body["hourly_distribution"]] == list(range(24))
            assert all(b["confirmed_bookings"] == 0 for b in body["hourly_distribution"])

        res_admin = await client.get(
            f"/api/v1/analytics/facility/{fac_active.id}/peak-hours",
            headers=admin["headers"],
        )
        assert res_admin.status_code == 200
    finally:
        await _cleanup_entities(
            db_session,
            facility_ids=[fac_active.id, fac_inactive.id],
            user_ids=[owner_a["id"], owner_b["id"], customer["id"], admin["id"]],
        )


@pytest.mark.anyio
async def test_facility_peak_hours_timezone_status_filtering_and_no_join_duplication(
    client: AsyncClient, db_session: AsyncSession
):
    owner = await _create_user(db_session, UserRole.OWNER)
    customer = await _create_user(db_session, UserRole.CUSTOMER)

    fid = uuid.uuid4()
    fac = Facility(
        id=fid,
        owner_id=owner["id"],
        name="IST Peak Club",
        slug=f"ist-peak-{fid.hex[:6]}",
        sport_categories=["badminton"],
        timezone="Asia/Kolkata",
        is_active=True,
    )
    res_active = Resource(
        id=uuid.uuid4(),
        facility_id=fid,
        name="Court 1",
        sport_type="badminton",
        slot_duration_minutes=60,
        is_active=True,
    )
    res_inactive = Resource(
        id=uuid.uuid4(),
        facility_id=fid,
        name="Court Retired",
        sport_type="badminton",
        slot_duration_minutes=60,
        is_active=False,
    )
    db_session.add_all([fac, res_active, res_inactive])
    await db_session.flush()

    ist = ZoneInfo("Asia/Kolkata")
    today_ist = datetime.now(timezone.utc).astimezone(ist).date()
    window_start_ist_day = today_ist - timedelta(days=6)  # for period_days=7

    # 1. Exact start boundary: 00:00 IST on window_start_ist_day (18:30 UTC prev day) -> hour 0 INCLUDED
    b0_start = datetime.combine(window_start_ist_day, time(0, 0), tzinfo=ist).astimezone(timezone.utc)
    _, p0 = _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_active.id,
        start_utc=b0_start,
        end_utc=b0_start + timedelta(hours=2),  # 2h multi-hour booking counted once at start hour 0
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("100.00"),
        payment_status=PaymentStatus.SUCCEEDED,
        processed_at=b0_start,
    )
    await db_session.flush()
    # Attach 3 PaymentEvent rows to confirm zero join multiplication
    for idx in range(3):
        ev_id = f"pk_dup_{fid.hex[:8]}_{idx}"
        db_session.add(
            PaymentEvent(
                id=uuid.uuid4(),
                payment_id=p0.id,
                provider_event_id=ev_id,
                event_type="payment.succeeded",
                status=WebhookEventStatus.PROCESSED,
                payload={"event_id": ev_id},
                payload_hash="b" * 64,
            )
        )

    # 2. One second before window start: 23:59:59 IST prev day -> EXCLUDED
    before_start = b0_start - timedelta(seconds=1)
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_active.id,
        start_utc=before_start - timedelta(hours=1),
        end_utc=before_start,
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("50.00"),
    )

    # 3. Two CONFIRMED bookings at 18:00 IST (12:30 UTC) on active & inactive resources -> hour 18 == 2
    b18_a = datetime.combine(today_ist, time(18, 0), tzinfo=ist).astimezone(timezone.utc)
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_active.id,
        start_utc=b18_a,
        end_utc=b18_a + timedelta(hours=1),
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("60.00"),
    )
    _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_inactive.id,
        start_utc=b18_a,
        end_utc=b18_a + timedelta(hours=1),
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("60.00"),
    )

    # 4. Two CONFIRMED bookings at 19:30 IST on different days -> tie at hour 19 == 2
    b19_a = datetime.combine(today_ist - timedelta(days=1), time(19, 30), tzinfo=ist).astimezone(timezone.utc)
    b19_b = datetime.combine(today_ist - timedelta(days=2), time(19, 15), tzinfo=ist).astimezone(timezone.utc)
    for dt_19 in (b19_a, b19_b):
        _seed_booking_and_payment(
            db_session,
            customer_id=customer["id"],
            resource_id=res_active.id,
            start_utc=dt_19,
            end_utc=dt_19 + timedelta(hours=1),
            booking_status=BookingStatus.CONFIRMED,
            total_price=Decimal("60.00"),
        )

    # 5. All 5 non-confirmed statuses at 08:00 IST (distinct days inside 7d window) -> MUST BE EXCLUDED
    for idx, non_conf_status in enumerate(
        (
            BookingStatus.PENDING_HOLD,
            BookingStatus.PENDING_PAYMENT,
            BookingStatus.CANCELLED,
            BookingStatus.EXPIRED,
            BookingStatus.PAYMENT_FAILED,
        )
    ):
        slot_s = datetime.combine(
            today_ist - timedelta(days=idx), time(8, 0), tzinfo=ist
        ).astimezone(timezone.utc)
        _seed_booking_and_payment(
            db_session,
            customer_id=customer["id"],
            resource_id=res_active.id,
            start_utc=slot_s,
            end_utc=slot_s + timedelta(hours=1),
            booking_status=non_conf_status,
            total_price=Decimal("50.00"),
        )

    await db_session.commit()

    try:
        res_7 = await client.get(
            f"/api/v1/analytics/facility/{fid}/peak-hours?period_days=7",
            headers=owner["headers"],
        )
        assert res_7.status_code == 200
        body = res_7.json()
        assert body["facility_timezone"] == "Asia/Kolkata"
        assert body["period_days"] == 7
        assert body["period_start_date"] == window_start_ist_day.isoformat()
        assert body["period_end_date"] == today_ist.isoformat()
        assert body["counted_status"] == "confirmed"
        assert body["total_confirmed_bookings"] == 5
        assert body["peak_hours"] == [18, 19]

        by_hour = {item["hour"]: item["confirmed_bookings"] for item in body["hourly_distribution"]}
        assert list(by_hour.keys()) == list(range(24))
        assert by_hour[0] == 1
        assert by_hour[8] == 0
        assert by_hour[18] == 2
        assert by_hour[19] == 2
        assert sum(by_hour.values()) == 5

        for invalid in (0, -3, 366):
            assert (
                await client.get(
                    f"/api/v1/analytics/facility/{fid}/peak-hours?period_days={invalid}",
                    headers=owner["headers"],
                )
            ).status_code == 422
    finally:
        await _cleanup_entities(
            db_session,
            facility_ids=[fid],
            user_ids=[owner["id"], customer["id"]],
        )


@pytest.mark.anyio
async def test_facility_peak_hours_postgresql_dst_fall_back_timezone_conversion(
    client: AsyncClient, db_session: AsyncSession
):
    """Verifies live PostgreSQL timezone()/EXTRACT(HOUR ...) handles repeated DST fall-back hour."""
    owner = await _create_user(db_session, UserRole.OWNER)
    customer = await _create_user(db_session, UserRole.CUSTOMER)

    ny_tz = ZoneInfo("America/New_York")
    today_ny = datetime.now(timezone.utc).astimezone(ny_tz).date()

    # Locate most recent fall-back date in America/New_York within trailing 365 days
    fall_back_date: Optional[date] = None
    for delta in range(1, 365):
        candidate = today_ny - timedelta(days=delta)
        utc_start = datetime.combine(candidate, time(0, 0), tzinfo=ny_tz).astimezone(timezone.utc)
        utc_end = datetime.combine(candidate + timedelta(days=1), time(0, 0), tzinfo=ny_tz).astimezone(timezone.utc)
        if (utc_end - utc_start) == timedelta(hours=25):
            fall_back_date = candidate
            break
    assert fall_back_date is not None, "Expected a 25-hour fall-back day within trailing 365 days"

    period_days = (today_ny - fall_back_date).days + 1
    assert 1 <= period_days <= 365

    fid = uuid.uuid4()
    fac = Facility(
        id=fid,
        owner_id=owner["id"],
        name="NY DST Peak Arena",
        slug=f"ny-dst-{fid.hex[:6]}",
        sport_categories=["tennis"],
        timezone="America/New_York",
        is_active=True,
    )
    res_court = Resource(
        id=uuid.uuid4(),
        facility_id=fid,
        name="Indoor 1",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    db_session.add_all([fac, res_court])
    await db_session.flush()

    # Repeated 01:xx hour on fall-back day (fold=0 EDT and fold=1 EST) -> both must land in hour 1
    first_1am_utc = datetime.combine(fall_back_date, time(1, 15), tzinfo=ny_tz).replace(fold=0).astimezone(timezone.utc)
    second_1am_utc = datetime.combine(fall_back_date, time(1, 15), tzinfo=ny_tz).replace(fold=1).astimezone(timezone.utc)
    assert first_1am_utc != second_1am_utc

    for slot_utc in (first_1am_utc, second_1am_utc):
        _seed_booking_and_payment(
            db_session,
            customer_id=customer["id"],
            resource_id=res_court.id,
            start_utc=slot_utc,
            end_utc=slot_utc + timedelta(minutes=30),
            booking_status=BookingStatus.CONFIRMED,
            total_price=Decimal("45.00"),
        )
    await db_session.commit()

    try:
        res = await client.get(
            f"/api/v1/analytics/facility/{fid}/peak-hours?period_days={period_days}",
            headers=owner["headers"],
        )
        assert res.status_code == 200
        body = res.json()
        assert body["total_confirmed_bookings"] == 2
        assert body["peak_hours"] == [1]
        assert body["hourly_distribution"][1]["confirmed_bookings"] == 2
    finally:
        await _cleanup_entities(
            db_session,
            facility_ids=[fid],
            user_ids=[owner["id"], customer["id"]],
        )


@pytest.mark.anyio
async def test_admin_overview_active_users_tenant_growth_and_preceding_comparison(
    client: AsyncClient, db_session: AsyncSession
):
    admin = await _create_user(db_session, UserRole.ADMIN)
    base_cust = await _create_user(db_session, UserRole.CUSTOMER, is_active=True)

    now_utc = datetime.now(timezone.utc)
    today_utc = now_utc.date()

    # Baseline snapshot for 7-day window before seeding test cohort
    before_res = await client.get(
        "/api/v1/analytics/admin/overview?period_days=7",
        headers=admin["headers"],
    )
    assert before_res.status_code == 200
    before = before_res.json()

    # Helper to insert user with explicit historical created_at in UTC
    async def _seed_timed_user(
        role: UserRole, *, is_active: bool, created_at_utc: datetime
    ) -> uuid.UUID:
        uid = uuid.uuid4()
        db_session.add(
            User(
                id=uid,
                email=f"tg_{role.value}_{uid.hex[:8]}@reserva-test.internal",
                hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
                full_name=f"Growth {role.value} {uid.hex[:6]}",
                role=role,
                is_active=is_active,
                created_at=created_at_utc,
                updated_at=created_at_utc,
            )
        )
        return uid

    # Trailing 7d UTC window: [today - 6d 00:00Z, today + 1d 00:00Z)
    # Preceding 7d UTC window: [today - 13d 00:00Z, today - 6d 00:00Z)
    curr_window_start = datetime.combine(today_utc - timedelta(days=6), time(0, 0), tzinfo=timezone.utc)
    prev_window_start = datetime.combine(today_utc - timedelta(days=13), time(0, 0), tzinfo=timezone.utc)

    # Owners: 3 in current 7d (2 active, 1 inactive), 2 in preceding 7d (1 active, 1 inactive), 1 40d ago (active)
    o_curr_1 = await _seed_timed_user(UserRole.OWNER, is_active=True, created_at_utc=curr_window_start)
    o_curr_2 = await _seed_timed_user(
        UserRole.OWNER,
        is_active=True,
        created_at_utc=datetime.combine(today_utc, time(1, 0), tzinfo=timezone.utc),
    )
    o_curr_3_inact = await _seed_timed_user(
        UserRole.OWNER,
        is_active=False,
        created_at_utc=curr_window_start + timedelta(days=2),
    )
    o_prev_1 = await _seed_timed_user(UserRole.OWNER, is_active=True, created_at_utc=prev_window_start)
    o_prev_2_inact = await _seed_timed_user(
        UserRole.OWNER,
        is_active=False,
        created_at_utc=curr_window_start - timedelta(seconds=1),
    )
    o_old = await _seed_timed_user(
        UserRole.OWNER,
        is_active=True,
        created_at_utc=now_utc - timedelta(days=40),
    )

    # Customers in current 7d: must NOT count as tenants
    c_curr_act = await _seed_timed_user(
        UserRole.CUSTOMER, is_active=True, created_at_utc=curr_window_start + timedelta(hours=3)
    )
    c_curr_inact = await _seed_timed_user(
        UserRole.CUSTOMER, is_active=False, created_at_utc=curr_window_start + timedelta(hours=4)
    )
    await db_session.flush()

    # Facilities: 2 in current 7d (1 active, 1 inactive), 1 in preceding 7d, 1 40d ago
    fac_curr_act = Facility(
        id=uuid.uuid4(),
        owner_id=o_curr_1,
        name="Fac Curr Act",
        slug=f"fca-{uuid.uuid4().hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        is_active=True,
        created_at=curr_window_start + timedelta(hours=2),
        updated_at=curr_window_start + timedelta(hours=2),
    )
    fac_curr_inact = Facility(
        id=uuid.uuid4(),
        owner_id=o_curr_2,
        name="Fac Curr Inact",
        slug=f"fci-{uuid.uuid4().hex[:6]}",
        sport_categories=["padel"],
        timezone="UTC",
        is_active=False,
        created_at=now_utc - timedelta(minutes=30),
        updated_at=now_utc - timedelta(minutes=30),
    )
    fac_prev = Facility(
        id=uuid.uuid4(),
        owner_id=o_prev_1,
        name="Fac Prev",
        slug=f"fpr-{uuid.uuid4().hex[:6]}",
        sport_categories=["squash"],
        timezone="UTC",
        is_active=True,
        created_at=curr_window_start - timedelta(hours=5),
        updated_at=curr_window_start - timedelta(hours=5),
    )
    fac_old = Facility(
        id=uuid.uuid4(),
        owner_id=o_old,
        name="Fac Old",
        slug=f"fol-{uuid.uuid4().hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        is_active=True,
        created_at=now_utc - timedelta(days=40),
        updated_at=now_utc - timedelta(days=40),
    )
    res_main = Resource(
        id=uuid.uuid4(),
        facility_id=fac_curr_act.id,
        name="Court Growth 1",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    db_session.add_all([fac_curr_act, fac_curr_inact, fac_prev, fac_old, res_main])
    await db_session.flush()

    # Valid confirmed booking + SUCCEEDED payment ($140.00) with 3 PaymentEvents (no multiplication!)
    _, p_ok = _seed_booking_and_payment(
        db_session,
        customer_id=base_cust["id"],
        resource_id=res_main.id,
        start_utc=now_utc,
        end_utc=now_utc + timedelta(hours=1),
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("140.00"),
        payment_status=PaymentStatus.SUCCEEDED,
        processed_at=now_utc,
    )
    # Cancelled + Refunded ($90.00 excluded from GMV)
    _seed_booking_and_payment(
        db_session,
        customer_id=base_cust["id"],
        resource_id=res_main.id,
        start_utc=now_utc + timedelta(hours=2),
        end_utc=now_utc + timedelta(hours=3),
        booking_status=BookingStatus.CANCELLED,
        total_price=Decimal("90.00"),
        payment_status=PaymentStatus.REFUNDED,
        processed_at=now_utc,
    )
    await db_session.flush()
    for idx in range(3):
        ev_id = f"adm_dup_{fac_curr_act.id.hex[:8]}_{idx}"
        db_session.add(
            PaymentEvent(
                id=uuid.uuid4(),
                payment_id=p_ok.id,
                provider_event_id=ev_id,
                event_type="payment.succeeded",
                status=WebhookEventStatus.PROCESSED,
                payload={"event_id": ev_id},
                payload_hash="c" * 64,
            )
        )
    await db_session.commit()

    seeded_fids = [fac_curr_act.id, fac_curr_inact.id, fac_prev.id, fac_old.id]
    seeded_uids = [
        admin["id"],
        base_cust["id"],
        o_curr_1,
        o_curr_2,
        o_curr_3_inact,
        o_prev_1,
        o_prev_2_inact,
        o_old,
        c_curr_act,
        c_curr_inact,
    ]

    try:
        res_7 = await client.get(
            "/api/v1/analytics/admin/overview?period_days=7",
            headers=admin["headers"],
        )
        assert res_7.status_code == 200
        a7 = res_7.json()

        assert a7["period_days"] == 7
        assert a7["period_timezone"] == "UTC"
        assert a7["totals_scope"] == "all_time"
        assert a7["growth_scope"] == "trailing_period_days"
        assert a7["period_start_date"] == (today_utc - timedelta(days=6)).isoformat()
        assert a7["period_end_date"] == today_utc.isoformat()
        assert a7["previous_period_start_date"] == (today_utc - timedelta(days=13)).isoformat()
        assert a7["previous_period_end_date"] == (today_utc - timedelta(days=7)).isoformat()

        # User & active breakdowns (6 owners + 2 customers = 8 users; 5 active users: 4 owners + 1 cust)
        assert a7["total_users"] - before["total_users"] == 8
        assert a7["active_users"] - before["active_users"] == 5
        assert a7["total_customers"] - before["total_customers"] == 2
        assert a7["active_customers"] - before["active_customers"] == 1
        assert a7["total_owners"] - before["total_owners"] == 6
        assert a7["active_owners"] - before["active_owners"] == 4

        # Tenant & facility growth over 7d vs preceding 7d
        assert a7["new_tenants_current_period"] - before["new_tenants_current_period"] == 3
        assert a7["new_tenants_previous_period"] - before["new_tenants_previous_period"] == 2
        expected_delta, expected_pct = analytics_service.compute_tenant_growth_metrics(
            a7["new_tenants_current_period"], a7["new_tenants_previous_period"]
        )
        assert a7["tenant_growth_delta"] == expected_delta
        assert Decimal(a7["tenant_growth_pct"]) == expected_pct
        if before["new_tenants_previous_period"] == 0 and before["new_tenants_current_period"] == 0:
            assert a7["tenant_growth_delta"] == 1
            assert Decimal(a7["tenant_growth_pct"]) == Decimal("50.00")

        assert a7["total_facilities"] - before["total_facilities"] == 4
        assert a7["active_facilities"] - before["active_facilities"] == 3
        assert a7["new_facilities_current_period"] - before["new_facilities_current_period"] == 2
        assert a7["new_facilities_previous_period"] - before["new_facilities_previous_period"] == 1

        # Bookings & verified GMV unaffected by 3 PaymentEvent rows
        assert a7["total_bookings"] - before["total_bookings"] == 2
        assert a7["confirmed_bookings"] - before["confirmed_bookings"] == 1
        assert Decimal(a7["platform_gmv"]) - Decimal(before["platform_gmv"]) == Decimal("140.00")

        # Widening to 30d pulls in o_prev_* (5 new owners total) and fac_prev (3 facilities),
        # while 40d-old o_old / fac_old fall into preceding 30d window ([today-59d, today-30d]).
        res_30 = await client.get(
            "/api/v1/analytics/admin/overview?period_days=30",
            headers=admin["headers"],
        )
        assert res_30.status_code == 200
        a30 = res_30.json()
        assert a30["new_tenants_current_period"] >= 5
        assert a30["new_tenants_previous_period"] >= 1
        assert a30["new_facilities_current_period"] >= 3
        assert a30["new_facilities_previous_period"] >= 1

        for invalid in (0, -2, 366):
            assert (
                await client.get(
                    f"/api/v1/analytics/admin/overview?period_days={invalid}",
                    headers=admin["headers"],
                )
            ).status_code == 422
    finally:
        await _cleanup_entities(
            db_session,
            facility_ids=seeded_fids,
            user_ids=seeded_uids,
        )


@pytest.mark.anyio
async def test_admin_overview_null_processed_at_boundaries_zero_baseline_and_negative_growth(
    client: AsyncClient, db_session: AsyncSession, caplog
):
    admin = await _create_user(db_session, UserRole.ADMIN)
    customer = await _create_user(db_session, UserRole.CUSTOMER, is_active=True)

    now_utc = datetime.now(timezone.utc)
    today_utc = now_utc.date()

    # Baseline at period_days=1 prior to seeding edge-case cohort
    before_res = await client.get(
        "/api/v1/analytics/admin/overview?period_days=1",
        headers=admin["headers"],
    )
    assert before_res.status_code == 200
    before = before_res.json()

    async def _seed_owner(created_at_utc: datetime) -> uuid.UUID:
        uid = uuid.uuid4()
        db_session.add(
            User(
                id=uid,
                email=f"edge_own_{uid.hex[:8]}@reserva-test.internal",
                hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
                full_name=f"Edge Owner {uid.hex[:6]}",
                role=UserRole.OWNER,
                is_active=True,
                created_at=created_at_utc,
                updated_at=created_at_utc,
            )
        )
        return uid

    # Anchor owner far outside both 365d windows (800d ago)
    anchor_ts = now_utc - timedelta(days=800)
    o_anchor = await _seed_owner(anchor_ts)
    # Current 1d window owner
    o_today = await _seed_owner(datetime.combine(today_utc, time(0, 5), tzinfo=timezone.utc))
    await db_session.flush()

    fac = Facility(
        id=uuid.uuid4(),
        owner_id=o_anchor,
        name="Null GMV Audit Club",
        slug=f"nullgmv-{uuid.uuid4().hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        is_active=True,
        created_at=anchor_ts,
        updated_at=anchor_ts,
    )
    res_court = Resource(
        id=uuid.uuid4(),
        facility_id=fac.id,
        name="Audit Court 1",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    db_session.add_all([fac, res_court])
    await db_session.flush()

    # Anomalous SUCCEEDED payment missing processed_at -> must NOT inflate platform_gmv & MUST log
    _, p_null = _seed_booking_and_payment(
        db_session,
        customer_id=customer["id"],
        resource_id=res_court.id,
        start_utc=now_utc,
        end_utc=now_utc + timedelta(hours=1),
        booking_status=BookingStatus.CONFIRMED,
        total_price=Decimal("999.00"),
        payment_status=PaymentStatus.SUCCEEDED,
        processed_at=None,
    )
    await db_session.commit()

    seeded_uids: List[uuid.UUID] = [admin["id"], customer["id"], o_anchor, o_today]
    seeded_fids: List[uuid.UUID] = [fac.id]

    try:
        # 1. period_days=1 boundary + zero previous-period -> tenant_growth_pct=None + NULL processed_at exclusion & log
        caplog.clear()
        with caplog.at_level(logging.ERROR, logger=analytics_service.logger.name):
            res_p1 = await client.get(
                "/api/v1/analytics/admin/overview?period_days=1",
                headers=admin["headers"],
            )
        assert res_p1.status_code == 200
        p1 = res_p1.json()
        assert p1["period_days"] == 1
        assert p1["period_start_date"] == today_utc.isoformat()
        assert p1["period_end_date"] == today_utc.isoformat()
        assert p1["previous_period_start_date"] == (today_utc - timedelta(days=1)).isoformat()
        assert p1["previous_period_end_date"] == (today_utc - timedelta(days=1)).isoformat()

        assert p1["new_tenants_current_period"] - before["new_tenants_current_period"] == 1
        assert p1["new_tenants_previous_period"] - before["new_tenants_previous_period"] == 0
        if before["new_tenants_previous_period"] == 0:
            assert p1["tenant_growth_pct"] is None
            assert p1["tenant_growth_delta"] == p1["new_tenants_current_period"]

        assert Decimal(p1["platform_gmv"]) - Decimal(before["platform_gmv"]) == Decimal("0.00")
        diag_logs = [
            r
            for r in caplog.records
            if r.levelno == logging.ERROR
            and getattr(r, "event", None) == "succeeded_payment_missing_processed_at"
        ]
        assert len(diag_logs) >= 1
        assert diag_logs[0].scope == "platform"
        assert str(p_null.id) in diag_logs[0].anomalous_payment_ids

        # 2. Seed enough owners in yesterday's window to guarantee negative net & percentage growth
        yest_noon = datetime.combine(today_utc - timedelta(days=1), time(12, 0), tzinfo=timezone.utc)
        yesterday_batch_count = max(2, (p1["new_tenants_current_period"] - before["new_tenants_previous_period"]) + 2)
        for offset_min in range(yesterday_batch_count):
            o_yest = await _seed_owner(yest_noon + timedelta(minutes=offset_min))
            seeded_uids.append(o_yest)
        await db_session.commit()

        res_neg = await client.get(
            "/api/v1/analytics/admin/overview?period_days=1",
            headers=admin["headers"],
        )
        assert res_neg.status_code == 200
        neg = res_neg.json()
        assert neg["new_tenants_current_period"] - before["new_tenants_current_period"] == 1
        assert neg["new_tenants_previous_period"] - before["new_tenants_previous_period"] == yesterday_batch_count
        assert neg["tenant_growth_delta"] - before["tenant_growth_delta"] == 1 - yesterday_batch_count
        assert neg["tenant_growth_delta"] - p1["tenant_growth_delta"] == -yesterday_batch_count
        assert neg["tenant_growth_delta"] < 0
        assert Decimal(neg["tenant_growth_pct"]) < Decimal("0.00")
        exp_delta, exp_pct = analytics_service.compute_tenant_growth_metrics(
            neg["new_tenants_current_period"], neg["new_tenants_previous_period"]
        )
        assert neg["tenant_growth_delta"] == exp_delta
        assert Decimal(neg["tenant_growth_pct"]) == exp_pct

        # 3. period_days=365 valid upper boundary
        res_365 = await client.get(
            "/api/v1/analytics/admin/overview?period_days=365",
            headers=admin["headers"],
        )
        assert res_365.status_code == 200
        p365 = res_365.json()
        assert p365["period_days"] == 365
        assert p365["period_start_date"] == (today_utc - timedelta(days=364)).isoformat()
        assert p365["period_end_date"] == today_utc.isoformat()
        assert p365["previous_period_start_date"] == (today_utc - timedelta(days=729)).isoformat()
        assert p365["previous_period_end_date"] == (today_utc - timedelta(days=365)).isoformat()
        assert p365["new_tenants_current_period"] >= 3
    finally:
        await _cleanup_entities(
            db_session,
            facility_ids=seeded_fids,
            user_ids=seeded_uids,
        )
