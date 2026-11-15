"""
Timezone and Universal DST Gap & Fold Resolution Services.
Adheres to RESERVA v2.11 Section 11.9 and Milestone 3 Specification.
"""
import os
import sys
import zoneinfo
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

from app.models.operating_hours import OperatingHours

# Windows IANA Timezone Resolution Fallback
if sys.platform == "win32" and not zoneinfo.TZPATH:
    _pg_tz = r"C:\Program Files\PostgreSQL\18\share\timezone"
    if os.path.isdir(_pg_tz):
        zoneinfo.reset_tzpath([_pg_tz])


def find_first_valid_instant_after_gap(
    target_date: date,
    target_time: time,
    tz: ZoneInfo,
) -> datetime:
    """
    Universal DST gap resolution using binary search on the UTC physical timeline.
    Guarantees chronological interval ordering [min(u0, u1), max(u0, u1)] and uses
    the monotonic predicate P(t) = (offset(t) != pre_offset) to find the exact first
    valid physical second after the gap for arbitrary IANA timezones (1h, 30m, 45m).
    
    Operates on integer Unix timestamps, yielding exact 1-second precision matching
    PostgreSQL TIME(0) column types.
    """
    dt_naive = datetime.combine(target_date, target_time)
    dt0 = dt_naive.replace(tzinfo=tz, fold=0)
    dt1 = dt_naive.replace(tzinfo=tz, fold=1)

    u0 = dt0.astimezone(timezone.utc)
    u1 = dt1.astimezone(timezone.utc)

    # 1. Guaranteed chronological ordering on the UTC physical timeline
    utc_start = min(u0, u1)
    utc_end = max(u0, u1)

    # 2. Determine physical offsets
    pre_offset = utc_start.astimezone(tz).utcoffset()
    post_offset = utc_end.astimezone(tz).utcoffset()

    # If offsets match, no gap exists (unambiguous)
    if pre_offset == post_offset:
        return dt_naive.replace(tzinfo=tz)

    low_sec = int(utc_start.timestamp())
    high_sec = int(utc_end.timestamp())

    # 3. Monotonic binary search for the first second where offset == post_offset
    while low_sec < high_sec:
        mid_sec = (low_sec + high_sec) // 2
        mid_dt = datetime.fromtimestamp(mid_sec, tz=timezone.utc).astimezone(tz)
        if mid_dt.utcoffset() == pre_offset:
            # mid_sec is still before the transition discontinuity
            low_sec = mid_sec + 1
        else:
            # mid_sec is at or after the transition
            high_sec = mid_sec

    first_valid_utc = datetime.fromtimestamp(low_sec, tz=timezone.utc)
    return first_valid_utc.astimezone(tz)


def normalize_local_boundary(
    target_date: date,
    target_time: time,
    tz: ZoneInfo,
    is_opening: bool,
) -> datetime:
    """
    Classifies and normalizes facility local boundaries using PEP 495:
    1. Valid Unambiguous Local Time (u0 == u1) -> returns dt0
    2. Ambiguous Fall-Back Local Time (u0 < u1) -> fold=0 (opening), fold=1 (closing)
    3. Nonexistent Spring-Forward Local Time (u0 > u1) -> binary search post-gap
    """
    dt_naive = datetime.combine(target_date, target_time)
    dt0 = dt_naive.replace(tzinfo=tz, fold=0)
    dt1 = dt_naive.replace(tzinfo=tz, fold=1)

    u0 = dt0.astimezone(timezone.utc)
    u1 = dt1.astimezone(timezone.utc)

    # 1. Valid Unambiguous Local Time
    if u0 == u1:
        return dt0

    # 2. Ambiguous Fall-Back Local Time (u0 < u1)
    if u0 < u1:
        selected_fold = 0 if is_opening else 1
        return dt_naive.replace(tzinfo=tz, fold=selected_fold)

    # 3. Nonexistent Spring-Forward Local Time (u0 > u1)
    return find_first_valid_instant_after_gap(target_date, target_time, tz)


def resolve_facility_operating_window_utc(
    target_date: date,
    op_hours: OperatingHours,
    tz_name: str,
) -> Optional[Tuple[datetime, datetime]]:
    """
    Maps the facility's localized weekly schedule to a physical UTC half-open interval.
    
    Mode 1: Closed -> returns None
    Mode 2: 24h continuous -> local midnight 00:00:00 to next day local midnight 00:00:00
    Mode 3: Daytime schedule -> open_time to close_time on target_date
    Mode 4: Overnight schedule -> open_time on target_date to close_time on target_date + 1
    """
    tz = ZoneInfo(tz_name)

    # Mode 1: Closed
    if op_hours.is_closed:
        return None

    # Mode 2: 24-Hour Continuous (Midnight to Midnight in UTC)
    if op_hours.is_24_hours:
        start_local = normalize_local_boundary(target_date, time(0, 0, 0), tz, is_opening=True)
        end_local = normalize_local_boundary(target_date + timedelta(days=1), time(0, 0, 0), tz, is_opening=False)
        return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)

    # Mode 3 & 4: Daytime or Overnight Schedule
    if op_hours.open_time is None or op_hours.close_time is None:
        raise ValueError("Open and close times cannot be None for non-24h, non-closed schedules.")

    open_dt = normalize_local_boundary(target_date, op_hours.open_time, tz, is_opening=True)

    if op_hours.close_time > op_hours.open_time:
        # Daytime schedule
        close_date = target_date
    else:
        # Overnight schedule: closes following day
        close_date = target_date + timedelta(days=1)

    close_dt = normalize_local_boundary(close_date, op_hours.close_time, tz, is_opening=False)
    return open_dt.astimezone(timezone.utc), close_dt.astimezone(timezone.utc)

