# RESERVA — Smart Sports Facility Booking & Management Platform
# Phase 1: Final Architecture Amendment Report (v2.7 Webhook Architecture Amendments Applied)

> **Document Version:** 2.7  
> **Source Documents:** `RESERVA_Phase1_Architecture_v2.md` (v2.7), `RESERVA_Phase1_CorrectionReport.md` (v2.7), `RESERVA_Phase1_FinalVerification.md` (v2.7)  
> **Prepared by:** Principal Systems Architect & Security Specialist  
> **Workspace:** `c:\Users\ASUS\Desktop\3rd_resume_project_Project Reserva`  
> **Status:** Version 2.6 Amendments Applied — 100% Self-Contained — Approved for Independent Review  


---

## Executive Summary

Following the independent adversarial verification of the Reserva Phase 1 Architecture (documented in `RESERVA_Phase1_FinalVerification.md`), the architecture received a verdict of **NOT APPROVED** pending four targeted amendments to resolve race conditions, data isolation gaps, webhook idempotency flaws, and daylight saving time anomalies.

During the final architectural review, four targeted refinements (v2.2 Patches) were formalized to eliminate residual edge-case vulnerabilities:
1. **Refresh Token Rotation Out-of-Order Cookie Safety**: Handling multi-tab race conditions where the successor is already rotated, and omitting `Set-Cookie` headers on grace-window responses to prevent older responses from overwriting newer cookies.
2. **Permanent Customer-Scoped Idempotency & Savepoint Recovery**: Retaining keys permanently scoped to `(customer_id, idempotency_key)`, eliminating the key-nullification flaw, and using SQLAlchemy nested transactions (SAVEPOINT) to safely recover from database `IntegrityError` collisions.
3. **Atomic Payment Webhook Claiming**: Replacing check-then-insert with PostgreSQL `INSERT ... ON CONFLICT DO NOTHING RETURNING id`, ensuring single-execution guarantees and failure rollback.
4. **Daylight Saving Time Operating Boundary Validation**: Explicit validation and resolution for nonexistent (Spring-Forward gap shift) and ambiguous (Fall-Back fold selection) local facility operating hours.

This report documents the exact specification of these four finalized amendments as codified into `RESERVA_Phase1_Architecture_v2.md` (v2.2).

---

## 1. AMENDMENT 1 — Refresh Token Rotation Race Condition & Cookie Protection

### 1.1 Original Defect & Multi-Tab Edge Cases
In Architecture v2.0 (§9.2), token rotation strictly mandated that presenting any token with `revoked_at IS NOT NULL` constituted an active token theft event, instantly revoking all tokens sharing the session's `family_id`. 

In real-world web applications, users frequently have multiple browser tabs open simultaneously, or client-side caching libraries (such as TanStack Query) fire concurrent background queries that encounter a 15-minute access token expiration at the exact same millisecond. Both tabs simultaneously send `POST /auth/refresh` presenting the same valid refresh token $R_1$. Furthermore:
- **Cascaded Rotations ($R_1 \to R_2 \to R_3$):** If Tab 1 rotates $R_1 \to R_2$, and immediately triggers another query rotating $R_2 \to R_3$, Tab 2 presenting $R_1$ within its 30s window would look up $R_2$ and find it already revoked.
- **Out-of-Order HTTP Responses:** If Tab 1's request takes 150ms and Tab 2's grace request takes 50ms, or if network packets arrive out-of-order, Tab 2's response might set an older refresh token cookie in the browser jar, overwriting Tab 1's newer token.

### 1.2 Exact Architectural Correction (v2.2)
The refresh token subsystem in §7.9, §7.10, §9.1, and §9.2 has been finalized with four interlocking mechanisms:

1. **Row-Level Serialization**: Refresh token lookup acquires an exclusive row-level lock:
   ```sql
   SELECT * FROM refresh_tokens WHERE token_hash = :hash FOR UPDATE;
   ```
   This serializes concurrent rotation attempts at the database engine level.

2. **Successor Pointer & Active Family Head Resolution**:
   - Schema includes `replaced_by_id UUID REFERENCES refresh_tokens(id)` indexed via `idx_refresh_tokens_replaced_by_id`.
   - When token $R_1$ is rotated, it points to successor $R_2$.
   - **Cascaded Succession**: If a presented revoked token's successor $R_2$ has itself already been rotated ($R_2 \to R_3$), the server does not fail. Instead, it queries the active, unrevoked head of the family:
     ```sql
     SELECT * FROM refresh_tokens 
     WHERE family_id = :family_id AND revoked_at IS NULL 
     ORDER BY created_at DESC LIMIT 1;
     ```
     The server uses this active head to mint a new short-lived access token for the client.

3. **30-Second Rotation Grace Window**:
   - **Within Grace Window (`NOW() - revoked_at <= 30 seconds`)**: Recognized as a concurrent multi-tab race. The server returns `{ "access_token": new_jwt }` without revoking the family.
   - **Outside Grace Window (`NOW() - revoked_at > 30 seconds`)**: Flagged as genuine malicious token replay. The server immediately executes family-wide revocation:
     ```sql
     UPDATE refresh_tokens 
     SET revoked_at = NOW() 
     WHERE family_id = :family_id AND revoked_at IS NULL;
     ```

4. **Out-of-Order Cookie Overwrite Protection**:
   - When a fresh rotation executes (Token was active), the server sets `Set-Cookie: refresh_token=<new_token>; HttpOnly; Secure; SameSite=Lax`.
   - **When handling a grace-window replay (Token was already revoked)**, the server returns the new `access_token` in the JSON response body but **EXPLICITLY OMITS the `Set-Cookie: refresh_token` header**.
   - **Why this is critical:** Omitting the cookie on grace responses ensures that older out-of-order responses cannot overwrite newer cookies in the client's browser, preserving session integrity across any number of concurrent tabs.

---

## 2. AMENDMENT 2 — Permanent Customer Idempotency & Savepoint Recovery

### 2.1 Original Defect & Nullification Flaw
In Architecture v2.0, two severe flaws existed:
1. **Global Idempotency Collision & IDOR:** Idempotency keys were globally scoped. Customer B could submit Customer A's key and view Customer A's booking.
2. **Key Nullification Flaw:** v2.0 proposed setting `idempotency_key = NULL` when a booking transitioned to a terminal state (`confirmed`, `cancelled`, `expired`). Nulling the key destroyed idempotency: any subsequent retry of the original request no longer found the existing record, causing the system to process the request again as a new transaction.
3. **Database Driver Abort on Error:** In asyncpg / SQLAlchemy, catching a unique constraint violation puts the transaction into an `IN_ERROR` state. Issuing a subsequent SELECT without transaction recovery causes the driver to raise `current transaction is aborted, commands ignored until end of transaction block`.

### 2.2 Exact Architectural Correction (v2.2)
The idempotency engine in §6, §7.7, §7.10, §11.3, and §11.6 has been completely redesigned:

1. **Customer-Scoped Uniqueness**:
   - Schema defines a composite unique index:
     ```sql
     CREATE UNIQUE INDEX idx_bookings_customer_idempotency 
     ON bookings (customer_id, idempotency_key);
     ```
   - Customer A's key namespace is completely isolated from Customer B's key namespace. Cross-customer collisions are structurally impossible.

2. **Permanent Key and Fingerprint Preservation**:
   - The proposal to nullify `idempotency_key` has been **completely removed**.
   - `idempotency_key` and canonical `request_hash` (`sha256(customer_id:resource_id:start:end)`) are **permanently retained** for the full lifetime of the booking record.
   - **Retention Policy:** Records are preserved in the primary database for an active operational window of 30 days, after which completed bookings may be archived to cold storage.

3. **RFC 9457 Equivalence & Replay Behavior**:
   - When an incoming request collides on `(customer_id, idempotency_key)`:
     - If `existing.request_hash == incoming_hash`: The server safely replays the original response (HTTP 200/201) with the existing booking entity.
     - If `existing.request_hash != incoming_hash`: The server rejects the request with HTTP 422 Unprocessable Entity (`"Idempotency key already used with different request parameters"`).

4. **SQLAlchemy SAVEPOINT Transaction Recovery**:
   - To prevent asyncpg transaction abortion upon constraint violation, `create_booking_hold` wraps the initial INSERT in a **SAVEPOINT** using `async with db.begin_nested():`.
   - If `IntegrityError` is raised, SQLAlchemy automatically rolls back only the savepoint. The outer transaction remains healthy, allowing the application to safely query `select(Booking)` to retrieve the existing record without driver crashes.

---

## 3. AMENDMENT 3 — Atomic Payment Webhook Claiming & Deduplication

### 3.1 Original Defect & Check-Then-Insert Race Condition
In Architecture v2.0/v2.1, webhook deduplication used a check-then-insert sequence:
```python
existing = await db.execute(select(PaymentEvent).where(provider_event_id=event_id))
if existing: return {"status": "already_processed"}
db.add(PaymentEvent(...))
```
This pattern contains a classic Time-of-Check to Time-of-Use (TOCTOU) race condition: two concurrent deliveries of the same webhook both check `payment_events`, both find nothing, and both proceed to row-lock the booking and attempt duplicate processing or raise unhandled unique constraint errors. Furthermore, failure rollback was not clearly specified.

### 3.2 Exact Architectural Correction (v2.2)
The webhook subsystem in §6, §7.8b, §7.10, and §10 replaces check-then-insert with **Atomic Event Claiming**:

1. **Atomic Event Claim via PostgreSQL `INSERT ... ON CONFLICT DO NOTHING`**:
   ```python
   claim_stmt = (
       pg_insert(PaymentEvent)
       .values(
           payment_id=payment.id,
           provider_event_id=provider_event_id,
           event_type=event_type,
           payload=payload,
       )
       .on_conflict_do_nothing(index_elements=["provider_event_id"])
       .returning(PaymentEvent.id)
   )
   claimed_event_id = (await db.execute(claim_stmt)).scalar_one_or_none()
   ```

2. **Single-Execution Guarantee**:
   - If `claimed_event_id IS NULL`: The event was already claimed by an earlier or concurrent request. The endpoint **immediately returns HTTP 200 OK `{"status": "already_processed"}`** without performing any row locking or executing business logic.
   - If `claimed_event_id IS NOT NULL`: This request has exclusively claimed the event and proceeds to row-lock the target booking (`with_for_update()`) and execute state transitions.

3. **Transaction Rollback on Failure**:
   - The event claim and booking state updates run in the **same database transaction**.
   - If downstream processing fails (e.g. database timeout or transient external service error), `await db.rollback()` rolls back both the booking update **and the event claim**. This ensures the provider event is not falsely marked as processed, allowing subsequent webhook retries from the payment gateway to re-claim and succeed.

4. **Out-of-Order Webhook Delivery Protection**:
   - If a `payment.failed` event arrives for a booking that is already `CONFIRMED` (out-of-order network arrival), the system logs a high-severity security alert and commits with status `"dispute_flagged"`, strictly preventing automated cancellation of a confirmed customer slot.

---

## 4. AMENDMENT 4 — Daylight Saving Time Monotonic UTC Stepping & Operating Boundary Validation

### 4.1 Original Defect & Boundary Ambiguities
In Architecture v2.0, local operating hours were converted using `datetime.replace(tzinfo=tz)`. Across DST transitions, this caused dropped inventory (Fall-Back fold=0 default) and invalid timestamps (Spring-Forward gap).

In Architecture v2.1, monotonic UTC stepping was introduced, but resolving the facility's local `open_time` and `close_time` on transition days lacked explicit rules for how nonexistent and ambiguous local operating hours are validated and normalized before UTC conversion.

### 4.2 Exact Architectural Correction (v2.2)
The availability engine architecture in §11.9 specifies strict **Operating Boundary Validation & Monotonic UTC Stepping**:

1. **Operating Boundary Normalization Policy**:
   - **Spring-Forward Transition (23-Hour Day Gap)**:
     - Local clock springs forward (e.g. 01:59:59 jumps to 03:00:00). Local times in 02:00:00–02:59:59 do not physically exist.
     - **Normalization Rule**: If configured `open_time` or `close_time` falls into the nonexistent gap, `normalize_local_boundary` shifts the boundary forward to the first valid physical instant following the gap (e.g. `03:00:00` local).
   - **Fall-Back Transition (25-Hour Day Fold)**:
     - Local clock falls back (e.g. 01:59:59 repeats back to 01:00:00). Local times in 01:00:00–01:59:59 occur twice.
     - **Normalization Rule**:
       - Opening boundary (`open_time`) is assigned **`fold=0`** (earliest physical instant, daylight offset) to ensure the facility opens on schedule at the first occurrence.
       - Closing boundary (`close_time`) is assigned **`fold=1`** (latest physical instant, standard offset) to ensure the facility remains open through the full duration.
   - **Overnight Schedules**: If `close_time < open_time`, closing occurs on `target_date + timedelta(days=1)` with independent boundary validation. Equal times (`open_time == close_time`) when open are strictly prohibited by check constraint and API validation (24h facilities use `00:00:00` to `23:59:59`).

2. **Monotonic UTC Stepping Engine**:
   - The opening and closing bounds are converted to absolute UTC physical instants `start_utc` and `end_utc`.
   - The generator steps forward monotonically in UTC increments: `current_utc += slot_delta`.
   - Because UTC physical time has no gaps, no repeated hours, and strictly 3600 seconds per hour, the engine produces exactly 23 hours of physical slots on Spring-Forward days and 25 hours on Fall-Back days without missing or duplicate slots.

---

## 5. VERSION 2.3 TARGETED AMENDMENTS

### 5.1 Amendment 5 — Booking Lifecycle Diagram Idempotency Preservation (§8.1)
- **Defect:** Section 8.1 state diagram contained annotations stating idempotency keys are set to NULL on terminal transitions (`EXPIRED`, `CANCELLED`).
- **Correction:** Removed all NULL annotations. Updated diagram boxes to explicitly state: `(slot freed; key & hash permanently preserved)`. Complete consistency established with state machine in §8.2 and idempotency architecture in §11.6.

### 5.2 Amendment 6 — Operating Hours Constraint & Overnight Resolution (§7.4, §11.9)
- **Defect:** Contradiction between §7.4 `close_time > open_time` constraint and §11.9 overnight schedules (`close_time < open_time`). Equal times and overnight DST boundary validation were undefined.
- **Correction:** Replaced constraint with `CONSTRAINT chk_operating_hours_valid CHECK (is_closed = TRUE OR open_time != close_time)`. Prohibited equal opening and closing times when open (0-duration interval, HTTP 422). Specified closing date increment (`close_date = target_date + 1` when `close_time < open_time`). Specified independent DST boundary validation for opening and closing dates.

### 5.3 Amendment 7 — Active Idempotency Retention & Cold-Storage Archival Tombstones (§7.7, §7.7b, §7.10, §11.6)
- **Defect:** Ambiguity between permanent retention in `bookings` and a 30-day operational retention window. Cold storage archival mechanism was unspecified.
- **Correction:** Formalized two-tier policy: Active operational database retention is permanent (`ON DELETE RESTRICT`) with `UNIQUE (customer_id, idempotency_key)`. Enterprise cold-storage archival (>365 days) moves rows to archive and inserts an entry into `idempotency_tombstones` (`(customer_id, idempotency_key) UNIQUE`), preventing key reuse eternally and replaying `status: archived` on retries.

### 5.4 Amendment 8 — Architecture Document Completeness & Elimination of Placeholders (§1–§5, §10, §12–§15)
- **Defect:** Presence of placeholder text referencing v1.0 ("see original", "unchanged from v1.0", missing PRD, FR/NFRs, folders, endpoint tables, milestone details).
- **Correction:** Expanded all 15 sections to full self-contained specifications: complete PRD, complete FRs/NFRs, complete architecture diagrams and data flows, full frontend and backend directory trees, full API tables for facilities, resources, bookings, analytics, and admin, complete security matrices, full Playwright specs, complete Docker Compose YAML, and detailed descriptions for all 9 development milestones.

### 5.5 Amendment 9 — Payment Events Schema Nullability & Webhook Pre-Association Consistency (§6, §7.8b, §10)
- **Defect:** Schema nullability of `payment_events.payment_id` was inconsistent, and webhook handler used an extra post-insert update.
- **Correction:** Formally declared `payment_events.payment_id` as `UUID NULLABLE FK → payments(id) ON DELETE CASCADE`. Webhook handler in §10 locks booking and payment first with `FOR UPDATE`, then executes atomic claim `INSERT ... ON CONFLICT (provider_event_id) DO NOTHING RETURNING id` with `payment_id=payment.id` directly upon insert.

---



---

## 5b. Final Architectural Amendments (v2.4 Final Corrections)

### 5b.1 AMENDMENT 10 — Global Idempotency Guarantee via Unified Registry & Zero-Race Archival
- **Defect Addressed**: The v2.3 design enforced idempotency via separate unique constraints across `bookings` and `idempotency_tombstones`. During enterprise cold-storage archival (>365d), removing an active booking before creating a tombstone created a critical race window where concurrent retries could execute duplicate bookings.
- **Specification**: Eliminated the dual-constraint design. Introduced a single, permanent, authoritative table `idempotency_registry` (`(customer_id, idempotency_key) UNIQUE`). Active bookings link via `booking_id ON DELETE RESTRICT NULLABLE`. Archival atomically moves the booking to `archived_bookings`, sets `idempotency_registry.status = 'archived'`, caches `response_payload`, and sets `booking_id = NULL` before deleting the active booking row. The registry row is never deleted, permanently reserving the key and hash across the lifetime of the platform.

### 5b.2 AMENDMENT 11 — Webhook Event 6-State Lifecycle, Unknown Payment Handling & Audit Retention
- **Defect Addressed**: Webhook event processing lacked a formal lifecycle, crashed on unknown booking IDs (triggering continuous provider retry storms), and declared `payment_events.payment_id` as `ON DELETE CASCADE`, which risked permanent destruction of financial audit trails.
- **Specification**: Formalized a 6-state lifecycle (`received`, `claimed`, `processing`, `processed`, `failed_retryable`, `unresolved`). Unknown booking/payment payloads are persisted with `status = 'unresolved'`, committed, and returned with HTTP 200 (`{"status": "unresolved_recorded"}`) to halt retries and alert ops. Changed `payment_events.payment_id` to `ON DELETE RESTRICT` (nullable), permanently locking financial audit logs against cascading destruction. Processing exceptions execute database rollback to unclaim events for gateway retries.

### 5b.3 AMENDMENT 12 — Universal DST Gap Normalization via Zoneinfo Binary Search
- **Defect Addressed**: The previous 15-minute stepping and hour-snapping algorithm failed on non-hour DST transitions (e.g., Lord Howe Island `Australia/Lord_Howe` +30 min transition, Chatham Islands +45 min) or non-standard gap lengths.
- **Specification**: Replaced naive stepping with a universal standard-library `zoneinfo` algorithm using binary search on the UTC physical timeline (`find_first_valid_instant_after_gap`). Nonexistent local times (`gap = utc0 - utc1 > 0`) are resolved forward to the exact physical instant of transition down to 1-second precision without any hardcoded 15m or 60m steps. Ambiguous local times continue to resolve `fold=0` (opening) and `fold=1` (closing).

### 5b.4 AMENDMENT 13 — Explicit 24-Hour Continuous Operating Schedule & 4-Mode Constraint
- **Defect Addressed**: 24-hour operations previously required awkward `open_time = 00:00:00` and `close_time = 23:59:59` workarounds that left a 1-second unbookable gap and risked constraint collisions.
- **Specification**: Introduced `is_24_hours BOOLEAN NOT NULL DEFAULT FALSE` in `operating_hours` with strict 4-mode CHECK constraint `chk_operating_hours_mode` (Closed, 24-Hour Continuous, Daytime, Overnight). 24-hour continuous schedules span local midnight `00:00:00` on `target_date` to local midnight `00:00:00` on `target_date + 1`, generating exact physical UTC hours across standard (24h), spring-forward (23h), and fall-back (25h) days without second hacks.

### 5b.5 AMENDMENT 14 — User Foreign Key Deletion Restriction & GDPR Account Anonymization
- **Defect Addressed**: Hard deletion of user accounts risked cascading to destroy bookings or idempotency records, violating financial audits and allowing idempotency key recycling.
- **Specification**: Enforced `ON DELETE RESTRICT` on all user foreign keys (`bookings.customer_id`, `idempotency_registry.customer_id`, `facilities.owner_id`). Defined a formal three-tier deletion policy: Soft Deletion (`is_active = FALSE`), GDPR Account Anonymization (in-place PII scrubbing: hashed email, cleared full name/phone, scrambled password hash, revoked refresh tokens, preserving `user.id`), and Restricted Hard Deletion. Idempotency reservations and historical booking audits remain permanently intact.


### 5b.6 AMENDMENT 15 — Mathematically Correct Universal DST Gap Binary Search Algorithm `[v2.5]`
- **Defect Addressed**: The v2.4 binary-search gap normalization function incorrectly assumed that fold-derived endpoints were chronologically ordered. For spring-forward transitions, `u0 > u1`, inverting the interval and breaking the loop.
- **Specification**: Established chronological interval ordering on the UTC physical timeline via `[min(u0, u1), max(u0, u1)]`. Determined pre-transition offset `pre_offset` and post-transition offset `post_offset`. Formulated the monotonic boolean predicate $P(t) \equiv (\text{offset}(t) \ne \text{pre\_offset})$ and binary search invariant finding the exact first valid physical second post-transition for arbitrary IANA timezones (including 30-min Lord Howe and 45-min Chatham) without fixed-step loops.

### 5b.7 AMENDMENT 16 — Webhook State-Aware Duplicate Inspection, Lease Crash Recovery & Two-Phase Processing `[v2.5]`
- **Defect Addressed**: Webhook handling in v2.4 indiscriminately returned `already_processed` on duplicate `provider_event_id`, suppressing retries of `failed_retryable` and `unresolved` events. Rolling back on errors destroyed claim audit records.
- **Specification**: Replaced indiscriminate returns with state-aware duplicate inspection across all 6 states (`received`, `claimed`, `processing`, `processed`, `failed_retryable`, `unresolved`). Two-phase transaction boundaries: Phase 1 persists claim with 120s lease (`processing_lease_until`); Phase 2 executes business transition and finalizes status; failure rolls back Phase 2 while isolated recovery transaction records `failed_retryable`. Background lifespan task recovers expired leases (`FOR UPDATE SKIP LOCKED`).

### 5b.8 AMENDMENT 17 — Single Authoritative Registry-First Booking Creation Sequence `[v2.5]`
- **Defect Addressed**: Older sections described outdated flows (direct insert into `bookings` and catching idempotency collision on `bookings`), contradicting the authoritative registry-first flow.
- **Specification**: Standardized the single authoritative registry-first booking creation flow across all 15 sections: (1) Pre-flight checks -> (2) Per-resource sweep -> (3) Canonical fingerprint calculation -> (4) SAVEPOINT -> (5) Insert reservation into `idempotency_registry` -> (6) Insert `bookings` (fires GIST exclusion constraint) -> (7) Link registry to booking -> (8) Commit SAVEPOINT -> (9) Commit outer transaction. Documented SAVEPOINT rollback mechanics preventing connection corruption.

### 5b.9 AMENDMENT 18 — Standardized Canonical User Anonymization Policy `[v2.5]`
- **Defect Addressed**: Inconsistent anonymization values across sections, and spurious references to a nonexistent `phone` column on `users`.
- **Specification**: Standardized exact canonical fields and values across the entire document: `users.email = f"deleted_{user.id}@anonymized.reserva.internal"`, `users.full_name = "[Deleted User]"`, unmatchable bcrypt sentinel hash, `users.is_active = FALSE`. Purged all references to nonexistent `phone` column on `users`. Enforced `ON DELETE RESTRICT` on user foreign keys, preserving UUIDs, booking histories, and idempotency reservations.

---

## 5d. VERSION 2.6 PRECISION ARCHITECTURE AMENDMENTS

### 5d.1 AMENDMENT 19 — Universal DST Monotonicity Proof, Integer-Second Precision & Supported IANA Scope
- **Defect Addressed**: The v2.5 binary search algorithm derived chronological bounds $[\min(u_0, u_1), \max(u_0, u_1)]$ on the UTC timeline, but assumed without mathematical proof that the offset predicate was universally monotonic for all possible timezone transitions. In addition, the algorithm operated on integer Unix timestamps without explicitly defining its 1-second precision boundary.
- **Specification**:
  1. Formulated mathematical proof of monotonicity for modern IANA transitions: within the search interval $[u_{\text{start}}, u_{\text{end}}]$, exactly one transition step discontinuity $t_{\text{trans}}$ exists (as the interval equals the gap duration of 30–60m and IANA rules define no multiple shifts within an hour); hence $P(t) \equiv (t.\text{astimezone}(tz).\text{utcoffset}() \ne \text{pre\_offset})$ is strictly monotonic (False then True).
  2. Formally defined supported precision as exactly **one second (1s)**, which perfectly aligns with PostgreSQL `TIME(0)` operating hours without microsecond claims.
  3. Documented supported scope (modern post-1970 IANA timezones supported by Python `zoneinfo` and `tzdata`, verified for 1h New York, 30m Lord Howe, and 45m Chatham) and explicit operational limitations (pre-1970 anomalies and full calendar skips are out of scope; relies on host/PyPI `tzdata` currency).
  4. Added 12 explicit test specifications in §13.2.

### 5d.2 AMENDMENT 20 — Webhook Requirements Formalization (FR-PAY-03 Full Lifecycle Alignment)
- **Defect Addressed**: Although §7.8b and §10 updated the payment webhook architecture to a state-aware 6-state lifecycle with 120s lease crash recovery and two-phase transaction boundaries, the high-level PRD requirement FR-PAY-03 still reflected the older v2.2 design, creating a contradiction between requirements and implementation.
- **Specification**:
  1. Completely rewrote FR-PAY-03 in §2.1 to encompass atomic event ingestion, state-aware duplicate inspection across all 6 states (`received`, `claimed`, `processing`, `processed`, `failed_retryable`, `unresolved`), two-phase transaction boundaries with 120-second lease crash recovery (`processing_lease_until`), isolated recovery transaction preserving `failed_retryable` audit records on business exceptions, durable reconciliation of `unresolved` events upon entity creation, and strict prevention of duplicate business execution.
  2. Verified consistency across all references in §2, §10, and §12.4.

### 5d.3 AMENDMENT 21 — Valid Bcrypt Ephemeral Secret Password Invalidation Procedure
- **Defect Addressed**: Architecture v2.5 specified invalidating user passwords upon erasure by writing a hardcoded string `"$2b$12$ANONYMIZED.REVOKED.ACCOUNT.UNUSABLE.HASH0000000000000000"`. This arbitrary string is not a valid bcrypt hash, causing cryptographic libraries (`passlib` or `bcrypt`) to raise syntax/format errors during login inspection.
- **Specification**:
  1. Replaced the fixed sentinel string with a technically valid, cryptographically secure invalidation procedure: (a) Generate an ephemeral cryptographically secure random secret (`ephemeral_secret = secrets.token_urlsafe(32)`). (b) Hash it using standard bcrypt (cost factor 12): `users.hashed_password = pwd_context.hash(ephemeral_secret)`. (c) Immediately discard the secret from memory (`del ephemeral_secret`), ensuring it is never logged, returned, or persisted. (d) Revoke all active refresh tokens and set `is_active = FALSE`.
  2. Added unit and integration tests verifying that `users.hashed_password` is recognized as valid bcrypt by `pwd_context.identify`, that original passwords fail verification, and that the account cannot authenticate.

### 5d.4 AMENDMENT 22 — Accurate Privacy Terminology & In-Place Pseudonymization Governance
- **Defect Addressed**: Architecture v2.5 claimed that account erasure provided "cryptographically irreversible anonymization" and blanket GDPR/CCPA compliance. However, the replacement email (`deleted_{user.id}@anonymized.reserva.internal`) preserves the user's primary key UUID, maintaining linkability across retained historical bookings, payments, and audit ledgers. Furthermore, reservation contact notes were not explicitly included in the erasure review.
- **Specification**:
  1. Accurately distinguished **Pseudonymization** (in-place PII minimization and alias replacement preserving relational linkability via UUID) from **Anonymization** (complete irreversible de-identification).
  2. Explicitly documented why data is retained: `users.id` (foreign key integrity), `bookings` (facility commercial ledgers and tax audits), `payments` (statutory accounting compliance), and `idempotency_registry` (permanent double-booking prevention).
  3. Mandated review and scrubbing/nullification of reservation free-text notes (`bookings.notes`).
  4. Replaced unsupported blanket compliance claims with a clear regulatory disclaimer requiring jurisdiction-specific legal review for retention periods and statutory erasure exceptions.

## 5e. VERSION 2.7 WEBHOOK ARCHITECTURE & RECONCILIATION AMENDMENTS

### 5e.1 AMENDMENT 23 — Functional Requirement Formalization: FR-PAY-03 Full Webhook Lifecycle Alignment
- **Problem:** Section 2.1 retained legacy wording focusing only on atomic claiming, contradicting the state-aware 6-state lifecycle and background reconciliation mechanisms established in §7.8b and §10.4.
- **Resolution (§2.1, §3.1, §10.4):** Completely rewrote FR-PAY-03 to explicitly define:
  1. Atomic event ingestion with `ON CONFLICT DO NOTHING RETURNING id`.
  2. Full 6-state lifecycle (`received`, `claimed`, `processing`, `processed`, `failed_retryable`, `unresolved`) and terminal states (`dead_letter`, `invalid_payload`).
  3. State-aware duplicate inspection under row locks (`SELECT ... FOR UPDATE`).
  4. Two-phase transaction boundaries isolating raw ingestion from business state transitions.
  5. 120-second lease crash recovery (`processing_lease_until`).
  6. Durable background reconciliation for unresolved dependencies and failed attempts.
  7. Prevention of duplicate business execution.

### 5e.2 AMENDMENT 24 — Durable Webhook Background Reconciliation Engine & Lease Crash Recovery via PostgreSQL `SKIP LOCKED`
- **Problem:** Unresolved webhook events (caused by in-flight booking creations arriving after gateway notifications) were acknowledged with HTTP 200, but the recovery process was passive and underspecified, leaving transactions vulnerable if gateways did not retry.
- **Resolution (§7.8b.3, §10.4, §11.5b):**
  1. Schema additions: `dependency_reference`, `next_retry_at`, `attempts`, and `max_attempts` on `payment_events`.
  2. Indexing: Partial covering index `idx_payment_events_reconciliation` for instantaneous lookup of eligible events.
  3. Reconciler worker: Background asynchronous task running in FastAPI lifespan context executing:
     ```sql
     SELECT ... FROM payment_events
     WHERE ((status = 'unresolved' AND (next_retry_at IS NULL OR next_retry_at <= NOW()))
            OR (status IN ('claimed', 'processing') AND processing_lease_until < NOW())
            OR (status = 'failed_retryable' AND (next_retry_at IS NULL OR next_retry_at <= NOW())))
     ORDER BY COALESCE(next_retry_at, claimed_at, created_at) ASC
     LIMIT 50
     FOR UPDATE SKIP LOCKED;
     ```
  4. Automatic dependency check, exponential backoff schedule ($2^{\text{attempts}}$ minutes), terminal `dead_letter` escalation at `max_attempts` (5), and immediate `invalid_payload` terminal isolation for malformed data.
  5. Strict compliance with zero-Redis and zero-Celery constraints.

### 5e.3 AMENDMENT 25 — Exhaustive Webhook Verification Scenarios Expansion (23 Complete Scenarios in §13.2)
- **Problem:** Concurrency and integration test specifications only covered 15 scenarios, omitting verification of the background reconciler, multi-worker lock contention, lease crash recovery in reconciler, and terminal state transitions.
- **Resolution (§13.2):** Added 8 comprehensive integration test specifications (Scenarios 16–23), completing 23 exhaustive scenarios:
  - Scenario 16: Unresolved event whose missing booking is later created.
  - Scenario 17: Unresolved event whose missing payment is later created.
  - Scenario 18: Two reconciliation workers competing for same event (`SKIP LOCKED`).
  - Scenario 19: Reconciliation worker crashing after claiming event (lease recovery).
  - Scenario 20: Event reaching maximum attempts (`dead_letter` escalation).
  - Scenario 21: Permanently invalid event that must not be retried (`invalid_payload`).
  - Scenario 22: Successfully reconciled event delivered again by provider (`already_processed`).
  - Scenario 23: Reconciliation attempt failing and becoming retryable (`failed_retryable` with backoff).

## 6. Master Architecture Amendments Tracking Matrix

| Amendment | Target Section in v2.3 | Vulnerability / Defect Resolved | Mechanical Fix Applied |
|-----------|------------------------|---------------------------------|-------------------------|
| **1. Refresh Token Rotation** | §7.9, §7.10, §9.1, §9.2, §13.2 | Multi-tab race condition; out-of-order cookie overwrite; cascaded rotation failure | `SELECT FOR UPDATE`, active family head query, 30s grace window, **omitted `Set-Cookie` on grace response** |
| **2. Permanent Customer Idempotency** | §6, §7.7, §7.10, §11.3, §11.6, §13.2 | Cross-tenant key collision; nullified key replay flaw; asyncpg aborted transaction error | `UNIQUE (customer_id, idempotency_key)`, permanent key retention, SHA-256 fingerprint, **SQLAlchemy SAVEPOINT recovery** |
| **3. Atomic Webhook Claiming** | §6, §7.8b, §7.10, §10, §13.2 | Webhook check-then-insert TOCTOU race; state machine crash; missing failure rollback | HMAC-SHA256 constant-time check, **`INSERT ON CONFLICT DO NOTHING RETURNING id` atomic claim**, failure rollback |
| **4. DST Operating Boundary Policy** | §11.9, §13.2 | Dropped slots on Fall-Back; crash/shift on Spring-Forward; boundary ambiguity | Local boundary normalization (**fold=0 open, fold=1 close, gap snap forward**), monotonic UTC stepping loop |
| **5. Lifecycle Diagram Idempotency** | §8.1 | Diagram contradicted permanent idempotency policy by showing keys set to NULL | Removed all NULL annotations; updated boxes to state key & hash permanently preserved |
| **6. Operating Hours Constraint & Overnight** | §7.4, §11.9 | Contradiction between `close_time > open_time` and overnight shifts | `CONSTRAINT chk_operating_hours_valid CHECK (is_closed = TRUE OR open_time != close_time)`, 0-duration prohibited, `target_date + 1` overnight |
| **7. Idempotency Active Retention & Tombstones** | §7.7, §7.7b, §7.10, §11.6 | Ambiguity between permanent retention and 30-day window; cold-storage key reuse risk | Active DB retention is permanent (`ON DELETE RESTRICT`); archival (>365d) writes to `idempotency_tombstones` (`UNIQUE (customer_id, idempotency_key)`) |
| **8. Self-Contained Architecture Document** | §1–§5, §10, §12–§15 | Missing PRD, FRs, directory trees, endpoint tables, milestone details ("see original") | Fully expanded all 15 sections; removed all placeholders and references to v1.0 |
| **9. Webhook Schema & Claiming Alignment** | §6, §7.8b, §10 | Inconsistent FK nullability; unnecessary update query in webhook handler | Aligned schema and handler to lock booking/payment first and associate on claim insert |
| **10. Global Idempotency Registry** | §6, §7.7b, §11.3, §11.6, §13.2 | Cross-table race condition during archival (>365d); key recycling vulnerability | Authoritative `idempotency_registry` table (`(customer_id, idempotency_key) UNIQUE`), atomic single-transaction archival |
| **11. Webhook Lifecycle & Audit Retention** | §6, §7.8, §7.8b, §10, §12.4, §13.2 | Missing lifecycle states; unhandled unknown booking retry storms; audit destruction | Formal 6-state lifecycle, `unresolved` state with HTTP 200, `payment_events.payment_id` `ON DELETE RESTRICT`, rollback on failure |
| **12. Universal DST Gap Normalization** | §11.9, §13.2 | Naive 15m stepping fails on non-hour transitions (Lord Howe 30m) and arbitrary gaps | Standard library `zoneinfo` binary search finding exact physical transition instant; fold=0 open, fold=1 close |
| **13. Explicit 24-Hour Continuous Schedule** | §6, §7.4, §10, §11.9, §13.2 | Awkward 23:59:59 hacks leaving 1s unbookable gap; operating hours ambiguity | `is_24_hours BOOLEAN` column, `chk_operating_hours_mode` 4-mode constraint, local midnight-to-midnight resolution |
| **14. User Deletion RESTRICT & Anonymization** | §7.1.1, §7.7, §7.7b, §12.3, §13.2 | User deletion cascades to bookings/registry; key reuse after deletion | `ON DELETE RESTRICT` on user FKs; GDPR Account Anonymization scrubbing PII in place while preserving UUID and reservations |
| **15. Correct Universal DST Gap Binary Search** | §11.9, §13.2 | Inverted interval assumption in v2.4 (`u0 > u1`); broken binary search loop | `[min(u0, u1), max(u0, u1)]` chronological ordering; monotonic binary search invariant on physical timeline |
| **16. Webhook State-Aware Duplicate Inspection & Crash Recovery** | §6, §7.8, §7.8b, §7.10, §10, §12.4, §13.2 | Indiscriminate already_processed; missing failure rollback persistence; crash abandonment | State-aware inspection across all 6 states; 120s lease crash recovery; two-phase transaction boundaries; isolated recovery updates |
| **17. Single Authoritative Booking Creation Sequence** | §3, §6, §7.7, §8.1, §10, §11.3, §11.6, §13.2 | Outdated direct-to-bookings descriptions contradicting authoritative registry | Standardized single registry-first flow everywhere: pre-flight -> sweep -> SAVEPOINT -> registry -> booking -> link -> commit |
| **18. Standardized Canonical User Anonymization Policy** | §6, §7.1, §7.1.1, §12.3, §13.2 | Inconsistent values across sections; spurious references to nonexistent phone column | Canonical `deleted_{id}@anonymized.reserva.internal`, `[Deleted User]`, scrambled hash; purged all user phone references |
| **19. DST Monotonicity Proof, Precision & Scope** | §11.9, §13.2 | Unproven monotonicity; ambiguous precision; unstated scope | Monotonicity proof on modern IANA transitions; strictly 1-second precision; supported post-1970 scope |
| **20. Webhook Requirements Formalization** | §2.1 (FR-PAY-03), §10, §12.4 | Outdated v2.2 requirement in FR-PAY-03 contradicted v2.5 6-state design | Rewrote FR-PAY-03 for atomic ingestion, 6-state inspection, 120s lease recovery, isolated failure recording |
| **21. Valid Bcrypt Ephemeral Secret Invalidation** | §7.1.1, §12.3, §13.2 | Hardcoded sentinel string is not a valid bcrypt hash; causes library parse errors | Generate ephemeral secret, hash with bcrypt cost 12, store valid hash, discard secret immediately |
| **22. Relational Pseudonymization & PII Governance** | §7.1.1, §7.11, §12.3, §13.2 | Overstated irreversible anonymization and blanket GDPR claims despite UUID linkability | Distinguished pseudonymization from anonymization; documented retained audit data; required legal counsel review |

---

## 7. Verification Status & Conclusion

All 22 amendments have been completely unified across:
1. `RESERVA_Phase1_Architecture_v2.md` (Master Blueprint v2.6 — 100% Self-Contained)
2. `RESERVA_Phase1_CorrectionReport.md` (Correction Tracking v2.6 — 46 issues tracked and resolved)
3. `RESERVA_Phase1_AmendmentReport.md` (This document, v2.6)
4. `RESERVA_Phase1_FinalVerification.md` (Adversarial Verification v2.6)
5. `RESERVA_Phase1_FinalSignoffReport.md` (Final Sign-off Audit v2.6)

No application code or tests have been implemented or executed yet (100% specified, 0% implemented, 0% executed); all test cases remain strict specifications ready for execution in Phase 2.

**Verdict: APPROVED FOR INDEPENDENT REVIEW.**
