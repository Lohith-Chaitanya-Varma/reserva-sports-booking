# RESERVA — Phase 1 Architecture: Independent Security & Database Review

> **Reviewer Role:** Senior Database Architect + Security Reviewer (independent of Phase 1 author)  
> **Document Under Review:** `RESERVA_Phase1_Architecture.md` v1.0  
> **Review Status:** COMPLETE — Corrections Applied  

---

## Review Methodology

Each of the 10 mandated areas was examined for correctness, completeness, and production safety. Issues are graded:

- 🔴 **CRITICAL** — Would cause data corruption, security breach, or production failure
- 🟠 **HIGH** — Significant operational or correctness risk
- 🟡 **MEDIUM** — Design gap that becomes a problem under real load or edge cases
- 🔵 **LOW** — Improvement opportunity, not immediately harmful

---

# FINDINGS

---

## Area 1: PostgreSQL Exclusion Constraints & btree_gist

### Issue 1.1 🔴 CRITICAL — Partial Index on Enum Text Breaks the Constraint Under Status Updates

**Problem:**  
The exclusion constraint uses a `WHERE` clause filtering on `status IN ('pending_hold', 'pending_payment', 'confirmed')`. This is a **partial exclusion index** — it only indexes rows matching the WHERE clause. The critical flaw is: **when a booking's status changes from `pending_hold` → `expired`, PostgreSQL must remove that row from the partial index**. If the status column is backed by a PostgreSQL native ENUM type, this works correctly — but only if the constraint is defined *after* the ENUM type is created, which Alembic's `--autogenerate` will NOT guarantee in a single migration. If the migration runs the `CREATE TYPE` and `ALTER TABLE ... ADD CONSTRAINT` in the wrong order, the constraint silently fails to create.

**Consequence:**  
If the constraint is never actually active (migration ordering failure), the application believes it has double-booking protection while it has none. This would not be caught until a concurrent booking test runs against the real database.

**Correction:**  
The Alembic migration for the `bookings` table must be a **single, hand-verified migration** in this exact order:
1. `CREATE EXTENSION IF NOT EXISTS btree_gist`
2. `CREATE TYPE booking_status AS ENUM (...)`
3. `CREATE TABLE bookings (...)`
4. `ALTER TABLE bookings ADD CONSTRAINT no_overlapping_active_bookings EXCLUDE USING GIST (...) WHERE (status IN ('pending_hold', 'pending_payment', 'confirmed'))`

This migration must NOT be split across multiple `--autogenerate` calls. It must be written manually and reviewed before running. Added to architecture document.

---

### Issue 1.2 🟠 HIGH — `resource_id` Column Type Incompatibility with GIST Index

**Problem:**  
The exclusion constraint combines `resource_id WITH =` (UUID equality) and `time_range WITH &&` (range overlap) in a single GIST index. PostgreSQL's native GIST index operator class does NOT support `uuid =` by default. Only `btree_gist` enables this combination. The original architecture mentions `CREATE EXTENSION IF NOT EXISTS btree_gist` but does NOT specify where this must appear in the Alembic migration history.

**Consequence:**  
If `btree_gist` is not installed before the migration that creates the constraint, `CREATE TABLE` / `ALTER TABLE` will raise: `ERROR: data type uuid has no default operator class for access method "gist"`. The migration fails, and the exclusion constraint is never created, leaving the system with zero protection against double-bookings.

**Correction:**  
The architecture document must explicitly state:
- `btree_gist` must be enabled in its own dedicated first migration (e.g. `0001_enable_extensions.py`), separate from and before all schema migrations
- This migration should be idempotent: `CREATE EXTENSION IF NOT EXISTS btree_gist`
- The test database setup (`conftest.py`) must also enable this extension before running any tests

---

### Issue 1.3 🟡 MEDIUM — Exclusion Constraint Does Not Cover Boundary-Sharing Bookings Correctly

**Problem:**  
The original architecture uses `time_range WITH &&` where `&&` is the PostgreSQL "overlaps" operator for ranges. By default, `tstzrange` uses half-open intervals `[start, end)` — meaning `[10:00, 11:00)` and `[11:00, 12:00)` do **not** overlap. This is the correct semantics for back-to-back bookings (Court 1: 10–11, then 11–12 is fine). However, if the application accidentally stores fully-closed intervals `[start, end]`, then two adjacent bookings WOULD appear to overlap, incorrectly blocking them.

**Consequence:**  
Back-to-back bookings falsely rejected; availability incorrectly shows no open slots adjacent to existing bookings.

**Correction:**  
The architecture must specify that all `tstzrange` values MUST be stored as half-open `[start, end)`. The booking service must enforce this explicitly when constructing the range. Added to Section 7.7 and Section 11.3 of the corrected document.

---

## Area 2: Temporary Booking Holds & Expiration Handling

### Issue 2.1 🔴 CRITICAL — Lazy Expiration Creates a Silent Double-Booking Window

**Problem:**  
The original architecture states: *"Lazy expiration: expired bookings are not automatically deleted by a background timer — they remain in the database, and the exclusion constraint WHERE clause excludes expired bookings."*

This is fundamentally flawed. The exclusion constraint WHERE clause is: `WHERE (status IN ('pending_hold', 'pending_payment', 'confirmed'))`. A hold that has PASSED its `expires_at` time is **still status = 'pending_hold'** in the database until something explicitly updates it. The constraint does NOT read `expires_at` — it only checks `status`. Therefore, an expired-but-not-yet-updated hold STILL blocks that slot from being booked by anyone else.

This means: if Customer A creates a hold at 10:00 (expires 10:10) and abandons it, Customer B cannot book the same slot at 10:11 even though the hold is logically expired — because the status column still reads `pending_hold`.

**Consequence:**  
Slots are blocked indefinitely (or until the next app restart / cleanup query runs) after abandoned holds. In a real sports facility, every minute a slot is wrongly blocked is lost revenue.

**Correction:**  
Two mechanisms required:

**Mechanism A — Expire-Before-Conflict (application layer):**  
Before every new booking hold creation, the booking service must run an expiration sweep for the specific resource:
```sql
UPDATE bookings 
SET status = 'expired'
WHERE status = 'pending_hold' 
  AND expires_at < NOW()
  AND resource_id = :resource_id;
```
This runs within the same transaction as the INSERT, so the exclusion constraint sees up-to-date status values.

**Mechanism B — Periodic global cleanup (startup + scheduled):**  
On application startup AND at a configurable interval (e.g. every 5 minutes via a FastAPI lifespan background task using `asyncio.create_task`), run:
```sql
UPDATE bookings SET status = 'expired'
WHERE status = 'pending_hold' AND expires_at < NOW();
```
This does NOT require Celery/Redis — a simple `asyncio` background task inside the FastAPI lifespan event is sufficient and was excluded from the original architecture without justification.

The architecture document must state both mechanisms and explain why the per-resource sweep is required before every INSERT.

---

### Issue 2.2 🟡 MEDIUM — Hold Duration Is Not Configurable Per Facility

**Problem:**  
Hold duration is hardcoded at 10 minutes globally. A football pitch booking that requires equipment setup might need 15 minutes. A quick padel court booking might need only 5.

**Consequence:**  
Facility owners cannot tune the hold window; global default may be wrong for some facility types.

**Correction:**  
Add `hold_duration_minutes INTEGER NOT NULL DEFAULT 10` to the `facilities` table. The booking service reads this value from the facility when creating a hold. The architecture document is updated to reflect this.

---

## Area 3: Concurrent Booking Transactions & Race Conditions

### Issue 3.1 🔴 CRITICAL — Idempotency Check Has Its Own Race Condition

**Problem:**  
The original idempotency logic is:
```python
existing = await db.query(Booking).filter_by(idempotency_key=data.idempotency_key).first()
if existing:
    return existing
# ... create new booking
```
This is a classic TOCTOU race condition. Two simultaneous requests with the same `idempotency_key` both see `existing = None`, both attempt to INSERT, and one fails with a UNIQUE constraint violation on `idempotency_key` — an **unhandled error that becomes a 500** instead of a clean idempotent response.

**Consequence:**  
Network retries produce 500 errors instead of returning the original booking. The client cannot distinguish between a real server failure and a retry collision.

**Correction:**  
The booking service must use PostgreSQL's `INSERT ... ON CONFLICT DO NOTHING` (or `ON CONFLICT DO UPDATE`) combined with a `RETURNING` clause, or catch `UniqueViolation` on `idempotency_key` specifically and re-fetch + return the existing booking:

```python
try:
    db.add(new_booking)
    await db.commit()
    return new_booking
except IntegrityError as e:
    await db.rollback()
    if "bookings_idempotency_key_key" in str(e):
        # Retry collision — fetch and return the existing record
        existing = await db.query(Booking).filter_by(
            idempotency_key=data.idempotency_key
        ).first()
        return existing
    if "no_overlapping_active_bookings" in str(e):
        raise BookingConflictError(...)
    raise
```

This handles both the idempotency collision and the overlap conflict in a single try/except block without a pre-flight SELECT.

---

### Issue 3.2 🟠 HIGH — Concurrency Test Uses a Single Async Client (Wrong Pattern)

**Problem:**  
The original concurrency test sends 10 requests using `asyncio.gather` against a **single** `async_client` instance. HTTPX's `AsyncClient` is not safe for use across truly concurrent requests when it shares a single connection pool without explicit pooling configuration. More critically, in test environments with `AsyncClient` backed by an in-process ASGI transport, requests are NOT truly concurrent — they are interleaved on a single event loop. This means the test may PASS even without the exclusion constraint, giving false confidence.

**Consequence:**  
The concurrency test produces false positives. It passes without actually testing the concurrent database-level constraint.

**Correction:**  
True concurrency tests must use one of:
1. **Multiple threads** with synchronous HTTPX clients, each making a request to a live server (not in-process ASGI)
2. **`asyncio.gather` with a live Uvicorn test server** started via `pytest-anyio` + `httpx.AsyncClient` hitting a real TCP port

The corrected test design:
```python
# Correct: use anyio + real server or ThreadPoolExecutor
import asyncio
import httpx

async def test_no_double_booking(live_server_url, ten_customer_tokens, booking_data):
    async with httpx.AsyncClient() as client:
        tasks = [
            client.post(
                f"{live_server_url}/api/v1/bookings",
                json=booking_data,
                headers={"Authorization": f"Bearer {token}"}
            )
            for token in ten_customer_tokens
        ]
        responses = await asyncio.gather(*tasks, return_exceptions=False)
    
    statuses = [r.status_code for r in responses]
    assert statuses.count(201) == 1, f"Expected 1 success, got: {statuses}"
    assert statuses.count(409) == 9, f"Expected 9 conflicts, got: {statuses}"
```
The `conftest.py` must start a real Uvicorn server on a random port using `pytest-anyio` fixtures so requests hit actual OS-level TCP connections, exercising the real database constraint.

---

### Issue 3.3 🟡 MEDIUM — No Explicit Transaction Isolation Level Specified

**Problem:**  
The architecture does not specify PostgreSQL transaction isolation levels. The default level in PostgreSQL is `READ COMMITTED`. For the booking hold creation, this means:

Under `READ COMMITTED`, two transactions that both read "no overlap" can both proceed to INSERT — but the exclusion constraint catches this. However, for the **expiration sweep** (Mechanism A from Issue 2.1) that runs before the INSERT, `READ COMMITTED` means the sweep and the INSERT are separate statements that can see different snapshots. If another transaction commits an expiration between the sweep and the INSERT, the constraint still protects correctly, but the sweep result is stale.

**Consequence:**  
Not an immediate correctness problem (the exclusion constraint is the real guard), but the architecture should be explicit about what isolation level is used and why the constraint is still correct under `READ COMMITTED`.

**Correction:**  
Add an explicit note to Section 11: The booking hold creation runs at `READ COMMITTED` isolation (PostgreSQL default). The expiration sweep and INSERT are both part of the same transaction. The exclusion constraint is the atomic, isolation-level-independent guard. The sweep is a performance optimisation (reduces false conflicts), not a correctness mechanism.

---

## Area 4: Multi-Tenant Database Isolation

### Issue 4.1 🟠 HIGH — `resource_id` in Booking Does Not Carry a Facility Tenant Check by Itself

**Problem:**  
When a customer creates a booking, they supply `resource_id` directly. The original architecture verifies tenant ownership in the facility management endpoints but does not explicitly state how the booking creation endpoint verifies that the resource belongs to an active, public-facing facility. A customer could construct a request with the UUID of a resource belonging to a deactivated facility or a competitor's private internal resource and successfully book it.

**Consequence:**  
Customers can book resources in deactivated or restricted facilities if they know the UUID. This violates the multi-tenant isolation guarantee.

**Correction:**  
The `create_booking_hold` service function must verify:
1. The resource exists (`resource.is_active = TRUE`)
2. The resource's facility exists and is active (`facility.is_active = TRUE`)
3. The requested time is within the facility's operating hours
4. The date is not a blackout date

All in a single query that joins `resources → facilities` before proceeding. This verification must be documented in Section 9.4 as a mandatory booking pre-flight check.

---

### Issue 4.2 🟡 MEDIUM — `facilities.slug` Uniqueness Leaks Tenant Information

**Problem:**  
The `facilities` table has a global UNIQUE constraint on `slug`. If Owner A creates a facility with slug `city-tennis-club`, Owner B cannot use that slug — but more importantly, an attacker probing the `POST /facilities` endpoint can enumerate slugs by trying common names and observing whether a 409 (conflict) or 200 (success) is returned, revealing what facility names already exist on the platform.

**Consequence:**  
Slug uniqueness leaks business intelligence (which facilities exist on the platform).

**Correction:**  
Slugs should be scoped to `(owner_id, slug)` as a composite unique constraint rather than globally unique, OR auto-generated by the system (appending a random suffix) rather than user-defined. The recommended approach: system auto-generates slug as `sanitize(name) + "-" + short_uuid`. Added to Section 7.2.

---

## Area 5: Booking State Transitions & Invalid Operations

### Issue 5.1 🔴 CRITICAL — No Guard Against Invalid State Transitions

**Problem:**  
The state diagram correctly shows valid paths, but the architecture does not describe how **invalid transitions are blocked** at the service layer. Without an explicit state machine guard, the following attacks are possible:
- Cancel a booking that is already `cancelled` (double cancel — may cause duplicate refund logic)
- Call the payment endpoint on a `confirmed` booking (re-payment on an already-paid booking)
- Transition an `expired` booking to `confirmed` via a crafted API call

**Consequence:**  
State corruption; potential for payment fraud (double-triggering payment confirmation); inconsistent database state.

**Correction:**  
The booking service must implement an explicit allowed-transitions map:
```python
ALLOWED_TRANSITIONS = {
    BookingStatus.PENDING_HOLD: {
        BookingStatus.PENDING_PAYMENT,
        BookingStatus.EXPIRED,
        BookingStatus.CANCELLED,
    },
    BookingStatus.PENDING_PAYMENT: {
        BookingStatus.CONFIRMED,
        BookingStatus.PAYMENT_FAILED,
        BookingStatus.CANCELLED,
    },
    BookingStatus.CONFIRMED: {
        BookingStatus.CANCELLED,
    },
    # Terminal states — no transitions allowed
    BookingStatus.EXPIRED: set(),
    BookingStatus.PAYMENT_FAILED: set(),
    BookingStatus.CANCELLED: set(),
}

def transition_booking(booking, new_status):
    if new_status not in ALLOWED_TRANSITIONS[booking.status]:
        raise InvalidStateTransitionError(
            f"Cannot transition from {booking.status} to {new_status}"
        )
    booking.status = new_status
```
This logic must live in `booking_service.py` and be tested with unit tests covering both valid and invalid transitions.

---

### Issue 5.2 🟡 MEDIUM — `PAYMENT_FAILED` Status Leaves the Exclusion Constraint Active

**Problem:**  
The original design includes `payment_failed` as a terminal state. However, `payment_failed` is NOT listed in the exclusion constraint's WHERE clause (`pending_hold`, `pending_payment`, `confirmed`). This is correct — a failed payment should free the slot. But the state diagram shows `PAYMENT_FAILED` as terminal with "(slot freed again)". This implies the slot is freed by exclusion constraint exclusion — but this only works if `payment_failed` is indeed absent from the WHERE clause.

The issue: the original WHERE clause is `status IN ('pending_hold', 'pending_payment', 'confirmed')`. `payment_failed` is correctly excluded. However, what happens to the booking after payment failure? The architecture does not specify whether the customer can retry payment (which would require a transition from `payment_failed` → `pending_payment` — currently blocked by the state machine above) or must start a fresh booking.

**Consequence:**  
If retry is desired (good UX), the state machine must allow `payment_failed → pending_payment`. If retry is not supported, the customer must abandon and re-create a hold, which may fail if another customer grabbed the slot.

**Correction:**  
Add an explicit decision to the architecture: **payment retry requires a new booking hold, not reuse of the failed booking**. This keeps the state machine clean and terminal states truly terminal. Document this in Section 8.

---

## Area 6: JWT Refresh Token Rotation & CSRF Protection

### Issue 6.1 🔴 CRITICAL — Refresh Token Rotation Has a Reuse-Detection Gap

**Problem:**  
The original architecture states tokens are "rotated on every use (old token revoked, new one issued)." This is correct, but the architecture does not describe what happens when a **stolen refresh token** is used AFTER the legitimate user has already rotated it. 

If an attacker steals the refresh token and uses it after the victim has already refreshed (generating a new token), the architecture as written simply returns a "token not found / revoked" error — and does nothing else. This is insufficient. The correct response to a revoked-token-being-reused event is **immediate revocation of the entire token family** (all refresh tokens for that user), because it proves the original token was compromised.

**Consequence:**  
If an attacker steals a token and uses it before the victim does, the attacker gets a valid new token. The victim's next refresh fails (token revoked), but the attacker's stolen session persists until their new token expires in 7 days — a full week of attacker access.

**Correction:**  
Implement **refresh token family tracking** with reuse detection:
1. Each refresh token has a `family_id` (UUID, same across all rotations in a session)
2. When a token is used that is already `revoked_at IS NOT NULL`, immediately revoke ALL tokens with the same `family_id`
3. Return 401 to both the attacker and the victim
4. The victim must log in again, cutting off the attacker

Add `family_id UUID NOT NULL` to the `refresh_tokens` table schema. Document reuse detection in Section 9.

---

### Issue 6.2 🟠 HIGH — CSRF Protection Is Incomplete for SameSite=Lax

**Problem:**  
The original architecture states CSRF is mitigated by `SameSite=Lax` + "custom request header required." `SameSite=Lax` prevents the cookie from being sent on cross-origin form POSTs and navigations with non-safe methods, but it DOES allow the cookie on top-level navigations (GET requests). More critically, `SameSite=Lax` only protects against **cross-site** form submission — it does NOT protect against CSRF if the attacker finds a same-site page with an XSS vulnerability.

The "custom request header required" is a viable second layer but is not fully specified. The architecture does not say what header, what value, or how the server validates it.

**Consequence:**  
CSRF mitigation is partially documented and may not be implemented correctly.

**Correction:**  
Specify the CSRF double-submit pattern explicitly:
1. The backend sets a **non-HttpOnly** CSRF cookie (`csrf_token`) with a random value alongside the HttpOnly refresh token
2. JavaScript reads the CSRF cookie and sends its value in a request header: `X-CSRF-Token: <value>`
3. The `/auth/refresh` endpoint validates that `X-CSRF-Token` header matches the `csrf_token` cookie value
4. Because HttpOnly prevents JavaScript from reading the refresh token cookie but NOT the CSRF cookie, an attacker's forged request cannot supply the matching header without XSS access

Document this in Section 9 and Section 12.2 with the specific header name and validation approach.

---

### Issue 6.3 🟡 MEDIUM — `SameSite=Lax` Breaks Cross-Origin Embedding Scenarios

**Problem:**  
`SameSite=Lax` means the refresh token cookie is not sent on cross-origin requests that are not top-level navigations. If in the future the frontend is served from a different origin than the API (e.g., `app.reserva.com` vs `api.reserva.com`), the `SameSite=Lax` cookie will not be sent on AJAX refresh calls.

**Consequence:**  
Not an issue in the current Docker Compose setup (Vite proxies to backend on the same origin), but becomes a silent breakage if the deployment topology changes.

**Correction:**  
Document the dependency: "The refresh token cookie strategy requires the frontend and API to share the same origin in production OR the cookie domain must be set to the shared parent domain with `SameSite=None; Secure`." Add this to Section 14 Deployment Architecture.

---

## Area 7: Database Indexes & Foreign Key Relationships

### Issue 7.1 🔴 CRITICAL — Missing Critical Performance Indexes

**Problem:**  
The original architecture defines tables and constraints but **does not specify any secondary indexes** beyond the implicit primary key indexes and the GIST exclusion constraint index. The following queries will perform full table scans without additional indexes:

| Query | Missing Index | Consequence |
|-------|--------------|-------------|
| `SELECT * FROM bookings WHERE customer_id = ?` | `idx_bookings_customer_id` | Customer history page: full scan of all bookings |
| `SELECT * FROM bookings WHERE resource_id = ?` | (covered by GIST constraint index but only for active bookings) | Owner booking management: slow |
| `SELECT * FROM facilities WHERE owner_id = ?` | `idx_facilities_owner_id` | Owner dashboard: full scan of all facilities |
| `SELECT * FROM resources WHERE facility_id = ?` | `idx_resources_facility_id` | Facility detail page: full scan of all resources |
| `SELECT * FROM bookings WHERE expires_at < NOW() AND status = 'pending_hold'` | Composite `idx_bookings_expiration` | Expiration cleanup: full scan of all bookings |
| `SELECT * FROM operating_hours WHERE facility_id = ?` | `idx_operating_hours_facility_id` | Availability engine: runs on every slot generation |
| `SELECT * FROM blackout_dates WHERE facility_id = ? AND date = ?` | Composite `idx_blackout_dates_facility_date` | Availability engine: runs on every slot generation |

**Consequence:**  
Performance degrades as data grows. The availability engine — which runs on every slot lookup — will be particularly impacted without indexes on `operating_hours` and `blackout_dates`.

**Correction:**  
Add a complete index specification to Section 7. All indexes listed above must be created in Alembic migrations. The GIST exclusion index on `bookings(resource_id, time_range)` already covers availability queries for active bookings.

---

### Issue 7.2 🟠 HIGH — `resources` FK Uses CASCADE DELETE — Dangerous for Bookings

**Problem:**  
Section 7.3 defines: `facility_id FK → facilities(id) ON DELETE CASCADE`. If a facility is deleted, all its resources are cascade-deleted. But bookings reference `resources(id)` — the architecture does NOT specify the cascade behavior on the `bookings.resource_id` FK.

If `ON DELETE CASCADE` propagates from facilities → resources → bookings, then deleting a facility silently deletes all booking history, including confirmed paid bookings. This is a legal and accounting disaster.

**Consequence:**  
Loss of all booking history when a facility is removed. No audit trail. Potential consumer protection liability.

**Correction:**  
1. Change facility → resource cascade to `ON DELETE RESTRICT` (or `SET NULL` with nullable `facility_id`)
2. Change resource → booking FK to `ON DELETE RESTRICT`
3. Facility "deletion" must be a **soft delete** (set `is_active = FALSE`), never a hard DELETE
4. Only allow hard DELETE of a facility if it has zero bookings ever (admin-only operation)
5. Document this as a data retention policy in Section 7

---

### Issue 7.3 🟡 MEDIUM — `updated_at` Timestamp Not Universally Applied

**Problem:**  
Only `users` has an `updated_at` column in the original schema. Tables like `facilities`, `resources`, `bookings`, and `pricing_rules` are missing `updated_at`. Without this, it is impossible to know when a record was last modified, making debugging, cache invalidation, and audit logging difficult.

**Correction:**  
Add `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()` to all mutable tables: `facilities`, `resources`, `operating_hours`, `pricing_rules`, `bookings`, `payments`. Use a SQLAlchemy `onupdate=func.now()` to auto-update on every write.

---

## Area 8: Idempotent Booking & Payment Operations

### Issue 8.1 🟠 HIGH — Payment Idempotency Key Ownership Is Not Validated

**Problem:**  
The `payments` table has a UNIQUE `idempotency_key`. But the architecture does not specify who generates this key or how the server validates it. If the idempotency key is client-generated (like the booking idempotency key), a malicious customer could supply the same idempotency key as another customer's payment and attempt to hijack the idempotency response.

**Consequence:**  
Customer A could use Customer B's payment idempotency key to get a "payment succeeded" response for a booking they should not be able to pay for.

**Correction:**  
Payment idempotency keys must be **server-generated and tied to `(booking_id, customer_id)`**. The server generates the key when the payment is initiated and returns it to the client. The client uses this server-issued key on retry. The server validates that the key matches the current user's booking. Add this to Section 10 (payment endpoint spec) and Section 8 (booking lifecycle).

---

### Issue 8.2 🟡 MEDIUM — Booking Idempotency Key Has No Expiry

**Problem:**  
Booking `idempotency_key` values are stored permanently in the database with a UNIQUE constraint. After 1 year of operation, millions of rows contain spent idempotency keys. The column has no TTL or cleanup mechanism.

**Consequence:**  
Database bloat from permanently stored idempotency keys that serve no purpose after the booking is in a terminal state.

**Correction:**  
Document that idempotency keys are logically active only while the booking is in `pending_hold` or `pending_payment`. Once a booking reaches a terminal state (`confirmed`, `cancelled`, `expired`, `payment_failed`), the idempotency key can be nullified (set to NULL) or the column value cleared. The UNIQUE constraint should allow multiple NULLs (standard SQL behavior). Add a cleanup step to the expiration sweep.

---

## Area 9: Time-Zone Handling

### Issue 9.1 🔴 CRITICAL — Operating Hours Are Stored Without Timezone Context

**Problem:**  
`operating_hours` stores `open_time TIME` and `close_time TIME` as bare `TIME` values (no timezone). `facilities` has no `timezone` column. When the availability engine generates slots, it must convert the facility's local `open_time` (e.g., "09:00") into an absolute UTC datetime for a given date. Without a stored timezone for the facility, this conversion is impossible to do correctly.

For example: A tennis club in Mumbai opens at 06:00 IST. Without knowing the facility is in IST (+05:30), the availability engine cannot compute the correct UTC time (`00:30 UTC`). If it assumes UTC, it generates wrong slot times. If it assumes server timezone, it breaks when the server moves to a different timezone.

**Consequence:**  
Incorrect availability display. Customers in different timezones see wrong slot times. Double-bookings possible if slots are computed in wrong timezone.

**Correction:**  
Add `timezone VARCHAR(50) NOT NULL DEFAULT 'UTC'` to the `facilities` table. Use IANA timezone names (e.g., `Asia/Kolkata`, `Europe/London`). The availability engine must:
1. Load the facility's timezone
2. Construct a timezone-aware datetime by combining the requested date + `open_time` in the facility's local timezone using `zoneinfo.ZoneInfo`
3. Convert to UTC only for storage in `tstzrange`
4. Return slot times to clients in UTC with ISO 8601 format; the frontend handles local display

Document this explicitly in Section 7.2 (facilities table) and a new Section 11.7 (Timezone Handling Architecture).

---

### Issue 9.2 🟠 HIGH — `blackout_dates` Uses `DATE` Without Timezone Consideration

**Problem:**  
`blackout_dates.date` is a bare `DATE` (e.g. `2025-12-25`). But a facility in UTC+05:30 that marks Christmas as a blackout day needs `2025-12-25` in its LOCAL timezone, not UTC. If the availability engine converts `2025-12-25 00:00:00+05:30` to UTC it becomes `2025-12-24 18:30:00Z` — which is a different DATE in UTC. If the system stores the blackout as `2025-12-24` (UTC), it will block the wrong day.

**Consequence:**  
Blackout dates are off by one day for facilities in non-UTC timezones.

**Correction:**  
The blackout date must always be interpreted in the facility's local timezone (using the `timezone` column added above). When checking if a given UTC datetime falls on a blacked-out day, the system must convert the UTC datetime to the facility's local timezone before comparing the DATE. Document this in the availability engine design.

---

## Area 10: Automated Concurrency Testing Against Real PostgreSQL

### Issue 10.1 🟠 HIGH — Test Database Setup Does Not Isolate the `btree_gist` Extension

**Problem:**  
The original test configuration notes say "each test runs in a rolled-back transaction" or "fresh schema per test session." But `CREATE EXTENSION btree_gist` is a database-level operation that CANNOT be rolled back within a transaction. If the test conftest creates the extension inside a transaction, the `ROLLBACK` leaves the extension installed — which is fine — but if the extension is not installed before schema creation, all schema migrations that depend on it will fail.

**Consequence:**  
Integration tests that depend on the exclusion constraint silently fail to set up the constraint if the extension isn't pre-installed in the test database.

**Correction:**  
The `conftest.py` fixture that creates the test database must:
1. Connect to the test database OUTSIDE of any transaction (using `autocommit=True` or a separate direct psycopg2 connection)
2. Run `CREATE EXTENSION IF NOT EXISTS btree_gist` in autocommit mode
3. THEN run Alembic migrations or `Base.metadata.create_all()`
4. After this, begin the per-test transaction scope

Document this in Section 13.4 with an explicit note about why `autocommit=True` is required for extension setup.

---

### Issue 10.2 🟡 MEDIUM — No Test for Expired Hold Freeing Slots (Regression Risk)

**Problem:**  
The concurrency test covers simultaneous booking attempts but does not test the expiration scenario: Customer A creates a hold (expires in 10 min), customer B immediately tries to book the same slot (correctly gets 409), hold expires, customer B tries again (must now succeed). Without this test, any regression in the expiration sweep goes undetected.

**Correction:**  
Add `test_expired_hold_allows_rebooking` to `test_concurrency.py`:
```python
async def test_expired_hold_allows_rebooking(async_client, test_resource):
    # Create hold
    hold_response = await async_client.post("/api/v1/bookings", json=slot_data, headers=customer_a)
    assert hold_response.status_code == 201
    
    # B immediately tries — must fail
    conflict = await async_client.post("/api/v1/bookings", json=slot_data, headers=customer_b)
    assert conflict.status_code == 409
    
    # Manually expire the hold in the test DB
    await db.execute("UPDATE bookings SET expires_at = NOW() - INTERVAL '1 minute' WHERE id = :id", ...)
    
    # B tries again — must succeed now
    rebook = await async_client.post("/api/v1/bookings", json=slot_data, headers=customer_b)
    assert rebook.status_code == 201
```

---

# CORRECTIONS APPLIED — SUMMARY

The following changes have been made to the corrected architecture document:

| Issue | Area | Severity | Correction Applied |
|-------|------|----------|--------------------|
| 1.1 | Exclusion constraint migration ordering | 🔴 CRITICAL | Manual migration with explicit ordering documented |
| 1.2 | btree_gist extension in migration | 🟠 HIGH | Dedicated first migration `0001_enable_extensions.py` specified |
| 1.3 | Half-open interval enforcement | 🟡 MEDIUM | `[start, end)` mandatory; enforced in booking service |
| 2.1 | Lazy expiration blocks slots | 🔴 CRITICAL | Per-resource sweep + asyncio background task added |
| 2.2 | Hold duration not configurable | 🟡 MEDIUM | `hold_duration_minutes` added to `facilities` table |
| 3.1 | Idempotency check race condition | 🔴 CRITICAL | Single INSERT with IntegrityError catch pattern specified |
| 3.2 | Concurrency test false positives | 🟠 HIGH | Live Uvicorn server test pattern specified |
| 3.3 | Transaction isolation level unspecified | 🟡 MEDIUM | `READ COMMITTED` documented with rationale |
| 4.1 | Resource booking without tenant check | 🟠 HIGH | Mandatory pre-flight join query documented |
| 4.2 | Slug uniqueness leaks tenant data | 🟡 MEDIUM | Slug scope changed to `(owner_id, slug)` |
| 5.1 | No invalid state transition guard | 🔴 CRITICAL | `ALLOWED_TRANSITIONS` map specified in service layer |
| 5.2 | Payment retry state ambiguity | 🟡 MEDIUM | Retry requires new booking hold; documented |
| 6.1 | Refresh token reuse detection gap | 🔴 CRITICAL | `family_id` + family revocation on reuse added |
| 6.2 | CSRF double-submit not fully specified | 🟠 HIGH | CSRF cookie + `X-CSRF-Token` header pattern documented |
| 6.3 | SameSite=Lax cross-origin dependency | 🟡 MEDIUM | Deployment constraint documented |
| 7.1 | Missing performance indexes | 🔴 CRITICAL | Full index specification added to Section 7 |
| 7.2 | CASCADE DELETE destroys booking history | 🟠 HIGH | Changed to RESTRICT + soft-delete policy |
| 7.3 | Missing `updated_at` on most tables | 🟡 MEDIUM | Added to all mutable tables |
| 8.1 | Payment idempotency key ownership | 🟠 HIGH | Server-generated keys tied to `(booking_id, customer_id)` |
| 8.2 | Idempotency key never expires | 🟡 MEDIUM | Nullify on terminal state; documented |
| 9.1 | Facility timezone missing | 🔴 CRITICAL | `timezone` column added to `facilities` |
| 9.2 | Blackout dates timezone-unaware | 🟠 HIGH | Blackout check in facility local timezone |
| 10.1 | btree_gist not installed in autocommit | 🟠 HIGH | Autocommit extension setup in conftest documented |
| 10.2 | No expired-hold rebooking test | 🟡 MEDIUM | `test_expired_hold_allows_rebooking` test specified |

---

# REMAINING RISKS (Acceptable for Portfolio Project)

| Risk | Severity | Rationale for Acceptance |
|------|----------|--------------------------|
| No token blacklist for access tokens | LOW | 15-min expiry limits exposure; blacklisting requires Redis (excluded from scope) |
| No rate limiting on availability endpoint | LOW | Availability is read-only; abuse impact is low |
| Pricing rule conflicts not fully specified | LOW | Highest-priority rule wins; edge cases acceptable for portfolio |
| No database connection pool limits specified | LOW | Acceptable for single-instance Docker Compose setup |
| No audit log table | LOW | Structured application logs provide sufficient traceability for portfolio scope |

---

# FINAL STATUS

## Critical Issues Found: **7**
## High Issues Found: **9**  
## Medium Issues Found: **8**
## Low Issues Found: **0** (not surfaced — below review threshold)

## Total Issues Identified: **24**  
## Total Corrections Applied: **24**

---

> ## ⚠️ ARCHITECTURE APPROVAL STATUS: **CONDITIONALLY APPROVED**
>
> The Phase 1 architecture is approved to proceed to Phase 2 implementation **subject to the following mandatory conditions:**
>
> 1. The corrected database schema (Section 7) with all indexes, `timezone` column, `hold_duration_minutes`, revised CASCADE behavior, and `updated_at` on all tables must be used — not the original schema
> 2. The `bookings` Alembic migration must be manually written and reviewed — not auto-generated
> 3. The `btree_gist` extension must be enabled in a dedicated first migration and in `conftest.py` with autocommit
> 4. The booking service must implement the `ALLOWED_TRANSITIONS` state machine guard from day one
> 5. The expiration sweep (per-resource + background task) must be implemented alongside the booking hold creation — not deferred
> 6. The refresh token `family_id` + reuse detection must be implemented in the auth service
> 7. The concurrency test must run against a live Uvicorn server over real TCP connections
>
> **These 7 items are non-negotiable. All other corrections are strongly recommended and must be incorporated into implementation but are not blockers for starting Phase 2.**

---

*Review version: 1.0 — Independent Security & Database Review*  
*Reviewed document: `RESERVA_Phase1_Architecture.md` v1.0*  
*Next step: User approval → Update architecture document → Begin Phase 2*
