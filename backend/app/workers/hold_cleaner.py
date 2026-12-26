"""
Background Hold Cleaner Worker adhering to RESERVA v2.11 Section 11.5.
Executes Mechanism B: Platform-wide asynchronous expired hold cleanup
using PostgreSQL transaction advisory locks for multi-worker safe coordination.
"""
import asyncio
import logging
from sqlalchemy import func, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.booking import Booking
from app.models.enums import BookingStatus

logger = logging.getLogger("reserva.hold_cleaner")

# Transaction-level advisory lock using deterministic hash
HOLD_SWEEP_LOCK_SQL = text("SELECT pg_try_advisory_xact_lock(hashtext('reserva:hold_expiration_sweep'))")


async def sweep_expired_holds(db: AsyncSession) -> int:
    """
    Executes a single hold expiration sweep under a PostgreSQL advisory lock.
    Returns the number of expired holds transitioned, or 0 if lock not acquired.
    """
    lock_result = await db.execute(HOLD_SWEEP_LOCK_SQL)
    got_lock = lock_result.scalar()

    if not got_lock:
        # Another process or worker holds the advisory lock; yield immediately
        return 0

    stmt = (
        update(Booking)
        .where(
            Booking.status.in_([BookingStatus.PENDING_HOLD, BookingStatus.PENDING_PAYMENT]),
            Booking.expires_at <= func.clock_timestamp(),
        )
        .values(status=BookingStatus.EXPIRED, updated_at=func.clock_timestamp())
        .execution_options(synchronize_session=False)
    )
    result = await db.execute(stmt)
    await db.commit()
    return result.rowcount or 0


async def run_hold_expiration_loop(
    session_factory: async_sessionmaker[AsyncSession],
    stop_event: asyncio.Event,
    interval_seconds: int = 60,
):
    """
    Background worker loop with graceful shutdown, advisory lock protection,
    and fresh per-iteration database sessions.
    """
    logger.info("Hold expiration background worker started.")
    while not stop_event.is_set():
        try:
            async with session_factory() as db:
                count = await sweep_expired_holds(db)
                if count > 0:
                    logger.info(f"Hold cleaner expired {count} stale booking holds.")
        except asyncio.CancelledError:
            logger.info("Hold cleaner loop received cancellation request.")
            break
        except Exception as exc:
            logger.error(f"Error in hold expiration sweep: {exc}", exc_info=True)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass  # Normal loop interval timer elapsed

    logger.info("Hold expiration background worker stopped cleanly.")

