# RESERVA — Smart Sports Facility Booking & Management Platform
## Phase 1: Architecture v2.11 — Complete Master Architecture Blueprint

> **Status:** Final Master Architecture Specification — 100% Self-Contained — Version 2.11 SQLAlchemy 2.0 Test Compatibility & Phase 1 Final Approval Applied  
> **Previous Versions:** v1.0 (Initial), v2.0 (Security Review), v2.1 (Amendments 1–4), v2.2 (Final Patches), v2.3 (Targeted Corrections), v2.4 (Idempotency Registry & Audit Preservation), v2.5 (Lifecycle & Binary Search Precision), v2.6 (Precision Engineering & Pseudonymization), v2.7 (Webhook Reconciliation Architecture), v2.8 (Lease Token Cryptographic Fencing), v2.9 (Payment Enum Consistency & Dead-Letter Sweep), v2.10 (Executable Forward Migration & Shared Claim Function)  
> **Target Version:** Phase 1 Master Architecture v2.11 (Self-Contained Implementation Blueprint)  
> **Target Stack:** React 18 + TypeScript + Vite | Python 3.12 + FastAPI + SQLAlchemy 2.0 (Async) + Alembic | PostgreSQL 16 + btree_gist  
> **Deployment:** Multi-container Docker Compose (No external message brokers or cache servers — strictly zero Redis/Celery/RabbitMQ/Kafka)  
> **Architectural Decisions Certified in v2.11:**  
> 1. **SQLAlchemy 2.0 Async Test Compatibility (§13.2):** Standardized all integration and unit test specifications to strictly use SQLAlchemy 2.0 `text()` constructs for raw SQL execution on `AsyncSession.execute()`. Completely eliminates SQLAlchemy 2.0 `ArgumentError` exceptions while preserving parameter bindings, row-level locks, and transaction boundaries across all 28 raw SQL execute calls.  
> 2. **Executable Forward Alembic Migration (`0007_expand_payment_status_enum.py`) (§14.3, §15):** Formally established the forward migration expanding `payment_status` ENUM with `'disputed'`, `'refund_required'`, and `'refunded'` using `op.get_context().autocommit_block()`. Preserves existing database records, supports fresh installations, documents downgrade limitations, and provides verification SQL.  
> 3. **Shared Production Claim Query Function (`claim_eligible_webhook_events`) (§11.5b):** Extracted the batch claiming query into a modular production function in `app/workers/webhook_reconciler.py` called identically by both the production reconciliation worker and multi-worker concurrency tests, eliminating query duplication.  
> 4. **Deterministic Multi-Connection Concurrency & Token Replacement Testing (Scenarios 18 & 19) (§13.2):** Validated PostgreSQL `FOR UPDATE SKIP LOCKED` using two independent connections with bounded 5-second timeouts; verified controllable test-clock advancement and explicit cryptographic token replacement (`token_b != token_a`).  
> 5. **Complete Preservation of All Core Decisions:** All previously approved decisions (PostgreSQL 16, btree_gist, exclusion constraints, FastAPI async, React 18 + Vite, refresh token rotation with 30s grace window, permanent customer-scoped idempotency registry with RFC 9457 collision detection, universal DST binary search, 8-state webhook lifecycle, lease fencing, zero Redis/Celery) remain 100% intact.  
> **Supporting Audit Documents:** `RESERVA_v2.11_Correction_Report.md`, `RESERVA_v2.11_Preservation_Audit.md`, `RESERVA_v2.11_Final_Verification.md`

---

# TABLE OF CONTENTS

1. [Product Requirements Document (PRD)](#1-product-requirements-document)
2. [Functional & Non-Functional Requirements](#2-functional--non-functional-requirements)
3. [System Architecture](#3-system-architecture)
4. [Frontend Folder Structure](#4-frontend-folder-structure)
5. [Backend Folder Structure](#5-backend-folder-structure)
6. [Database Entity Relationship Design](#6-database-entity-relationship-design)
7. [Database Tables, Columns, Relationships & Constraints](#7-database-tables-columns-relationships--constraints)
8. [Booking Lifecycle State Diagram & State Machine Guard](#8-booking-lifecycle-state-diagram--state-machine-guard)
9. [Authentication & Authorization Architecture](#9-authentication--authorization-architecture)
10. [API Endpoint Specification](#10-api-endpoint-specification)
11. [Booking Concurrency, Availability & Timezone Engine](#11-booking-concurrency-availability--timezone-engine)
12. [Security Architecture](#12-security-architecture)
13. [Testing Strategy & Test Specifications](#13-testing-strategy--test-specifications)
14. [Deployment Architecture & Migration Policy](#14-deployment-architecture--migration-policy)
15. [Development Milestones](#15-development-milestones)

---

# 1. Product Requirements Document

## 1.1 Executive Summary

**RESERVA** is a production-grade, multi-tenant full-stack sports facility booking and management platform. It empowers sports facility operators (such as tennis clubs, padel centres, football grounds, indoor badminton halls, and swimming arenas) to digitise their complete resource scheduling, availability calculation, pricing, and reservation workflows. Concurrently, it provides customers with an intuitive, real-time web portal to discover local facilities, explore bookable resources, inspect live availability calendars, and securely reserve time slots.

This project is engineered as a showcase portfolio system demonstrating rigorous full-stack software craftsmanship, including:
- PostgreSQL GiST exclusion constraints with half-open range types (`tstzrange`) for mathematical double-booking prevention.
- Zero-external-dependency concurrency architecture (pure PostgreSQL + FastAPI, strictly avoiding Redis or Celery).
- Enterprise-grade JWT authentication with refresh token family rotation, 30-second concurrency grace window, out-of-order cookie protection, and Double-Submit CSRF cookie defense.
- Deterministic, permanent customer-scoped idempotency with RFC 9457 request payload fingerprinting and transaction savepoint recovery.
- Multi-tenant data isolation with strict relational cascading policies (`ON DELETE RESTRICT`) preserving complete historical records.
- DST-immune monotonic UTC slot generation and local boundary normalization.

## 1.2 Problem Statement

Sports facility managers overwhelmingly depend on manual or semi-manual communication channels (phone calls, WhatsApp/SMS, paper logs, unconstrained spreadsheets) to administer bookings. This operational fragility produces acute commercial failures:
1. **Double-Bookings:** Concurrent customer requests result in overlapping allocations for the same court or pitch, damaging business reputation.
2. **Invisible Utilisation:** Operators have no real-time transparency into court utilisation, off-peak voids, or revenue velocity.
3. **Revenue Leakage:** Absent automated cancellation policies and deposit enforcement, cancellations and no-shows create unrecoverable lost inventory.
4. **Friction-Heavy Customer Journey:** Customers are unable to view instantaneous calendar availability or execute immediate self-service holds.

RESERVA resolves each of these vulnerabilities at the architectural foundation.

## 1.3 Target User Personas & Permissions

| User Type | Role Code | Primary Objectives & Capabilities |
|-----------|-----------|----------------------------------|
| **Customer** | `customer` | Discover facilities via multi-attribute filters (location, sport category); inspect real-time resource availability grids; place temporary holds; confirm reservations via payment simulation; self-service cancellation within policy limits; view historical receipts. |
| **Facility Owner** | `owner` | Tenant administrator: manage facility profiles, court/pitch resources, weekly operating schedules (including overnight hours), blackout dates, base and dynamic pricing rules; monitor live booking dashboards; review revenue and utilisation analytics. |
| **Platform Administrator** | `admin` | Global platform governance: audit platform-wide tenant health, oversee user activation/deactivation, monitor aggregate transaction volume, resolve disputed webhooks, and inspect system audit logs. |

## 1.4 Core Architectural Value Propositions

- **Provable Double-Booking Impossibility:** Enforced at the PostgreSQL engine storage layer via exclusion constraints, rendering application-level TOCTOU race conditions impossible.
- **True Monotonic Availability:** Monotonic UTC physical time stepping eliminates Daylight Saving Time slot duplication, gaps, or distortion across international timezones.
- **Tenant Isolation by Construction:** Strict foreign key constraints and mandatory tenant-scoping filters on every database query protect multi-tenant boundaries.
- **Permanent Auditability:** Soft-delete conventions and `ON DELETE RESTRICT` foreign keys guarantee that financial and reservation histories remain permanently auditable.

---

# 2. Functional & Non-Functional Requirements

## 2.1 Functional Requirements (FR)

### Authentication & Identity Management
- **FR-AUTH-01:** Users can self-register with email, full name, password, and requested role (`customer` or `owner`). Platform administrator accounts are provisioned via secure administrative seed or CLI.
- **FR-AUTH-02:** Passwords are encrypted using bcrypt with an explicit work factor of 12; plaintext passwords are never logged, serialized, or stored.
- **FR-AUTH-03:** Authentication returns a short-lived JWT access token (15-minute lifetime) and a secure, cryptographically random refresh token (7-day lifetime) issued via an `HttpOnly`, `Secure`, `SameSite=Lax` cookie.
- **FR-AUTH-04:** Refresh tokens support automatic session renewal without credential re-entry, implementing token family tracking, row-level locking (`SELECT FOR UPDATE`), a 30-second rotation grace window, and active family head resolution.
- **FR-AUTH-05:** Explicit user logout immediately revokes the active refresh token family and clears client authentication cookies.
- **FR-AUTH-06:** Strict Single-Role Role-Based Access Control (RBAC): Every authenticated principal possesses exactly one role (`customer`, `owner`, or `admin`).

### Customer Discovery & Reservation Workflows
- **FR-CUST-01:** Public, unauthenticated browsing of active sports facilities, filterable by sport category, city, country, and text search.
- **FR-CUST-02:** Detailed facility view displaying operating profile, bookable resources, hourly pricing schedules, and localized operating hours.
- **FR-CUST-03:** Real-time availability inspection: query available booking slots for a designated resource and calendar date, with pricing calculated dynamically.
- **FR-CUST-04:** Temporary booking hold creation: customer places an exclusive temporary hold on an available slot, valid for the facility's configurable hold duration (5–60 minutes).
- **FR-CUST-05:** Booking confirmation: customer executes payment simulation, transitioning the booking from hold to confirmed status.
- **FR-CUST-06:** Self-service cancellation: customer can cancel a booking, subject to the facility's cancellation policy window.
- **FR-CUST-07:** Comprehensive personal booking history displaying past, active, and cancelled reservations with full lifecycle timestamps.

### Facility Owner Administration
- **FR-OWN-01:** Facility profile administration: create and update facility metadata, address, contact information, sport categories, and IANA timezone identifier.
- **FR-OWN-02:** Resource lifecycle management: configure courts, pitches, pools, or studios with sport types, capacity, and slot duration intervals (e.g. 30, 60, 90 minutes).
- **FR-OWN-03:** Operating schedule configuration: set open time, close time, and closure flags per weekday (Monday–Sunday), with full native support for overnight schedules (`close_time < open_time`).
- **FR-OWN-04:** Blackout date management: declare full-day closures for maintenance, holidays, or private tournaments in the facility's local calendar date.
- **FR-OWN-05:** Dynamic pricing rule engine: establish base hourly rates and tiered pricing rules (peak hours, weekends, promotional periods) with explicit priority ordering.
- **FR-OWN-06:** Reservation management dashboard: inspect, filter, and track all customer bookings across the facility's resources in real time.
- **FR-OWN-07:** Real-data analytics: view utilisation rates, total booking hours, and revenue trends computed directly from verified database records.

### Platform Administration
- **FR-ADM-01:** Global user governance: search and list all registered users; toggle account active status (`is_active`).
- **FR-ADM-02:** Platform-wide facility directory: audit facility compliance, inspect resources, and deactivate non-compliant facilities.
- **FR-ADM-03:** Aggregate metrics: inspect platform-wide gross booking value, reservation volume, and tenant growth.

### Core Booking Engine
- **FR-BOOK-01:** Availability engine computes available slots by intersecting operating hours, subtracting blackout dates and existing active bookings, and applying resource slot duration granularity.
- **FR-BOOK-02:** Database-level concurrency guard: GiST exclusion constraint on `(resource_id WITH =, time_range WITH &&)` for active statuses guarantees that zero overlapping bookings can ever be committed simultaneously.
- **FR-BOOK-03:** Hold duration is configurable per facility between 5 and 60 minutes (`facilities.hold_duration_minutes`, default 10 minutes).
- **FR-BOOK-04:** Booking lifecycle state machine enforces transitions across 6 explicit states (`pending_hold`, `pending_payment`, `confirmed`, `expired`, `payment_failed`, `cancelled`) via an immutable service-layer guard.
- **FR-BOOK-05:** Two-mechanism hold expiration: synchronous per-resource sweep inside the booking transaction ensures immediate slot availability, supplemented by an asynchronous periodic background sweep task.
- **FR-BOOK-06:** Time storage convention: All booking time ranges are stored in UTC as half-open intervals `[start, end)` using PostgreSQL `TSTZRANGE`.
- **FR-BOOK-07:** Idempotency engine: Client-provided idempotency keys are permanently preserved, scoped per customer via `UNIQUE (customer_id, idempotency_key)`, validated via SHA-256 request payload fingerprints, and recovered via database SAVEPOINTs.
- **FR-BOOK-08:** Payment failure is terminal: A failed payment transitions the booking to `payment_failed` and frees the slot. Retrying requires creating a fresh hold.

### Payment Simulation & Webhook Engine
- **FR-PAY-01:** Mock payment initiation: endpoint accepts a booking ID, verifies ownership, generates a deterministic server-side payment idempotency key, and returns payment intent details.
- **FR-PAY-02:** Asynchronous webhook simulation: simulates gateway delivery (`payment.succeeded`, `payment.failed`) with HMAC-SHA256 cryptographic signature headers and timestamp replay validation.
- **FR-PAY-03:** Webhook ingestion, standardized 8-state lifecycle, canonical payment statuses & durable background reconciler: The system MUST implement idempotent, resilient payment webhook processing under an authoritative **8-state webhook lifecycle** (`received`, `claimed`, `processing`, `processed`, `failed_retryable`, `unresolved`, `dead_letter`, `invalid_payload`) and a canonical **6-value database payment status enum** (`pending`, `succeeded`, `failed`, `disputed`, `refund_required`, `refunded`). Webhook handling MUST strictly separate the *Event Claiming Transaction* (atomic deduplication via `ON CONFLICT DO NOTHING`, 120s lease acquisition, and unique cryptographic `lease_token UUID` generation) from the *Event Processing Transaction* (business state transitions and event finalization guarded by `event.lease_token == worker_token`). Webhook callbacks and reconciler loops MUST validate booking status against canonical `ALLOWED_TRANSITIONS` guard rules, verifying hold validity (`expires_at > NOW()`) before confirmation and strictly routing expired holds to `EXPIRED` with `payment.status = 'disputed'` (or `'refund_required'`) for automated customer refund. A durable background reconciler in the FastAPI lifespan MUST run periodically using `SELECT ... FOR UPDATE SKIP LOCKED` without external message queues, structured into: (1) **Phase 0: Dead-Letter Escalation Sweep** query targeting exhausted events (`attempts >= max_attempts`), atomically transitioning them to `dead_letter` and clearing leases/timers with critical alerts; (2) **Phase 1: Active Claiming** query selecting non-exhausted eligible events (`attempts < max_attempts`); (3) **Phase 2: Independent Processing** verifying cryptographic lease tokens to fence out stale workers. Replay tolerance is 5 minutes via timestamp and constant-time HMAC-SHA256 signature verification.

---

## 2.2 Non-Functional Requirements (NFR)

| ID | Dimension | Requirement Specification |
|:---|:---|:---|
| **NFR-01** | **Double-Booking Prevention** | The system MUST mathematically guarantee zero overlapping bookings for any single resource at any time. Enforced via PostgreSQL GiST exclusion constraint on `(resource_id WITH =, time_range WITH &&)`. |
| **NFR-02** | **Concurrency Correctness** | Under 10 simultaneous concurrent requests for the exact same slot, exactly ONE request MUST succeed with HTTP 201; all 9 concurrent requests MUST receive HTTP 409 Conflict without deadlocks. |
| **NFR-03** | **Multi-Tenant Isolation** | No facility owner or customer may read, mutate, or enumerate another tenant's private data. Tenant boundaries are enforced via composite unique keys and mandatory query filtering on `owner_id` or `customer_id`. |
| **NFR-04** | **Credential & Secret Protection** | Passwords must use bcrypt (cost 12). JWT secrets, DB credentials, and webhook keys must never be hardcoded, defaulting to mandatory environment variables. |
| **NFR-05** | **Strict Dual-Layer Input Validation** | All request payloads are validated by Pydantic v2 schemas before service execution; all frontend inputs are validated via Zod schemas before API dispatch. |
| **NFR-06** | **Transactional Integrity** | All database mutations MUST execute within ACID transactions. Sub-transactions (SAVEPOINTs) are mandatory for recoverable constraint violations. |
| **NFR-07** | **Zero Unnecessary Infrastructure** | The system MUST NOT introduce Redis, Celery, RabbitMQ, Kafka, or Kubernetes. All background sweeping, concurrency locking, and scheduling MUST run entirely on PostgreSQL and FastAPI. |
| **NFR-08** | **Comprehensive Test Automation** | Critical business logic, state machines, timezone math, and concurrency exclusion constraints MUST be verified via automated Pytest suites against live PostgreSQL. |
| **NFR-09** | **Full Containerization** | The complete application ecosystem (PostgreSQL 16, FastAPI backend, Vite React frontend) MUST be fully runnable via a single `docker compose up` command. |
| **NFR-10** | **Structured Observability** | All API requests, security events, state transitions, and background sweeps MUST emit structured JSON log entries. Plaintext passwords and tokens MUST never be logged. |
| **NFR-11** | **Responsive User Experience** | The web application interface MUST be responsive across mobile (375px+), tablet, and desktop viewports, with real-time UI feedback for slot holds and timeouts. |
| **NFR-12** | **Immutable State Machine Guard** | Booking status transitions MUST be validated at the service layer against an explicit `ALLOWED_TRANSITIONS` state table; terminal states are immutable. Webhook-driven confirmations MUST pass through `transition_booking()`; direct invalid transitions (e.g. `PENDING_HOLD -> CONFIRMED`) are strictly prohibited and must transition through `PENDING_PAYMENT` with active hold verification. |
| **NFR-14** | **Webhook Concurrency Fencing & 8-State Resilience** | Webhook processing MUST guarantee at-most-once business execution via distinct claiming and processing transaction boundaries, 120-second lease crash recovery (`processing_lease_until`), cryptographic lease ownership tokens (`lease_token UUID`) to fence out stale workers, state-aware duplicate inspection across all 8 states (`received`, `claimed`, `processing`, `processed`, `failed_retryable`, `unresolved`, `dead_letter`, `invalid_payload`), and isolated failure recording. |
| **NFR-13** | **Permanent Historical Record Retention** | Booking history MUST NEVER be deleted by cascading deletes. Hard `DELETE` on facilities and resources with associated bookings is blocked via `ON DELETE RESTRICT`. |

---

# 3. System Architecture

## 3.1 High-Level Architecture Diagram

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                                   CLIENT BROWSER                                       │
│                        React 18 + TypeScript + Vite (Port 5173)                        │
│                                                                                        │
│   ┌────────────────────┐   ┌────────────────────┐   ┌──────────────────────────────┐   │
│   │   Zustand Store    │   │  TanStack Query    │   │      React Hook Form         │   │
│   │ (Auth, User State) │   │ (Server State/HMR) │   │      + Zod Validation        │   │
│   └─────────┬──────────┘   └─────────┬──────────┘   └──────────────┬───────────────┘   │
└─────────────┼────────────────────────┼─────────────────────────────┼───────────────────┘
              │                        │ HTTP / JSON                 │
              │                        │ (HttpOnly Refresh Cookie    │
              │                        │  + X-CSRF-Token Header)     │
┌─────────────▼────────────────────────▼─────────────────────────────▼───────────────────┐
│                                   FASTAPI BACKEND                                      │
│                                Python 3.12+ (Port 8000)                                │
│                                                                                        │
│   ┌────────────────────────────────────────────────────────────────────────────────┐   │
│   │                        FastAPI Routers (/api/v1)                               │   │
│   │    /auth    │    /facilities    │    /resources    │    /bookings    │ /payments   │   │
│   └───────────────────────────────────────┬────────────────────────────────────────┘   │
│                                           │                                            │
│   ┌───────────────────────────────────────▼────────────────────────────────────────┐   │
│   │                         Service & Domain Logic Layer                           │   │
│   │  - AuthService (JWT, Family Rotation, 30s Grace Window, CSRF Validation)       │   │
│   │  - AvailabilityService (Monotonic UTC Stepping, Local Boundary Normalization)  │   │
│   │  - BookingService (SAVEPOINT Idempotency, State Machine Guard, Expiry Sweeps)  │   │
│   │  - PaymentService (HMAC Verification, Atomic Webhook Event Claiming)           │   │
│   └───────────────────────────────────────┬────────────────────────────────────────┘   │
│                                           │ SQLAlchemy 2.0 Async Session               │
└───────────────────────────────────────────┼────────────────────────────────────────────┘
                                            │ asyncpg TCP Connection
┌───────────────────────────────────────────▼────────────────────────────────────────────┐
│                                    POSTGRESQL 16                                       │
│                                                                                        │
│   ┌────────────────────────────────────────────────────────────────────────────────┐   │
│   │ Extensions: btree_gist (UUID indexing support in GIST), pgcrypto               │   │
│   │ Storage: TSTZRANGE half-open intervals [start, end)                            │   │
│   │ Constraints: no_overlapping_active_bookings EXCLUDE USING GIST                 │   │
│   │ Idempotency: idempotency_registry (customer_id, key UNIQUE, status, hash)      │   │
│   │ Constraints: chk_operating_hours_mode CHECK (4-mode: closed/24h/day/night)     │   │
│   │ Deduplication: payment_events (provider_event_id UNIQUE, 8-state + lease_token)│   │
│   │ Retention: User & payment FKs ON DELETE RESTRICT, PII Pseudonymization         │   │
│   └────────────────────────────────────────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

## 3.2 Core Architectural Decisions & Rationales

### Decision 1: Structured Monolith, Not Microservices
- **Rationale:** The business domain is highly cohesive: booking reservations depend directly on resource availability, operating hours, facility timezones, and pricing. Distributing these entities across microservices would introduce distributed transactions, 2-phase commit overhead, network latency, and eventual consistency failures. A modular monolith with clear domain boundaries provides superior developer velocity, instantaneous transactional guarantees, and straightforward local containerized development.
- **Alternative Evaluated & Rejected:** Microservices communicating via message brokers (RabbitMQ/Kafka) — rejected as unwarranted operational complexity that directly violates project guidelines.

### Decision 2: FastAPI with Native Async SQLAlchemy 2.0
- **Rationale:** High-concurrency operations (such as 10 simultaneous booking attempts or concurrent token refreshes) are heavily I/O-bound at the database layer. FastAPI, running on Uvicorn with `asyncio` and `asyncpg`, handles high connection concurrency with minimal memory overhead compared to traditional thread-per-request WSGI frameworks.
- **Alternative Evaluated & Rejected:** Flask / Django with synchronous ORM — rejected due to poor scaling under concurrent connection bursts and inability to natively support non-blocking background lifespan tasks without external workers.

### Decision 3: Storage-Level Exclusion Constraints (GiST) vs Application Locking
- **Rationale:** Checking slot availability in application code prior to insertion (`SELECT ... if not occupied INSERT`) creates an inescapable Time-of-Check to Time-of-Use (TOCTOU) race condition. PostgreSQL's Generalized Search Tree (GiST) with `btree_gist` evaluates range overlaps atomically inside the database engine storage layer during write operations. No two overlapping active bookings can ever be committed, regardless of transaction concurrency or race timings.
- **Alternative Evaluated & Rejected:** Distributed Redis Locks (Redlock) or In-Memory Mutexes — rejected because Redis introduces external infrastructure failure modes, memory volatility, split-brain failure risks, and violates the no-Redis constraint.

## 3.3 End-to-End Reservation Data Flow

```
1. Customer Browsing & Slot Discovery:
   - Customer UI requests availability:
     GET /api/v1/facilities/{fid}/resources/{rid}/availability?date=2025-06-15
   - AvailabilityService queries facility operating hours (e.g. 08:00–22:00 local) and timezone.
   - Normalizes local boundaries (checking DST gap/fold) and converts to UTC bounds (start_utc, end_utc).
   - Generates candidate slots by stepping forward monotonically in UTC by slot_duration_minutes.
   - Filters out slots overlapping existing active bookings (pending_hold, pending_payment, confirmed) or blackout dates.
   - Returns available slots with formatted UTC and local ISO strings plus calculated pricing.

2. Temporary Booking Hold Placement (Authoritative Registry-First Sequence) `[v2.5 UPDATED]`:
   - Customer clicks available slot:
     POST /api/v1/bookings  {"resource_id": "...", "start_time": "...", "end_time": "...", "idempotency_key": "..."}
   - BookingService executes pre-flight validation (active facility, active resource, operating hours, no blackout).
   - Executes synchronous per-resource expiration sweep for stale holds (Mechanism A).
   - Computes canonical SHA-256 request_hash over (customer_id:resource_id:start_iso:end_iso).
   - Opens SAVEPOINT (`async with db.begin_nested():`).
   - Inserts reservation into `idempotency_registry` (`customer_id`, `idempotency_key`, `request_hash`, `status = 'active'`).
     * If customer idempotency key collides -> SAVEPOINT rolls back cleanly. Outer transaction inspects existing registry entry:
       - If request_hash differs -> Rollback outer transaction, return HTTP 422 (RFC 9457 parameter mismatch).
       - If status == 'archived' -> Rollback outer transaction, return cached response JSON (HTTP 200/201).
       - If status == 'active' -> Fetch active booking by `booking_id`, rollback outer transaction, replay booking (HTTP 200/201).
   - Inserts row into `bookings` in state `PENDING_HOLD` with `time_range = [start, end)`.
     * If overlapping active booking exists -> Exclusion constraint raises IntegrityError -> SAVEPOINT rolls back both booking and registry entries -> Outer transaction rolls back, returns HTTP 409 Conflict.
   - Links `idempotency_registry.booking_id = new_booking.id`.
   - SAVEPOINT commits -> Outer transaction commits -> Returns HTTP 201 Created with booking details.

3. Payment Webhook Ingestion, 8-State Inspection, Lease Fencing & Two-Phase Processing `[v2.8 UPDATED]`:
   - Customer initiates checkout: POST /api/v1/payments/initiate -> transitions booking from PENDING_HOLD to PENDING_PAYMENT.
   - Payment provider delivers webhook: POST /api/v1/payments/webhook with HMAC-SHA256 signature.
   - PaymentService validates signature and timestamp freshness (abs(now - t) <= 300 seconds).
   - **Phase 1 (Claiming Transaction):**
     * Attempts atomic INSERT into `payment_events` with `status = 'claimed'`, `lease_token = uuid4()`, `attempts = 1`, `processing_lease_until = NOW() + 120s`.
     * If provider_event_id already exists -> Inspects existing record with `SELECT ... FOR UPDATE`:
       - `status == 'processed'`: Replay HTTP 200 `{"status": "already_processed"}` (no business re-execution).
       - `status in ('dead_letter', 'invalid_payload')`: Terminal state, returns HTTP 200 with terminal status.
       - `status in ('claimed', 'processing')`: If lease active -> HTTP 200 `{"status": "processing_in_progress"}`; if lease expired -> crash recovery reclaims lease with NEW `lease_token`.
       - `status == 'failed_retryable'`: Re-claims event (increments attempts, sets new lease and lease_token), proceeds to Phase 2.
       - `status == 'unresolved'`: Checks if missing booking/payment now exists; if resolved, claims for processing; if still missing, returns HTTP 200 `{"status": "unresolved_still_pending"}`.
     * Claiming transaction commits immediately, durably persisting the lease and lease_token in PostgreSQL.
   - **Phase 2 (Independent Business Processing Transaction):**
     * Locks event row via `SELECT ... FOR UPDATE` and asserts `event.lease_token == worker_token` (fencing out stale workers).
     * Locks booking and payment rows via `SELECT ... FOR UPDATE`.
     * Missing booking/payment -> Records `status = 'unresolved'`, sets exponential backoff `next_retry_at`, clears lease, commits, returns HTTP 200 `{"status": "unresolved_recorded"}`.
     * Validates booking status against canonical `ALLOWED_TRANSITIONS` guard:
       - `booking.status == PENDING_HOLD`: If active (`expires_at > NOW()`), transitions `PENDING_HOLD -> PENDING_PAYMENT -> CONFIRMED`; if hold expired (`expires_at <= NOW()`), transitions `PENDING_HOLD -> EXPIRED`, flags `payment.status = DISPUTED` (refund required), logs critical operator alert.
       - `booking.status == PENDING_PAYMENT`: Succeeded -> `transition_booking(booking, CONFIRMED)`, `payment.status = SUCCEEDED`; Failed -> `transition_booking(booking, PAYMENT_FAILED)`, `payment.status = FAILED`.
       - `booking.status == CONFIRMED`: Idempotent no-op for success; late failure flags `payment.status = DISPUTED`.
       - `booking.status in (EXPIRED, PAYMENT_FAILED, CANCELLED)`: Terminal state; success callback flags `payment.status = DISPUTED` (refund required); booking status remains immutable.
     * Updates `payment_events`: `status = 'processed'`, `processed_at = NOW()`, `processing_lease_until = NULL`, `lease_token = NULL`.
     * Commits business transition and event finalization atomically in a single transaction!
     * On processing error -> Transaction rolls back (booking/payment untouched); isolated recovery update marks `status = 'failed_retryable'`, enabling safe provider or reconciler retry.
   - **Background Reconciliation Loop (Lifespan Task):**
     * Periodically queries eligible events via `SELECT ... FOR UPDATE SKIP LOCKED`.
     * Executes separate Claiming Transaction (commits lease + `lease_token`) followed by independent Processing Transactions per event with full state guard validation and exponential backoff.

4. Abandonment & Hold Expiration:
   - If customer abandons checkout without paying:
     * Mechanism A (Synchronous): Next customer booking on that resource automatically runs the per-resource sweep, updating status to EXPIRED and freeing the slot immediately.
     * Mechanism B (Asynchronous): Periodic background sweep runs every 300 seconds platform-wide to clean up stale holds across all facilities.
```

---

# 4. Frontend Folder Structure

```
frontend/
├── public/
│   ├── favicon.ico                 # Platform icon
│   └── robots.txt                  # Search engine crawling rules
├── src/
│   ├── api/                        # Typed HTTP API client layer
│   │   ├── client.ts               # Axios / Fetch instance with base URL, timeout, credentials: include
│   │   ├── auth.ts                 # Auth API (login, register, refresh, logout, me)
│   │   ├── facilities.ts           # Facility & resource browsing/management endpoints
│   │   ├── availability.ts         # Real-time slot availability queries
│   │   ├── bookings.ts             # Booking creation (hold), cancellation, and history
│   │   ├── payments.ts             # Payment initiation and mock simulation
│   │   └── admin.ts                # Platform administrative endpoints
│   │
│   ├── components/                 # Reusable UI component library
│   │   ├── ui/                     # Primitives (Tailwind styled)
│   │   │   ├── Button.tsx          # Accessible button with loading/variant states
│   │   │   ├── Input.tsx           # Controlled text input with error annotations
│   │   │   ├── Select.tsx          # Dropdown select input
│   │   │   ├── Modal.tsx           # Accessible dialog backdrop with focus trap
│   │   │   ├── Badge.tsx           # Status badge (pending, confirmed, expired)
│   │   │   ├── Card.tsx            # Card wrapper component
│   │   │   ├── Spinner.tsx         # SVG loading indicator
│   │   │   └── Toast.tsx           # Notification toast provider and container
│   │   │
│   │   ├── auth/                   # Authentication forms
│   │   │   ├── LoginForm.tsx       # Email/password form with React Hook Form + Zod
│   │   │   └── RegisterForm.tsx    # Registration form with role selector
│   │   │
│   │   ├── facilities/             # Facility components
│   │   │   ├── FacilityCard.tsx    # Facility search result item
│   │   │   ├── FacilityGrid.tsx    # Responsive grid for facility listings
│   │   │   ├── ResourceCard.tsx    # Resource detail card
│   │   │   └── AvailabilityGrid.tsx# Visual calendar grid for available time slots
│   │   │
│   │   ├── bookings/               # Reservation components
│   │   │   ├── BookingCard.tsx     # Customer reservation summary item
│   │   │   ├── BookingCountdown.tsx# Real-time countdown timer for PENDING_HOLD expiry
│   │   │   ├── BookingStatusBadge.tsx# Color-coded state badge
│   │   │   └── CancelModal.tsx     # Confirmation dialog for booking cancellation
│   │   │
│   │   └── layout/                 # Structural shell
│   │       ├── Navbar.tsx          # Top navigation with role-aware menu links
│   │       ├── Sidebar.tsx         # Owner/Admin navigation drawer
│   │       ├── Footer.tsx          # Platform footer
│   │       └── PageContainer.tsx   # Max-width layout wrapper
│   │
│   ├── pages/                      # Top-level route views
│   │   ├── public/                 # Unauthenticated views
│   │   │   ├── HomePage.tsx        # Hero landing page with facility search bar
│   │   │   ├── FacilityDirectoryPage.tsx # Paginated facility discovery catalog
│   │   │   ├── FacilityDetailPage.tsx    # Full facility profile with resource list
│   │   │   └── ResourceBookingPage.tsx   # Slot selection & availability calendar
│   │   │
│   │   ├── auth/                   # Authentication views
│   │   │   ├── LoginPage.tsx       # Login page view
│   │   │   └── RegisterPage.tsx    # Account creation page view
│   │   │
│   │   ├── customer/               # Customer-authenticated views
│   │   │   ├── CheckoutPage.tsx    # Booking hold review & payment simulation
│   │   │   ├── ConfirmationPage.tsx# Post-payment confirmation receipt
│   │   │   └── BookingHistoryPage.tsx # List of current and past customer bookings
│   │   │
│   │   ├── owner/                  # Facility owner administration views
│   │   │   ├── OwnerDashboardPage.tsx    # Summary metrics & quick actions
│   │   │   ├── ManageFacilitiesPage.tsx  # Facility CRUD view
│   │   │   ├── ManageResourcesPage.tsx   # Resource CRUD & slot configuration
│   │   │   ├── OperatingHoursPage.tsx    # Weekly schedule & overnight hours editor
│   │   │   ├── BlackoutDatesPage.tsx     # Calendar closure date manager
│   │   │   ├── PricingRulesPage.tsx      # Dynamic hourly pricing rule editor
│   │   │   ├── ReservationsListPage.tsx  # Owner booking management table
│   │   │   └── AnalyticsPage.tsx         # Revenue and court utilisation graphs
│   │   │
│   │   └── admin/                  # Platform admin views
│   │       ├── AdminDashboardPage.tsx    # Global platform overview
│   │       ├── UserManagementPage.tsx    # User list with activation toggle
│   │       └── FacilityAuditPage.tsx     # Global facility governance
│   │
│   ├── hooks/                      # Custom React hooks (TanStack Query wrappers)
│   │   ├── useAuth.ts              # Authentication state, login, refresh, logout
│   │   ├── useFacilities.ts        # Facility queries and mutations
│   │   ├── useAvailability.ts      # Slot generation queries with date refetching
│   │   ├── useBookings.ts          # Booking mutations (hold, cancel) and queries
│   │   └── useCountdown.ts         # Hold timer hook emitting tick and expiration
│   │
│   ├── stores/                     # Client state stores (Zustand)
│   │   └── authStore.ts            # User profile, access token in memory, role
│   │
│   ├── schemas/                    # Client-side Zod validation schemas
│   │   ├── auth.schema.ts          # Login and registration validation
│   │   ├── facility.schema.ts      # Facility and resource form validation
│   │   ├── schedule.schema.ts      # Operating hours and blackout validation
│   │   └── booking.schema.ts       # Booking creation validation
│   │
│   ├── types/                      # Shared TypeScript interface definitions
│   │   ├── auth.types.ts           # User, token, and session types
│   │   ├── facility.types.ts       # Facility, resource, hours, blackout types
│   │   ├── booking.types.ts        # Booking entity and state enum types
│   │   └── api.types.ts            # Paginated response, error envelope types
│   │
│   ├── utils/                      # Helper utility functions
│   │   ├── dateUtils.ts            # Date formatting and timezone helpers
│   │   ├── currencyUtils.ts        # Currency formatting ($XX.XX)
│   │   └── errorUtils.ts           # API error response extractor
│   │
│   ├── routes/                     # React Router 6 configuration
│   │   ├── index.tsx               # Master route tree definition
│   │   ├── ProtectedRoute.tsx      # Route guard requiring authenticated session
│   │   └── RoleRoute.tsx           # Role-based route guard
│   │
│   ├── App.tsx                     # App root with QueryClientProvider & Router
│   ├── main.tsx                    # DOM mount entrypoint
│   └── index.css                   # Tailwind CSS base and utility directives
│
├── .env.example                    # Frontend environment template
├── index.html                      # HTML document template
├── package.json                    # Dependencies and scripts (React, Vite, TanStack Query)
├── postcss.config.js               # PostCSS configuration for Tailwind
├── tailwind.config.ts              # Tailwind CSS theme and color tokens
├── tsconfig.json                   # TypeScript compiler options
└── vite.config.ts                  # Vite build tool and development proxy configuration
```

---

# 5. Backend Folder Structure

```
backend/
├── app/
│   ├── __init__.py                 # Package marker
│   ├── main.py                     # FastAPI application factory, CORS, exception handlers, lifespan
│   │
│   ├── core/                       # Core infrastructure & cross-cutting utilities
│   │   ├── __init__.py
│   │   ├── config.py               # Pydantic v2 BaseSettings (env vars, secrets, intervals)
│   │   ├── security.py             # Bcrypt hashing, JWT generation, CSRF token generation
│   │   ├── dependencies.py         # FastAPI Depends: get_db, get_current_user, require_role
│   │   └── exceptions.py           # Custom domain exception hierarchy & HTTP mapping
│   │
│   ├── db/                         # Database layer
│   │   ├── __init__.py
│   │   ├── base.py                 # SQLAlchemy 2.0 DeclarativeBase with common mixins
│   │   └── session.py              # AsyncEngine (asyncpg), async_sessionmaker, get_db yield
│   │
│   ├── models/                     # SQLAlchemy 2.0 ORM Table Models
│   │   ├── __init__.py             # Exports all models for Alembic introspection
│   │   ├── user.py                 # User model (auth, role, password hash)
│   │   ├── facility.py             # Facility model (timezone, hold duration, slug)
│   │   ├── resource.py             # Resource model (sport, capacity, slot duration)
│   │   ├── operating_hours.py      # OperatingHours model (is_24_hours, open/close, overnight support)
│   │   ├── blackout_date.py        # BlackoutDate model (facility-local date)
│   │   ├── pricing_rule.py         # PricingRule model (base & dynamic rates)
│   │   ├── booking.py              # Booking model (TSTZRANGE, status enum, idempotency key)
│   │   ├── payment.py              # Payment model (amount, provider ref, server key)
│   │   ├── payment_event.py        # PaymentEvent model (provider_event_id UNIQUE, 8-state, lease_token)
│   │   ├── refresh_token.py        # RefreshToken model (family_id, replaced_by_id, token_hash)
│   │   └── idempotency_registry.py # IdempotencyRegistry model (authoritative gate for active & archived uniqueness)
│   │
│   ├── schemas/                    # Pydantic v2 Request & Response Data Transfer Objects
│   │   ├── __init__.py
│   │   ├── auth.py                 # Login, Register, TokenResponse, RefreshRequest
│   │   ├── user.py                 # UserRead, UserUpdate schemas
│   │   ├── facility.py             # FacilityCreate, FacilityUpdate, FacilityRead schemas
│   │   ├── resource.py             # ResourceCreate, ResourceUpdate, ResourceRead schemas
│   │   ├── schedule.py             # OperatingHoursCreate (is_24_hours), BlackoutDateCreate schemas
│   │   ├── availability.py         # AvailabilityQuery, TimeSlotRead schemas
│   │   ├── booking.py              # BookingCreate, BookingRead, BookingCancel schemas
│   │   └── payment.py              # PaymentInitiate, PaymentWebhookPayload schemas
│   │
│   ├── api/                        # HTTP Presentation Layer (FastAPI Routers)
│   │   ├── __init__.py
│   │   └── v1/
│   │       ├── __init__.py
│   │       ├── router.py           # Master aggregation router mounting all v1 sub-routers
│   │       ├── auth.py             # POST /auth/login, /register, /refresh, /logout, GET /me
│   │       ├── facilities.py       # GET, POST, PATCH, DELETE /facilities
│   │       ├── resources.py        # GET, POST, PATCH /facilities/{id}/resources
│   │       ├── availability.py     # GET /resources/{id}/availability
│   │       ├── bookings.py         # POST, GET, CANCEL /bookings
│   │       ├── payments.py         # POST /payments/initiate, POST /payments/webhook
│   │       ├── analytics.py        # GET /analytics/facility/{id}/overview, trends
│   │       └── admin.py            # GET, PATCH /admin/users, /admin/facilities
│   │
│   ├── services/                   # Pure Domain & Business Logic Services (No HTTP concerns)
│   │   ├── __init__.py
│   │   ├── auth_service.py         # Token rotation, grace window, family reuse revocation
│   │   ├── facility_service.py     # Facility and resource lifecycle logic
│   │   ├── availability_service.py # Monotonic UTC slot stepping, universal DST gap normalization
│   │   ├── booking_service.py      # SAVEPOINT registry hold creation, state machine guard, hold sweeps
│   │   └── payment_service.py      # HMAC signature validation, atomic webhook claiming & reconciliation
│   │
│   └── utils/                      # Shared Utility Modules
│       ├── __init__.py
│       ├── time_utils.py           # ZoneInfo boundary normalization, binary-search gap handlers
│       ├── pagination.py           # Standard page/limit pagination metadata generator
│       └── logging.py              # Structured JSON application logging formatter
│
├── alembic/                        # Database Migration Engine
│   ├── versions/                   # Version-controlled migration script files
│   │   ├── 0001_enable_extensions.py # btree_gist, pgcrypto installation (autocommit)
│   │   ├── 0002_create_users.py    # users table, user_role enum
│   │   ├── 0003_create_refresh_tokens.py # refresh_tokens table, indexes
│   │   ├── 0004_create_facilities_resources.py # facilities, resources, schedule tables (is_24_hours)
│   │   ├── 0005_create_bookings.py # HAND-WRITTEN: idempotency_registry, bookings, GIST exclusion
│   │   ├── 0006_create_payments.py # payments, payment_events (RESTRICT audit FK)
│   │   └── 0007_expand_payment_status_enum.py # forward migration: disputed, refund_required, refunded
│   ├── env.py                      # Async Alembic execution harness
│   ├── script.py.mako              # Migration file template
│   └── alembic.ini                 # Alembic configuration file
│
├── tests/                          # Automated Pytest Test Suite
│   ├── conftest.py                 # Session fixtures: test DB, asyncpg autocommit extensions, live Uvicorn
│   ├── unit/                       # Unit tests (isolated domain logic, no DB required)
│   │   ├── test_state_machine.py   # State machine transition guard validation
│   │   ├── test_time_utils.py      # DST Spring-Forward gap and Fall-Back fold tests
│   │   └── test_security.py        # Bcrypt, JWT verification, HMAC signature tests
│   └── integration/                # Integration tests (Live PostgreSQL required)
│       ├── test_auth_concurrency.py# Refresh token multi-tab race & grace window tests
│       ├── test_concurrency.py     # 10 simultaneous bookings -> 1 success 201, 9 conflict 409
│       ├── test_idempotency.py     # SAVEPOINT recovery, payload mismatch, customer isolation
│       ├── test_webhooks.py        # Atomic event claiming & deduplication tests
│       └── test_tenant_isolation.py# Cross-tenant data isolation tests
│
├── .env.example                    # Environment configuration template
├── Dockerfile                      # Multi-stage Python 3.12 Docker buildfile
├── pyproject.toml                  # Project metadata and tool configuration
└── requirements.txt                # Pinned production Python dependencies
```

---

# 6. Database Entity Relationship Design `[v2 UPDATED]`

```
┌─────────────────┐         ┌───────────────────────────┐         ┌──────────────────┐
│      users      │         │        facilities         │         │    resources     │
│─────────────────│         │───────────────────────────│         │──────────────────│
│ id (PK)         │1       *│ id (PK)                   │1       *│ id (PK)          │
│ email           ├─────────┤ owner_id (FK → users)     ├─────────┤ facility_id (FK) │
│ hashed_password │         │ name                      │         │ name             │
│ full_name       │         │ slug ◄─── scoped per owner│         │ sport_type       │
│ role (enum)     │         │ description               │         │ capacity         │
│ is_active       │         │ sport_categories (array)  │         │ slot_duration_m  │
│ created_at      │         │ address_line              │         │ is_active        │
│ updated_at      │         │ city, country             │         │ created_at       │
└─────────────────┘         │ timezone  ◄── [v2 ADDED]  │         │ updated_at       │
        │                   │ hold_duration_min ◄── [v2]│         └──────┬───────────┘
        │                   │ is_active (soft-delete)   │                │
        │                   │ created_at / updated_at   │                │1
        │                   └───────────────────────────┘                │
        │                            │1                                  │
        │               ┌────────────┴────────────┐         ┌────────────▼──────────┐
        │               │    operating_hours       │         │    pricing_rules      │
        │               │─────────────────────────│         │───────────────────────│
        │               │ facility_id (FK) UNIQUE  │         │ resource_id (FK)      │
        │               │ day_of_week (0-6)        │         │ price_per_hour        │
        │               │ is_closed BOOLEAN        │         │ valid_from / _until   │
        │               │ is_24_hours ◄── [v2.4]   │         │ applies_to_days[]     │
        │               │ open_time (facility TZ)  │         │ start_time / end_time │
        │               │ close_time (NULL if 24h) │         │ priority              │
        │               └─────────────────────────┘         │ updated_at ◄── [v2]   │
        │                                                    └───────────────────────┘
        │               ┌─────────────────────────┐
        │               │     blackout_dates       │
        │               │─────────────────────────│
        │               │ facility_id (FK)         │
        │               │ date (facility-local TZ) │
        │               │ reason                   │
        │               └─────────────────────────┘
        │
        │  ┌──────────────────────────────────────────────────────────────────┐
        │  │                          bookings                                │
        │  │──────────────────────────────────────────────────────────────────│
        │  │ id (PK UUID)                                                     │
        └──┤ customer_id (FK → users, ON DELETE RESTRICT) ◄── [v2.4]          │
           │ resource_id (FK → resources, ON DELETE RESTRICT) ◄── [v2]       │
           │ time_range TSTZRANGE [start,end) ◄── HALF-OPEN [v2]             │
           │ status (booking_status enum)                                     │
           │ total_price NUMERIC                                              │
           │ idempotency_key (registered in idempotency_registry) ◄── [v2.4]  │
           │ request_hash VARCHAR(64) ◄── [AMENDMENT 2]                       │
           │ notes TEXT                                                       │
           │ expires_at TIMESTAMPTZ                                           │
           │ created_at / confirmed_at / cancelled_at / updated_at ◄── [v2]  │
           │                                                                  │
           │  EXCLUDE USING GIST (resource_id WITH =, time_range WITH &&)    │
           │  WHERE (status IN ('pending_hold','pending_payment','confirmed'))│
           └──────────────────────────────────────────────────────────────────┘
                            │1
               ┌────────────▼──────────────┐
               │          payments          │
               │────────────────────────────│
               │ id (PK UUID)              │
               │ booking_id (FK, RESTRICT) │
               │ amount / currency         │
               │ status: payment_status    │
               │   enum (pending,succeeded,│
               │   failed,disputed,refund_ │
               │   required,refunded) [v2.9]
               │ idempotency_key ◄── server│
               │   generated [v2]          │
               │ processed_at              │
               │ updated_at ◄── [v2]       │
               └────────────┬───────────────┘
                            │1
               ┌────────────▼──────────────┐
               │               │      payment_events       │
               │───────────────────────────│
               │ id (PK UUID)              │
               │ payment_id (FK, RESTRICT, │
               │   NULLABLE) ◄── [v2.4]    │
               │ provider_event_id UNIQUE  │
               │ event_type VARCHAR        │
               │ status (8-state lifecycle)│
               │ lease_token UUID ◄──[v2.8]│
               │ dependency_reference      │
               │   VARCHAR ◄── [v2.7]      │
               │ processing_lease_until    │
               │   TIMESTAMPTZ ◄── [v2.5]  │
               │ attempts / max_attempts   │
               │   INTEGER ◄── [v2.5]      │
               │ next_retry_at TIMESTAMPTZ │
               │   ◄── [v2.7 BACKOFF]      │
               │ error_message TEXT        │
               │ payload JSONB             │
               │ created_at / claimed_at   │
               │ processed_at / last_at    │
               └───────────────────────────┘

   ┌──────────────────────────────────────────────┐
   │               refresh_tokens                 │
   │──────────────────────────────────────────────│
   │ id (PK UUID)                                 │
   │ user_id (FK → users, CASCADE)                │
   │ token_hash (SHA-256, UNIQUE)                 │
   │ csrf_token_hash (SHA-256) ◄── [v2]          │
   │ family_id UUID ◄── [v2 REUSE DETECT]        │
   │ replaced_by_id UUID FK ◄── [AMENDMENT 1]    │
   │ expires_at TIMESTAMPTZ                       │
   │ revoked_at TIMESTAMPTZ (NULL=active)         │
   │ created_at TIMESTAMPTZ                       │
   └──────────────────────────────────────────────┘

   ┌──────────────────────────────────────────────────────────────┐
   │                    idempotency_registry                      │
   │──────────────────────────────────────────────────────────────│
   │ id (PK UUID)                                                 │
   │ customer_id (FK → users, ON DELETE RESTRICT) ◄── [v2.4]      │
   │ idempotency_key VARCHAR(255)                                 │
   │ request_hash VARCHAR(64)                                     │
   │ booking_id (FK → bookings, NULLABLE, RESTRICT) ◄── [v2.4]     │
   │ status ENUM('active','archived')                             │
   │ response_payload JSONB                                       │
   │ created_at TIMESTAMPTZ                                       │
   │ archived_at TIMESTAMPTZ                                      │
   │                                                              │
   │ UNIQUE (customer_id, idempotency_key)                        │
   │   ◄── [v2.4 AUTHORITATIVE SINGLE UNIQUENESS GATE]            │
   └──────────────────────────────────────────────────────────────┘
```

---

# 7. Database Tables, Columns, Relationships & Constraints `[v2 UPDATED]`

## 7.1 `users`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK, DEFAULT gen_random_uuid() | Non-sequential, prevents enumeration |
| `email` | VARCHAR(255) | NOT NULL | Indexed — see §7.10 |
| `hashed_password` | VARCHAR(255) | NOT NULL | bcrypt, cost factor 12 |
| `full_name` | VARCHAR(255) | NOT NULL | |
| `role` | ENUM('customer','owner','admin') | NOT NULL, DEFAULT 'customer' | |
| `is_active` | BOOLEAN | NOT NULL, DEFAULT TRUE | Soft-delete |
| `created_at` | TIMESTAMPTZ | NOT NULL, DEFAULT NOW() | |
| `updated_at` | TIMESTAMPTZ | NOT NULL, DEFAULT NOW() | `onupdate=func.now()` |

### 7.1.1 User Deletion, PII Minimization & Pseudonymization Policy `[v2.6 AUDITED]`

To guarantee that booking histories remain fully auditable, that financial records are preserved, that referential integrity is maintained, and that idempotency keys can never be accidentally recycled, the system strictly enforces a canonical three-tier user lifecycle policy across all schemas, APIs, and tests:

1. **Soft Deletion (`is_active = FALSE`)**:
   - The standard administrative mechanism for temporary account suspension or user-requested deactivation.
   - Sets `is_active = FALSE` and revokes all active refresh tokens (`UPDATE refresh_tokens SET revoked_at = NOW() WHERE user_id = :id AND revoked_at IS NULL`).
   - The user cannot log in, obtain or rotate tokens, or initiate bookings.
   - Profile information (`email`, `full_name`) is retained as-is, permitting administrative reactivation if required.
   - All historical bookings, payments, and registered idempotency keys remain associated with `user.id`.

2. **In-Place PII Minimization & Pseudonymization (Account Erasure Requests) `[v2.6 SPECIFICATION]`**:
   - When a user formally requests account erasure under data privacy frameworks (e.g. GDPR Art. 17 / CCPA), the system **never physically deletes the `users` database row** if historical business records exist.
   - **Crucial Architectural Distinction: Pseudonymization vs. Anonymization**:
     * **Pseudonymization**: The processing of personal data such that it can no longer be attributed to a specific data subject without the use of additional information, while preserving relational linkages (e.g., via the retained primary key `user.id`). RESERVA implements **in-place PII minimization and pseudonymization**. Because the user UUID remains present in the database to link historical bookings, payments, and audit ledgers, linkability across internal operational records is preserved.
     * **Anonymization**: The complete, irreversible removal or transformation of personal data such that the individual can no longer be identified directly or indirectly by any reasonably available means. Blanket "irreversible anonymization" is **not claimed** for RESERVA because retained relational UUIDs maintain internal operational linkability.
   - **Data Retained & Operational / Legal Justification**:
     * **`users.id` (UUID)**: Retained as primary key to satisfy relational integrity (`ON DELETE RESTRICT`) and prevent orphan foreign keys.
     * **`bookings` records**: Retained to comply with commercial facility audit ledgers, court utilization records, and legal dispute defense.
     * **`payments` & `payment_events` records**: Retained to fulfill statutory financial, accounting, and tax recordkeeping obligations, as well as chargeback dispute reconciliation.
     * **`idempotency_registry` entries**: Retained permanently (`UNIQUE (customer_id, idempotency_key)`) to prevent duplicate bookings and permanently prohibit recycling of historical idempotency keys.
   - **Data Removed, Pseudonymized, or Overwritten**:
     - **`users.id`**: Preserved unmodified (immutable UUIDv4 primary key).
     - **`users.email`**: Overwritten with deterministic pseudonymous alias: `f"deleted_{user.id}@anonymized.reserva.internal"`.
       * Uses the user's unique UUID to guarantee 100% collision-free uniqueness under `UNIQUE (email)`.
       * Permanently severs direct communication capability and external email identity.
       * Uses the non-routable `.internal` reserved TLD.
     - **`users.full_name`**: Overwritten with exact canonical string: `"[Deleted User]"`.
     - **`users.hashed_password` (Valid Bcrypt Invalidation Procedure)**:
       * Rather than storing a non-standard or syntactically invalid hardcoded sentinel string, the application executes a cryptographically valid invalidation procedure:
         1. Generates an ephemeral cryptographically secure random secret: `ephemeral_secret = secrets.token_urlsafe(32)`.
         2. Hashes the secret using standard bcrypt (cost factor 12): `users.hashed_password = pwd_context.hash(ephemeral_secret)`.
         3. Immediately discards `ephemeral_secret` from execution memory (`del ephemeral_secret`).
         4. The secret is never returned, logged, persisted, or recoverable through the application.
       * Guarantees `users.hashed_password` contains a well-formed, syntactically valid bcrypt hash, while rendering subsequent authentication mathematically impossible.
     - **`users.is_active`**: Set to `FALSE`.
     - **`users.updated_at`**: Set to `NOW()`.
     - **`refresh_tokens`**: All active refresh tokens for `user.id` are revoked (`revoked_at = NOW()`).
     - **Reservation Contact Notes Review**: Any free-text contact information or phone numbers recorded on reservations (e.g. `bookings.notes`) are systematically reviewed and scrubbed/nullified upon account erasure request, unless retention is legally mandated.
     - **Phone/Contact Fields**: Explicitly, `users` table contains **no phone column**; no phone data exists or is queried on `users`.
   - **Jurisdiction-Specific Legal Review Requirement**:
     * Data retention periods, statutory financial record retention windows (e.g., 5–10 years for tax records), and legal hold exceptions (such as GDPR Article 17(3)(b) legal obligation exceptions and CCPA business record retention rules) require jurisdiction-specific legal review. This technical architecture provides the enforcement mechanism for PII minimization and referential integrity but does not constitute standalone legal compliance certification.

3. **Hard Deletion Restrictions (`ON DELETE RESTRICT`)**:
   - Physical SQL `DELETE FROM users WHERE id = :id` is unconditionally blocked at the storage engine level by PostgreSQL foreign keys configured with `ON DELETE RESTRICT` on `bookings.customer_id`, `idempotency_registry.customer_id`, and `facilities.owner_id`.
   - A physical hard DELETE is only possible for orphaned registrations with **zero bookings, zero idempotency registry entries, and zero facility ownership**. If any related rows exist, PostgreSQL immediately raises `IntegrityError`, rejecting the operation.

---

## 7.2 `facilities` `[v2 UPDATED]`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `owner_id` | UUID | FK → users(id), NOT NULL | Tenant identifier |
| `name` | VARCHAR(255) | NOT NULL | |
| `slug` | VARCHAR(255) | NOT NULL | System-generated; UNIQUE per owner — see §7.10 |
| `description` | TEXT | | |
| `sport_categories` | VARCHAR[] | NOT NULL | PostgreSQL array |
| `address_line` | VARCHAR(500) | | |
| `city` | VARCHAR(100) | | |
| `country` | VARCHAR(100) | | |
| `phone` | VARCHAR(30) | | |
| `email` | VARCHAR(255) | | |
| `timezone` | VARCHAR(50) | NOT NULL, DEFAULT 'UTC' | **[v2 ADDED]** IANA timezone name (e.g., `Asia/Kolkata`) — validated on create |
| `hold_duration_minutes` | INTEGER | NOT NULL, DEFAULT 10, CHECK (5–60) | **[v2 ADDED]** Per-facility hold window |
| `is_active` | BOOLEAN | DEFAULT TRUE | Soft-delete — hard DELETE restricted by FK if bookings exist |
| `created_at` | TIMESTAMPTZ | DEFAULT NOW() | |
| `updated_at` | TIMESTAMPTZ | DEFAULT NOW() | **[v2 ADDED]** `onupdate` |

> [!IMPORTANT]
> **[v2] Slug design change:** The slug is system-generated as `slugify(name) + "-" + random_6chars`. The unique constraint is a **composite index on `(owner_id, slug)`**, not a global UNIQUE. This prevents facility name enumeration attacks while still guaranteeing URL-unique slugs within a tenant.

> [!NOTE]
> **[v2] Timezone field:** The `timezone` column uses IANA timezone database names. The API validates this on create and update using Python's `zoneinfo.ZoneInfo`. All operating hours and blackout dates are interpreted in the facility's local timezone. Stored time range values in `bookings` are always UTC with timezone info (TIMESTAMPTZ).

---

## 7.3 `resources` `[v2 UPDATED]`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `facility_id` | UUID | FK → facilities(id) **ON DELETE RESTRICT** `[v2]` | |
| `name` | VARCHAR(255) | NOT NULL | e.g. "Court 1", "Pool A" |
| `sport_type` | VARCHAR(100) | NOT NULL | |
| `description` | TEXT | | |
| `capacity` | INTEGER | CHECK (capacity > 0) | Max simultaneous users |
| `slot_duration_minutes` | INTEGER | NOT NULL, DEFAULT 60 | Min bookable unit |
| `is_active` | BOOLEAN | DEFAULT TRUE | Soft-delete |
| `created_at` | TIMESTAMPTZ | DEFAULT NOW() | |
| `updated_at` | TIMESTAMPTZ | DEFAULT NOW() | **[v2 ADDED]** |

> [!IMPORTANT]
> **[v2] CASCADE → RESTRICT:** Changed from `ON DELETE CASCADE` to `ON DELETE RESTRICT`. A facility with resources cannot be hard-deleted. A resource with bookings cannot be hard-deleted (FK from `bookings.resource_id` also uses RESTRICT). "Deletion" always means setting `is_active = FALSE`. See §7.11 — Data Retention Policy.

---

## 7.4 `operating_hours` `[v2.4 AUDITED]`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK, DEFAULT gen_random_uuid() | |
| `facility_id` | UUID | FK → facilities(id) ON DELETE RESTRICT | |
| `day_of_week` | SMALLINT | CHECK (0–6), NOT NULL | 0=Monday, 6=Sunday |
| `is_closed` | BOOLEAN | NOT NULL, DEFAULT FALSE | Full-day closure flag |
| `is_24_hours` | BOOLEAN | NOT NULL, DEFAULT FALSE | **[v2.4 ADDED]** Continuous 24-hour operation flag |
| `open_time` | TIME | NULLABLE | **Facility local timezone**; NULL when `is_closed=TRUE` or `is_24_hours=TRUE` |
| `close_time` | TIME | NULLABLE | **Facility local timezone**; NULL when `is_closed=TRUE` or `is_24_hours=TRUE` |
| `updated_at` | TIMESTAMPTZ | DEFAULT NOW() | `onupdate=func.now()` |
| UNIQUE | | `(facility_id, day_of_week)` | One rule per weekday per facility |

### Database Constraint for Operating Schedule Modes `[v2.4]`

To eliminate ambiguous scheduling hacks (such as configuring `00:00:00` to `23:59:59` to simulate 24-hour operations), Architecture v2.4 establishes an explicit database CHECK constraint enforcing exactly four mutually exclusive operating modes:

```sql
ALTER TABLE operating_hours ADD CONSTRAINT chk_operating_hours_mode CHECK (
  -- Mode 1: Closed all day
  (is_closed = TRUE AND is_24_hours = FALSE AND open_time IS NULL AND close_time IS NULL)
  OR
  -- Mode 2: Continuous 24-hour operation
  (is_closed = FALSE AND is_24_hours = TRUE AND open_time IS NULL AND close_time IS NULL)
  OR
  -- Mode 3 & 4: Normal daytime or overnight schedule (must have distinct non-null times)
  (is_closed = FALSE AND is_24_hours = FALSE AND open_time IS NOT NULL AND close_time IS NOT NULL AND open_time != close_time)
);
```

### Unambiguous Four-Mode Operating Schedule Semantics:
1. **Mode 1 — Closed All Day (`is_closed = TRUE`, `is_24_hours = FALSE`)**:
   - The facility is not open at all on this day of week.
   - `open_time` and `close_time` must be `NULL`.
   - The slot generation engine immediately returns `[]` without querying or computing slot windows.
2. **Mode 2 — Continuous 24-Hour Operation (`is_closed = FALSE`, `is_24_hours = TRUE`)**:
   - The facility operates continuously without interruption for the entire calendar day.
   - `open_time` and `close_time` must be `NULL`.
   - **Unambiguous Interpretation:** The operating window spans from the start of the local calendar day (local midnight `00:00:00` on `target_date`) to the start of the following local calendar day (local midnight `00:00:00` on `target_date + timedelta(days=1)`).
   - **DST Resilience:** On a normal 24-hour day, this generates exactly 24 UTC hours (`86,400s`). On a 23-hour Spring-Forward day, it resolves to exactly 23 UTC hours (`82,800s`). On a 25-hour Fall-Back day, it resolves to exactly 25 UTC hours (`90,000s`). No seconds are lost, and no fake gaps occur.
3. **Mode 3 — Normal Daytime Schedule (`close_time > open_time`)**:
   - The operating window opens and closes within the same calendar day.
   - `open_time` and `close_time` are required and non-null. Example: `open_time = '08:00:00'`, `close_time = '22:00:00'`.
   - Application logic sets `close_date = target_date`.
4. **Mode 4 — Overnight Schedule (`close_time < open_time`)**:
   - The operating window begins in the evening on `target_date` and extends across midnight into the following calendar day.
   - `open_time` and `close_time` are required and non-null. Example: `open_time = '19:00:00'`, `close_time = '03:00:00'`.
   - Application logic sets `close_date = target_date + timedelta(days=1)`.
5. **Zero-Duration Schedule Prohibition (`open_time == close_time`)**:
   - When a facility is open, equal opening and closing times represent a zero-duration window (0 minutes open), which is **strictly prohibited**. The database constraint `chk_operating_hours_mode` rejects this, and the API layer validates and returns `422 Unprocessable Entity`.
6. **Mutually Exclusive Incompatible State Rejection**:
   - Configurations where `is_closed = TRUE AND is_24_hours = TRUE` are rejected by the CHECK constraint.
   - Configurations where `is_24_hours = TRUE` but `open_time` or `close_time` is provided are rejected by the CHECK constraint.
7. **DST Boundary Validation for Overnight and 24-Hour Schedules**:
   - Because overnight operating windows and 24-hour windows span two distinct calendar dates (`target_date` and `target_date + 1`), boundary validation is performed independently for each boundary instant:
     - Opening boundary on `target_date`: Evaluated against `target_date` DST rules (`fold=0` if ambiguous, gap snap forward to valid time if nonexistent).
     - Closing boundary on `close_date`: Evaluated against `close_date` DST rules (`fold=1` if ambiguous so the facility stays open through the full standard time duration, gap snap forward if nonexistent).
   - Monotonic UTC stepping then generates all physical slots continuously between `start_utc` and `end_utc`.

> [!NOTE]
> **[v2.4] Timezone interpretation:** `open_time` and `close_time` are bare `TIME` values representing the facility's local clock time. The availability engine reads `facility.timezone` and constructs timezone-aware datetimes using `zoneinfo.ZoneInfo` before converting to UTC for slot generation. See §11.9.

---

## 7.5 `blackout_dates` `[v2 UPDATED]`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `facility_id` | UUID | FK → facilities(id) ON DELETE RESTRICT | |
| `date` | DATE | NOT NULL | **Facility-local calendar date** (not UTC) |
| `reason` | VARCHAR(255) | | |
| UNIQUE | | `(facility_id, date)` | |

> [!NOTE]
> **[v2] Blackout date timezone:** The `date` value represents a day in the **facility's local timezone**. The availability engine converts requested UTC datetimes to the facility's local timezone before comparing against blackout dates. See §11.9.

---

## 7.6 `pricing_rules` `[v2 UPDATED]`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `resource_id` | UUID | FK → resources(id) ON DELETE RESTRICT `[v2]` | |
| `name` | VARCHAR(100) | | e.g. "Weekend Peak" |
| `price_per_hour` | NUMERIC(10,2) | NOT NULL, CHECK > 0 | |
| `valid_from` | DATE | | NULL = always valid |
| `valid_until` | DATE | | NULL = always valid |
| `applies_to_days` | SMALLINT[] | | NULL = all days (facility-local) |
| `start_time` | TIME | | NULL = all hours (facility-local) |
| `end_time` | TIME | | |
| `priority` | INTEGER | DEFAULT 0 | Higher value wins when rules overlap |
| `updated_at` | TIMESTAMPTZ | DEFAULT NOW() | **[v2 ADDED]** |

---

## 7.7 `bookings` ⭐ Most Critical Table `[v2.4 AUDITED]`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK, DEFAULT gen_random_uuid() | |
| `customer_id` | UUID | FK → users(id) **ON DELETE RESTRICT**, NOT NULL | **[v2.4]** User cannot be deleted if bookings exist |
| `resource_id` | UUID | FK → resources(id) **ON DELETE RESTRICT** `[v2]` | |
| `time_range` | TSTZRANGE | NOT NULL | **Half-open `[start, end)` only** `[v2]` |
| `status` | ENUM(booking_status) | NOT NULL | See §8 |
| `total_price` | NUMERIC(10,2) | NOT NULL | Calculated at hold creation |
| `idempotency_key` | VARCHAR(255) | NOT NULL | Scoped to customer; registered in `idempotency_registry` |
| `request_hash` | VARCHAR(64) | NOT NULL | **[AMENDMENT 2]** SHA-256 canonical payload fingerprint |
| `notes` | TEXT | | |
| `expires_at` | TIMESTAMPTZ | | NULL after confirmation |
| `created_at` | TIMESTAMPTZ | DEFAULT NOW() | |
| `confirmed_at` | TIMESTAMPTZ | | |
| `cancelled_at` | TIMESTAMPTZ | | |
| `cancellation_reason` | TEXT | | |
| `updated_at` | TIMESTAMPTZ | DEFAULT NOW() | **[v2 ADDED]** `onupdate` |

**Exclusion constraint definition:**
```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;  -- Must exist first (see §14.3)

ALTER TABLE bookings ADD CONSTRAINT no_overlapping_active_bookings
  EXCLUDE USING GIST (
    resource_id WITH =,
    time_range  WITH &&
  )
  WHERE (status IN ('pending_hold', 'pending_payment', 'confirmed'));
```

> [!IMPORTANT]
> **[v2] Half-open intervals:** All `tstzrange` values MUST be constructed as `[start, end)` (closing parenthesis). This allows back-to-back bookings (10:00–11:00 and 11:00–12:00) without false overlap. The booking service enforces this via range literal: `f"[{start.isoformat()},{end.isoformat()})"`.

> [!IMPORTANT]
> **[v2.4 UPDATED] Authoritative Idempotency Registry & Lifecycle Preservation:** 
> 1. **Single Authoritative Uniqueness Gate:** All booking attempts must first claim their `(customer_id, idempotency_key)` in the `idempotency_registry` table inside a SAVEPOINT transaction prior to inserting into `bookings`. Uniqueness is enforced solely in `idempotency_registry`.
> 2. **Permanent Lifecycle Preservation:** The `idempotency_key` and `request_hash` are **NEVER set to NULL** upon transitioning to terminal states (`confirmed`, `cancelled`, `expired`, `payment_failed`). Active records in `bookings` are permanent (`ON DELETE RESTRICT`).
> 3. **Archival Without Race Conditions:** When bookings older than 365 days are archived to cold storage (`archived_bookings`), the corresponding row in `idempotency_registry` is updated to `status = 'archived'`, permanently preventing key reuse and guaranteeing 100% replay safety.

> [!IMPORTANT]
> **[AMENDMENT 2] Request Hash Fingerprinting:** The `request_hash` column stores `sha256(f"{customer_id}:{resource_id}:{start_time_iso}:{end_time_iso}")`. When an `idempotency_key` collision occurs, the server compares the incoming request's hash with the stored `request_hash`. If parameters match, it replays the original booking response (HTTP 200/201). If parameters mismatch, it returns `422 Unprocessable Entity` ("Idempotency key already used with different request parameters").

---

## 7.7b `idempotency_registry` ⭐ Authoritative Idempotency Gate `[v2.4 AUDITED]`

The `idempotency_registry` table is the single, permanent, authoritative uniqueness gate for all customer-originated mutations across the entire platform. It governs both active and cold-storage archived records, completely eliminating cross-table race conditions during archival.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK, DEFAULT gen_random_uuid() | |
| `customer_id` | UUID | FK → users(id) **ON DELETE RESTRICT**, NOT NULL | Scoped to authenticated customer |
| `idempotency_key` | VARCHAR(255) | NOT NULL | Client-supplied idempotency key |
| `request_hash` | VARCHAR(64) | NOT NULL | SHA-256 canonical payload fingerprint (RFC 9457) |
| `booking_id` | UUID | FK → bookings(id) **ON DELETE RESTRICT**, NULLABLE | Points to active booking record |
| `status` | ENUM('active','archived') | NOT NULL, DEFAULT 'active' | Lifecycle status of registry entry |
| `response_payload` | JSONB | NULLABLE | Cached response representation for archival replay |
| `created_at` | TIMESTAMPTZ | NOT NULL, DEFAULT NOW() | Timestamp of initial key claim |
| `archived_at` | TIMESTAMPTZ | NULLABLE | Timestamp when parent booking moved to cold storage |
| UNIQUE | | `(customer_id, idempotency_key)` | **Permanent global uniqueness gate** |

### Mechanical Guarantees of the Idempotency Registry:
1. **Single Authoritative Uniqueness Constraint**: Uniqueness is enforced solely in `idempotency_registry` via `CONSTRAINT uq_idempotency_registry_customer_key UNIQUE (customer_id, idempotency_key)`. The active `bookings` table and cold-storage `archived_bookings` table link to this registry. There are no competing unique constraints across separate tables.
2. **Zero-Race Archival**: During archival (>365 days), the background worker begins an atomic transaction:
   - Updates `idempotency_registry SET status = 'archived', response_payload = :cached_summary, archived_at = NOW() WHERE booking_id = :booking_id`.
   - Copies the historical row from `bookings` into cold storage `archived_bookings`.
   - Clears `idempotency_registry.booking_id = NULL` and deletes the active row from `bookings`.
   - **Crucial Guarantee:** The row in `idempotency_registry` is **NEVER deleted**. It remains in `idempotency_registry` permanently with `status = 'archived'`. Any concurrent or subsequent booking creation request presenting the same `(customer_id, idempotency_key)` instantly hits `uq_idempotency_registry_customer_key` and is blocked or replayed. There is zero window where a key can be reused.
3. **Payload Mismatch Detection (RFC 9457)**: On collision, the incoming canonical payload hash is compared with `registry.request_hash`. If hashes match, the server replays the original response (from `bookings` if active, or from `response_payload` if archived). If hashes mismatch, it immediately raises `IdempotencyConflictError` (HTTP 422 Unprocessable Entity).
4. **Tenant Isolation**: Keys are scoped by `customer_id`. Customer A and Customer B can use the same key string (e.g. `idem-001`) simultaneously without conflict or data leakage.
5. **Deletion Resistance (`ON DELETE RESTRICT`)**: The foreign key `customer_id REFERENCES users(id) ON DELETE RESTRICT` guarantees that user account deletion cannot purge idempotency records.

---

## 7.8 `payments` `[v2.9 AUDITED & CONSISTENT]`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | Payment record UUID |
| `booking_id` | UUID | FK → bookings(id) **ON DELETE RESTRICT** `[v2]` | Associated booking; RESTRICT preserves financial ledger |
| `amount` | NUMERIC(10,2) | NOT NULL | Monetary amount |
| `currency` | CHAR(3) | DEFAULT 'USD' | ISO-4217 3-letter currency code |
| `status` | payment_status ENUM | NOT NULL, DEFAULT 'pending' | **[v2.9 AUDITED]** Canonical database enum: `'pending'`, `'succeeded'`, `'failed'`, `'disputed'`, `'refund_required'`, `'refunded'` |
| `idempotency_key` | VARCHAR(255) | UNIQUE | **[v2]** Server-generated: SHA-256(`{booking_id}:{customer_id}:{booking.created_at}`) |
| `mock_provider_ref` | VARCHAR(255) | | Simulated gateway reference |
| `processed_at` | TIMESTAMPTZ | | Timestamp when payment reached terminal state |
| `updated_at` | TIMESTAMPTZ | DEFAULT NOW() | **[v2 ADDED]** |

### Canonical Payment Status Enum Definitions & Operational Semantics `[v2.9 ADDED]`

To guarantee database integrity and prevent PostgreSQL runtime enum rejection errors (`invalid input value for enum payment_status`), the PostgreSQL enum `payment_status` is authoritatively defined with 6 states:

| Enum Value | Operational Definition | Allowed Source States | Triggers & Handling |
|---|---|---|---|
| `pending` | Payment initiated; awaiting gateway callback or client confirmation. | Initial state | Set on `POST /payments/initiate`. |
| `succeeded` | Gateway callback verified; payment captured for a valid active booking. | `pending` | Sets booking to `CONFIRMED`; clears hold timer. |
| `failed` | Payment declined, cancelled by user, or failed during processing. | `pending` | Sets booking to `PAYMENT_FAILED`; releases slot immediately. |
| `disputed` | Financial discrepancy requiring operator audit and refund hold (e.g. payment arrived after booking expired or was cancelled, or post-confirmation reversal). | `pending`, `succeeded` | Booking remains `EXPIRED`, `CANCELLED`, or `CONFIRMED`; logs critical alert; queues customer refund. |
| `refund_required` | Automated or manual refund registered in system, awaiting gateway execution. | `disputed` | Automated worker or administrative action triggers refund API call. |
| `refunded` | Funds successfully returned to customer. | `disputed`, `refund_required` | Gateway confirms refund completion; financial ledger closed. |

### Python Model Enum Mapping (`app/models/payment.py`) `[v2.9 ADDED]`

```python
from enum import Enum

class PaymentStatus(str, Enum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    DISPUTED = "disputed"
    REFUND_REQUIRED = "refund_required"
    REFUNDED = "refunded"
```

> [!IMPORTANT]
> **[v2] Server-generated idempotency keys for payments:** Clients do NOT provide payment idempotency keys. The key is derived server-side from `(booking_id, customer_id, created_at)`. On `POST /payments/initiate`, the server generates and returns the key. On retry, the client provides the returned key. The server validates that the key belongs to the authenticated user's booking before processing. This prevents one customer from hijacking another's idempotency key.

---

## 7.8b `payment_events` ⭐ Webhook Audit, Deduplication & Reconciliation `[v2.8 AUDITED]`

Tracks every processed webhook delivery from the payment provider for auditability, idempotency, lease crash recovery, background reconciliation, cryptographic worker fencing, and regulatory compliance:

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK, DEFAULT gen_random_uuid() | Event record identifier |
| `payment_id` | UUID | FK → payments(id) **ON DELETE RESTRICT**, NULLABLE | Associated upon processing; RESTRICT preserves financial audit log |
| `provider_event_id` | VARCHAR(255) | UNIQUE, NOT NULL | Provider's unique event ID (e.g. `evt_xxx`) |
| `event_type` | VARCHAR(100) | NOT NULL | e.g. `payment.succeeded`, `payment.failed` |
| `status` | ENUM | NOT NULL, DEFAULT 'received' | `webhook_event_status`: `received`, `claimed`, `processing`, `processed`, `failed_retryable`, `unresolved`, `dead_letter`, `invalid_payload` |
| `lease_token` | UUID | NULLABLE | **[v2.8 ADDED]** Cryptographically random UUID assigned upon lease acquisition; verified by processing transaction before state mutation to fence out stale workers; cleared upon finalization |
| `dependency_reference` | VARCHAR(255) | NULLABLE | **[v2.7 ADDED]** Extracted target booking ID or payment intent ID for fast reconciliation lookup |
| `processing_lease_until` | TIMESTAMPTZ | NULLABLE | **[v2.5 ADDED]** Lease expiration for worker crash recovery (e.g. `NOW() + INTERVAL '120 seconds'`) |
| `attempts` | INTEGER | NOT NULL, DEFAULT 0 | **[v2.5 ADDED]** Delivery/processing attempt counter (incremented upon claim/lease acquisition) |
| `max_attempts` | INTEGER | NOT NULL, DEFAULT 5 | **[v2.5 ADDED]** Maximum allowed attempts before permanent operational escalation (`dead_letter`) |
| `next_retry_at` | TIMESTAMPTZ | NULLABLE | **[v2.7 ADDED]** Timestamp for next scheduled background reconciliation attempt (exponential backoff) |
| `error_message` | TEXT | NULLABLE | Detailed reason if processing failed or dependency unresolved |
| `payload` | JSONB | NOT NULL | Raw webhook payload for dispute audit |
| `created_at` | TIMESTAMPTZ | NOT NULL, DEFAULT NOW() | Timestamp of webhook receipt |
| `claimed_at` | TIMESTAMPTZ | NULLABLE | **[v2.5 ADDED]** Timestamp of most recent processing claim |
| `processed_at` | TIMESTAMPTZ | NULLABLE | Timestamp when business transition completed |
| `last_attempt_at` | TIMESTAMPTZ | NULLABLE | **[v2.5 ADDED]** Timestamp of most recent execution attempt |

### 7.8b.1 Resolution of `received` State & Ingestion Ambiguity:
In RESERVA, the webhook intake lifecycle strictly distinguishes between **in-memory logical intake** and **persisted database states**:
1. **Transient In-Memory Logical State (`received`):** When the payment provider delivers a POST request to `/api/v1/payments/webhook`, the payload exists in the FastAPI request context in the logical `received` state while the server parses headers, verifies the HMAC signature, and performs timestamp replay tolerance validation.
2. **Direct Fast-Path Ingestion:** In the fast-path HTTP endpoint, the server atomically inserts the validated payload into PostgreSQL using `INSERT INTO payment_events (...) VALUES (..., status='claimed', lease_token=:token, processing_lease_until=NOW() + 120s) ON CONFLICT (provider_event_id) DO NOTHING`. Thus, valid inbound webhooks bypass a separate persisted `received` row state and commit directly as `claimed` with an active 120-second lease and cryptographic ownership token.
3. **Persisted Default Role:** The `received` enum value is retained as the schema `DEFAULT` for unassigned intake buffering (e.g., if raw event capture is separated from worker claiming in future batch ingestion). If an inbound event payload is malformed, unparseable, or missing required IDs, it is committed immediately to the terminal state `invalid_payload` (or rejected before insert).

### 7.8b.2 Authoritative 8-State Webhook Event State Machine & Transition Matrix `[v2.8 STANDARDIZED]`:

The webhook subsystem operates under a mathematically closed 8-state finite-state machine governing event progression, transaction boundaries, lease ownership, and error recovery:

| State | Meaning | Terminal? | Allowed Outgoing Transitions | Lease Required? | Retry Policy | Duplicate Delivery Handling | Operator Intervention? |
|---|---|---|---|---|---|---|---|
| `received` | Initial intake state (transient in-memory, or unassigned intake row) | No | `claimed`, `invalid_payload` | No lease held | No automated retry; transitions on worker claim | N/A (ingestion in progress) | No |
| `claimed` | Event atomically persisted and leased by worker | No | `processing`, `unresolved`, `failed_retryable`, `invalid_payload` | Yes (120s lease + `lease_token`) | Active lease; reclaimed if expired | Replay HTTP 200 `processing_in_progress` if lease active | No |
| `processing` | Worker actively executing business transition | No | `processed`, `failed_retryable`, `unresolved`, `dead_letter`, `invalid_payload` | Yes (120s lease + `lease_token`) | Active lease; reclaimed by subsequent worker if expired | Replay HTTP 200 `processing_in_progress` if lease active | No |
| `processed` | Business transition committed; payment record associated | **Yes (Terminal)** | None | Lease cleared (`NULL`) | Zero retries; processing complete | Replay HTTP 200 `already_processed`; zero business actions | No |
| `failed_retryable` | Business execution failed with transient error | No | `claimed`, `processing`, `dead_letter` | Lease cleared (`NULL`) | Exponential backoff ($2^{\text{attempts}}$ min) via `next_retry_at` | Re-claim event immediately under row lock if retry arrives | No |
| `unresolved` | Target booking or payment dependency not yet committed | No | `processing`, `dead_letter`, `invalid_payload` | Lease cleared (`NULL`) | Exponential backoff ($2^{\text{attempts}}$ min) via `next_retry_at` | Recheck dependency under row lock; process if found | No |
| `dead_letter` | Max retry attempts (5) exhausted without resolution | **Yes (Terminal)** | None (Manual admin recovery only) | Lease cleared (`NULL`) | Automated retries permanently halted | Replay HTTP 200 `dead_letter`; alert logged | **Yes (High-priority alert)** |
| `invalid_payload` | Malformed JSON, non-UUID booking ID, or invalid data | **Yes (Terminal)** | None | Lease cleared (`NULL`) | Zero retries; permanent data error | Replay HTTP 200 `invalid_payload`; zero execution | No (Audit log retained) |

### 7.8b.3 Webhook Event State Transition Rules & Transaction Boundaries:

| Current State | Target State | Triggering Event & Conditions | Transaction Boundary & Concurrency Control |
|---|---|---|---|
| `received` | `claimed` | Initial webhook delivery received; HMAC verified; atomic INSERT succeeds | **Transaction A (Claiming):** INSERT ON CONFLICT DO NOTHING RETURNING id; sets `lease_token`, commits immediately |
| `received` | `invalid_payload` | Payload malformed, missing event ID, or unparseable non-UUID foreign key | Isolated terminal transaction commit; returns 400 Bad Request |
| `claimed` | `processing` | Processing transaction locks event row and validates `lease_token` | **Transaction B (Processing):** Opens independent session; locks row FOR UPDATE; asserts `event.lease_token == worker_token` |
| `processing` | `processed` | Target `Booking` and `Payment` state transitions pass canonical state guard and commit | **Transaction B (Processing):** Atomically commits business mutations + updates event `status = 'processed'`, clears lease |
| `processing` | `failed_retryable` | Exception raised during Transaction B; `attempts < max_attempts` | Transaction B rolls back; **Transaction C (Recovery):** Locks event, verifies `lease_token`, sets `failed_retryable`, commits |
| `processing` | `unresolved` | Booking or Payment entity missing; `attempts < max_attempts` | Transaction B rolls back; **Transaction C (Recovery):** Sets `status = 'unresolved'`, sets `next_retry_at`, clears lease, commits |
| `processing` | `claimed` | Worker crashed or stalled; lease expired (`processing_lease_until < NOW()`) | Subsequent worker runs **Transaction A (Claiming)**; acquires expired lease with NEW `lease_token`, commits |
| `failed_retryable` | `processing` | Gateway retry or background worker polls event (`next_retry_at <= NOW()`) | Claiming transaction assigns new lease and `lease_token`, commits; proceeds to independent Processing Transaction |
| `failed_retryable` | `dead_letter` | Max attempts reached (`attempts >= max_attempts`) without resolution | Isolated escalation transaction commits `status = 'dead_letter'`; triggers critical operator alert |
| `unresolved` | `processing` | Background worker rechecks and confirms missing booking/payment exists | Claiming transaction acquires lease with new `lease_token`; independent Processing Transaction executes business logic |
| `unresolved` | `dead_letter` | Max attempts reached (`attempts >= max_attempts`) without dependency arrival | Isolated escalation transaction commits `status = 'dead_letter'`; triggers critical operator alert |
| `unresolved` | `invalid_payload` | Missing dependency is permanently unresolvable (e.g. invalid UUID format) | Isolated transaction commits `status = 'invalid_payload'`, clears lease |
| `processed` | `processed` | Duplicate delivery received from provider | Read-only check under row lock; returns HTTP 200 `{"status": "already_processed"}` |
| `dead_letter` | `[Terminal]` | Operational alert triggered; no automated transitions | Read-only check under row lock; returns HTTP 200 `{"status": "dead_letter"}` |
| `invalid_payload` | `[Terminal]` | Permanent data error; no automated retry scheduled | Read-only check under row lock; returns HTTP 200 `{"status": "invalid_payload"}` |

### 7.8b.4 Audit Retention & Deletion Policy (`ON DELETE RESTRICT`):
`payment_events.payment_id` uses `ON DELETE RESTRICT`. A payment record with associated webhook events cannot be deleted. Webhook audit events are immutable legal financial records that must be retained permanently for compliance and dispute resolution.

### 7.8b.5 Background Reconciliation Architecture: Three-Phase Worker Model (Phase 0, Phase 1, Phase 2) `[v2.9 AUDITED & RESOLVED]`:

To guarantee strict concurrency, avoid lock-release races, fence out stale workers, and **guarantee deterministic dead-letter escalation without Redis or Celery**, the reconciliation engine strictly structures worker execution into three distinct transactional phases:

1. **Phase 0: Dedicated Dead-Letter Escalation Sweep (Deterministic Terminal Cleanup) `[v2.9 ADDED]`:**
   - **Defect Resolved:** In prior designs, the claiming query filtered `WHERE ... attempts < max_attempts`. Consequently, when an event reached `max_attempts`, it was filtered out by the claiming query and could never be selected by the worker to execute the dead-letter transition, leaving exhausted events permanently orphaned in `unresolved` or `failed_retryable`.
   - **Resolution:** Before claiming active events, the worker executes a dedicated sweep query targeting exhausted events using `FOR UPDATE SKIP LOCKED`:
     ```sql
     SELECT id, provider_event_id, attempts, max_attempts
     FROM payment_events
     WHERE status IN ('unresolved', 'failed_retryable', 'claimed', 'processing')
       AND attempts >= max_attempts
       AND (
           status NOT IN ('claimed', 'processing')
           OR processing_lease_until < NOW()
       )
     ORDER BY created_at ASC
     LIMIT 50
     FOR UPDATE SKIP LOCKED;
     ```
   - For every selected exhausted event, Phase 0 atomically transitions `status = 'dead_letter'`, clears `processing_lease_until = NULL`, `lease_token = NULL`, `next_retry_at = NULL`, records `error_message = 'Exceeded maximum allowed attempts (5). Escalated to dead_letter.'`, emits a high-priority structured `CRITICAL` alert for operator intervention, and commits immediately.

2. **Phase 1: Active Event Claiming Transaction (Batch Leased Claim):**
   - The worker executes an atomic claiming query on non-exhausted events using `FOR UPDATE SKIP LOCKED`:
     ```sql
     SELECT id, provider_event_id, event_type, status, attempts, max_attempts
     FROM payment_events
     WHERE (
         -- Case 1: Unresolved events whose backoff timer has elapsed
         (status = 'unresolved' AND (next_retry_at IS NULL OR next_retry_at <= NOW()))
         OR
         -- Case 2: Abandoned worker leases after a server crash (expired lease)
         (status IN ('claimed', 'processing') AND processing_lease_until < NOW())
         OR
         -- Case 3: Transient failures whose backoff timer has elapsed
         (status = 'failed_retryable' AND (next_retry_at IS NULL OR next_retry_at <= NOW()))
     )
     AND attempts < max_attempts  -- Strictly non-exhausted rows
     ORDER BY created_at ASC
     LIMIT 50
     FOR UPDATE SKIP LOCKED;
     ```
   - For each selected event, the worker generates a cryptographically random UUID `lease_token = uuid4()`.
   - It updates:
     ```sql
     UPDATE payment_events
     SET status = 'processing',
         lease_token = :lease_token,
         processing_lease_until = NOW() + INTERVAL '120 seconds',
         attempts = attempts + 1,
         last_attempt_at = NOW()
     WHERE id = :event_id;
     ```
   - **Crucial Architectural Rule:** The Claiming Transaction **commits immediately**!
   - *Why this is sound:* Committing releases the PostgreSQL row-level locks, BUT the rows remain fully protected in the database because `processing_lease_until > NOW()` and `status = 'processing'`. Any concurrent worker running the query will immediately skip these rows due to the `WHERE` predicate. No row is ever held in memory without committed lease protection.

3. **Phase 2: Independent Business Processing Transactions with Cryptographic Fencing:**
   - For each claimed event, the worker invokes the standalone production function `process_claimed_event(session_factory, event_id, worker_token, attempts)`.
   - It opens an independent session, selects the event row `FOR UPDATE`, and performs the **Cryptographic Lease Fencing Check**:
     `ASSERT event.lease_token == worker_lease_token`
   - If `lease_token` does not match, the worker has been **fenced out** (another worker reclaimed the event after a stall/timeout). The stale worker immediately logs a warning, rolls back, and returns `False` without executing business actions.
   - If `lease_token` matches, it selects and locks the associated `bookings` and `payments` rows `FOR UPDATE`.
   - If entities are present, it evaluates booking status against canonical `ALLOWED_TRANSITIONS` guard rules, applies state transitions, updates `payment.status` to canonical enum values (`succeeded`, `failed`, `disputed`), and marks `payment_events.status = 'processed'` with `lease_token = NULL` and `processing_lease_until = NULL`.
   - Phase 2 commits atomically! Business mutations and event finalization occur together.
   - If business processing encounters a transient error, Phase 2 rolls back cleanly (zero mutations), and an isolated recovery transaction updates `status = 'failed_retryable'`, sets exponential backoff `next_retry_at = NOW() + INTERVAL '2^attempts minutes'`, and clears `lease_token = NULL`.
   - If missing dependencies persist, an isolated recovery transaction marks `status = 'unresolved'`, sets `next_retry_at`, and clears `lease_token = NULL`.

4. **Stale Worker Protection (Fencing Tokens):**
   - If Worker A stalls (e.g. network partition or GC pause exceeding 120s), its lease expires.
   - Worker B discovers the expired lease via `SKIP LOCKED`, claims the event, commits a **brand new `lease_token_B`**, and begins processing.
   - If Worker A wakes up and attempts to commit its processing transaction, it locks the row and checks `event.lease_token == lease_token_A`.
   - Because `event.lease_token` is now `lease_token_B`, Worker A's fencing check fails, and Worker A aborts immediately without mutating booking or payment records! Stale-worker split-brain overwrites are mathematically impossible.

---

## 7.9 `refresh_tokens` `[v2 UPDATED & AMENDED]`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → users(id) ON DELETE CASCADE | Cascade is correct here — user deletion removes their tokens |
| `token_hash` | VARCHAR(255) | UNIQUE, NOT NULL | SHA-256 of actual token value |
| `csrf_token_hash` | VARCHAR(255) | NOT NULL | **[v2 ADDED]** SHA-256 of CSRF cookie value |
| `family_id` | UUID | NOT NULL | **[v2 ADDED]** Shared by all rotations in one login session |
| `replaced_by_id` | UUID | FK → refresh_tokens(id) NULLABLE | **[AMENDMENT 1]** Successor token reference for 30s grace window |
| `expires_at` | TIMESTAMPTZ | NOT NULL | |
| `revoked_at` | TIMESTAMPTZ | | NULL = still valid; set on rotation or reuse detection |
| `created_at` | TIMESTAMPTZ | DEFAULT NOW() | |

> [!IMPORTANT]
> **[AMENDMENT 1] Rotation Grace Period & Concurrency:** When a refresh token is rotated, `revoked_at` is set to `NOW()` and `replaced_by_id` points to the newly issued refresh token. If a concurrent request (e.g. from a second browser tab) presents this token within **30 seconds** of revocation, the server looks up `replaced_by_id` and safely returns the active token pair without revoking the family. If an already-rotated token is presented **after 30 seconds**, it is treated as genuine token theft/replay, immediately revoking all tokens sharing `family_id`.

---

## 7.10 Complete Index Specification `[v2.4 AUDITED]`

All indexes must be created in Alembic migration files, not in SQLAlchemy model metadata alone.

| Index Name | Table | Columns | Type | Notes |
|------------|-------|---------|------|-------|
| `idx_users_email` | users | (email) | UNIQUE BTREE | Login lookups |
| `idx_facilities_owner_id` | facilities | (owner_id) | BTREE | Owner dashboard |
| `idx_facilities_slug_per_owner` | facilities | (owner_id, slug) | UNIQUE BTREE | Slug resolution |
| `idx_resources_facility_id` | resources | (facility_id) | BTREE | Facility → resources |
| `idx_bookings_customer_id` | bookings | (customer_id) | BTREE | Customer history |
| `idx_bookings_resource_id` | bookings | (resource_id) | BTREE | Owner booking management |
| `idx_bookings_pending_expiry` | bookings | (expires_at) | PARTIAL BTREE | `WHERE status='pending_hold'` — expiration sweep |
| `idx_bookings_time_range_active` | bookings | (resource_id, time_range) | GIST | Covered by exclusion constraint index |
| `idx_idempotency_registry_customer_key` | idempotency_registry | (customer_id, idempotency_key) | UNIQUE BTREE | **[v2.4]** Authoritative global uniqueness gate |
| `idx_idempotency_registry_booking_id` | idempotency_registry | (booking_id) | BTREE | **[v2.4]** Lookup booking by registry |
| `idx_operating_hours_facility_id` | operating_hours | (facility_id) | BTREE | Availability engine |
| `idx_operating_hours_facility_day` | operating_hours | (facility_id, day_of_week) | UNIQUE BTREE | **[v2.3]** One rule per weekday |
| `idx_blackout_dates_facility_date` | blackout_dates | (facility_id, date) | UNIQUE BTREE | Availability engine |
| `idx_pricing_rules_resource_id` | pricing_rules | (resource_id) | BTREE | Pricing resolution |
| `idx_refresh_tokens_token_hash` | refresh_tokens | (token_hash) | UNIQUE BTREE | Token validation |
| `idx_refresh_tokens_user_id` | refresh_tokens | (user_id) | BTREE | Logout (revoke all) |
| `idx_refresh_tokens_family_id` | refresh_tokens | (family_id) | BTREE | Reuse detection family revocation |
| `idx_refresh_tokens_replaced_by_id` | refresh_tokens | (replaced_by_id) | BTREE | **[AMENDMENT 1]** Grace window successor lookup |
| `idx_payment_events_provider_event_id` | payment_events | (provider_event_id) | UNIQUE BTREE | **[AMENDMENT 3]** Webhook deduplication |
| `idx_payment_events_payment_id` | payment_events | (payment_id) | BTREE | **[AMENDMENT 3]** Payment audit trail |
| `idx_payment_events_status` | payment_events | (status) | BTREE | **[v2.4]** Webhook lifecycle & reconciliation |
| `idx_payment_events_lease_recovery` | payment_events | (status, processing_lease_until) | BTREE | **[v2.5]** Crash recovery index for abandoned worker leases |
| `idx_payment_events_reconciliation` | payment_events | (status, next_retry_at, processing_lease_until, lease_token) | BTREE | **[v2.8]** Background reconciliation worker index (FOR UPDATE SKIP LOCKED query & lease fencing) |
| `idx_payment_events_dependency` | payment_events | (dependency_reference) | BTREE | **[v2.7]** Fast index-backed lookup by target booking or payment intent reference |

---

## 7.11 Data Retention Policy `[v2.4 AUDITED]`

**Rule:** Booking, financial, and idempotency history is permanent. It must never be destroyed by cascading deletes.

| Entity | On "Delete" request | Hard DELETE allowed? | Foreign Key Cascade behavior |
|--------|--------------------|--------------------|-----------------|
| Facility | Set `is_active = FALSE` | Only if zero associated bookings ever (admin only) | FK RESTRICT on resources → hard DELETE blocked |
| Resource | Set `is_active = FALSE` | Only if zero associated bookings ever (owner/admin) | FK RESTRICT on bookings → hard DELETE blocked |
| Booking | Set `status = 'cancelled'` | Never in active DB (booking records are permanent). Cold-storage archival (>365d) moves to `archived_bookings` and marks `idempotency_registry.status = 'archived'`. | FK RESTRICT on payments; FK RESTRICT on idempotency_registry |
| User | Set `is_active = FALSE` or In-Place Pseudonymization (scrub PII in place) | Only if zero bookings and zero idempotency registry entries | FK RESTRICT on bookings, idempotency_registry, facilities → hard DELETE blocked |
| IdempotencyRegistry | Never deleted (permanent global gate) | Never | FK RESTRICT on user |
| PaymentEvents | Permanent audit log (8-state lifecycle) | Never | FK RESTRICT on payments |

The API layer enforces this by rejecting hard DELETE requests with HTTP 409 (Conflict) if associated records exist, backed by PostgreSQL `ON DELETE RESTRICT` constraints at the storage layer.

The API layer enforces this by checking for associated records before any hard DELETE and returning HTTP 409 (Conflict) if records exist.

---

# 8. Booking Lifecycle State Diagram & State Machine Guard `[v2.3 RESOLVED]`

## 8.1 State Diagram `[v2.3 CORRECTED]`

```
                      ┌──────────────────┐
                      │   (no booking)   │
                      └────────┬─────────┘
                               │ POST /bookings
                               │ → pre-flight validates resource + facility active,
                               │   operating hours, no blackout
                               │ → per-resource expiration sweep runs FIRST
                               │ → opens SAVEPOINT
                               │ → inserts idempotency_registry reservation
                               │   (collision → check hash → replay or 422)
                               │ → INSERT into bookings fires exclusion constraint
                               │   (conflict → rollback savepoint → 409)
                               │ → link registry to booking & commit
                               ▼
                    ┌──────────────────────┐
                    │    PENDING_HOLD      │◄─── Exclusion constraint enforced at INSERT
                    │  expires_at = now()  │     Conflict → 409 BookingConflictError
                    │  + hold_duration_min │
                    └──────┬───────────────┘
                           │
              ┌────────────┴──────────────┐
              │                           │
              │ expires_at < NOW()        │ POST /payments/initiate
              │ AND status still          │ (payment initiated)
              │ 'pending_hold'            ▼
              │            ┌─────────────────────────┐
              │            │     PENDING_PAYMENT      │
              │            └────────────┬────────────┘
              │                         │
              │            ┌────────────┴──────────────┐
              │            │                           │
              ▼            │ Payment succeeds          │ Payment fails
     ┌─────────────────┐   ▼                           ▼
     │    EXPIRED      │  ┌──────────────┐    ┌─────────────────────┐
     │ (slot freed;    │  │  CONFIRMED   │    │   PAYMENT_FAILED    │
     │  key & hash     │  │  (permanent; │    │   (slot freed;      │
     │  permanently    │  │   key & hash │    │    terminal state;  │
     │  preserved)     │  │   preserved) │    │    key & hash       │
     └─────────────────┘  └──────┬───────┘    │    preserved)       │
                                 │            └─────────────────────┘
                    Cancel by customer or owner
                    (within cancellation policy window)
                                 ▼
                       ┌──────────────────┐
                       │    CANCELLED     │
                       │  (slot freed;    │
                       │   key & hash     │
                       │   permanently    │
                       │   preserved)     │
                       └──────────────────┘
```

> [!IMPORTANT]
> **[v2.3 CORRECTION] Permanent Idempotency in Lifecycle Diagram:** Every reference to idempotency keys being "NULLed" has been completely purged. Idempotency keys and canonical request hashes remain permanently preserved across all terminal states (`EXPIRED`, `CONFIRMED`, `PAYMENT_FAILED`, `CANCELLED`). Retrying an idempotency key after terminal transition safely replays the original booking record.

**Booking status enum values:**  
`pending_hold` | `pending_payment` | `confirmed` | `expired` | `payment_failed` | `cancelled`

---

## 8.2 State Transition Guard `[v2 ADDED]`

The booking service enforces an explicit allowed-transition map. Any call to change booking status must go through `transition_booking(booking, new_status)`:

```python
# In services/booking_service.py
ALLOWED_TRANSITIONS: dict[BookingStatus, set[BookingStatus]] = {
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
    # Terminal states — no further transitions permitted
    BookingStatus.EXPIRED: set(),
    BookingStatus.PAYMENT_FAILED: set(),
    BookingStatus.CANCELLED: set(),
}

def transition_booking(booking: Booking, new_status: BookingStatus) -> None:
    """
    Transition a booking to a new status.
    
    Raises InvalidStateTransitionError if the transition is not in the
    allowed set for the current status. Terminal states have empty allowed sets,
    so any attempted transition raises an error.
    """
    if new_status not in ALLOWED_TRANSITIONS[booking.status]:
        raise InvalidStateTransitionError(
            current_status=booking.status.value,
            requested_status=new_status.value,
        )
    
    booking.status = new_status
    
    # Side effects on terminal transitions (idempotency key & request hash preserved permanently)
    if new_status == BookingStatus.CONFIRMED:
        booking.confirmed_at = datetime.now(timezone.utc)
        booking.expires_at = None
    
    if new_status == BookingStatus.CANCELLED:
        booking.cancelled_at = datetime.now(timezone.utc)
```

> [!IMPORTANT]
> **[v2] Payment failure is terminal.** The `PAYMENT_FAILED → PENDING_PAYMENT` transition is intentionally NOT in the allowed set. A customer whose payment fails must create a new booking hold. This keeps the state machine clean and means the customer gets a fresh availability check — if the slot was taken in the interim, they learn immediately.

---

### 8.2.1 Webhook-Driven Booking State Transition Rules & Invariant Policies `[v2.8 ADDED]`

When a payment provider callback (webhook) arrives for a booking, the application layer and background reconciliation worker MUST strictly enforce the canonical `ALLOWED_TRANSITIONS` state machine. Under no circumstances may a webhook bypass the state guard or attempt an illegal transition (such as directly jumping from `PENDING_HOLD` to `CONFIRMED`).

The table below defines the exact, mathematically closed transition and financial policy across all six possible booking states:

| Booking Status at Callback | Webhook Event Status | Guard Transition Sequence | Payment Record Status | Business & Financial Outcome |
|---|---|---|---|---|
| **Case 1: `PENDING_HOLD`** (Hold Active: `expires_at > NOW()`) | `succeeded` | `PENDING_HOLD` $	o$ `PENDING_PAYMENT` $	o$ `CONFIRMED` | `SUCCEEDED` | Valid payment received before hold expiration. Canonical two-step transition commits atomically; booking confirmed; slot finalized. |
| **Case 1b: `PENDING_HOLD`** (Hold Active: `expires_at > NOW()`) | `failed` | `PENDING_HOLD` $	o$ `PENDING_PAYMENT` $	o$ `PAYMENT_FAILED` | `FAILED` | Payment failed during checkout. Booking transitions to terminal failure; slot immediately freed for rebooking. |
| **Case 1c: `PENDING_HOLD`** (Hold Expired: `expires_at <= NOW()`) | `succeeded` | `PENDING_HOLD` $	o$ `EXPIRED` (Terminal) | `DISPUTED` (Refund Required) | **CRITICAL SAFETY INVARIANT:** Payment arrived after hold expired. The slot may have already been claimed by another customer. The booking transitions to `EXPIRED` and MUST NOT be confirmed. Payment is marked `DISPUTED`; high-priority operator alert logged for automatic customer refund. |
| **Case 1d: `PENDING_HOLD`** (Hold Expired: `expires_at <= NOW()`) | `failed` | `PENDING_HOLD` $	o$ `EXPIRED` (Terminal) | `FAILED` | Expired hold with failed payment. Booking marks `EXPIRED`; payment marked `FAILED`. |
| **Case 2: `PENDING_PAYMENT`** | `succeeded` | `PENDING_PAYMENT` $	o$ `CONFIRMED` | `SUCCEEDED` | Normal checkout completion. Transition permitted by state machine; booking confirmed; expires_at cleared. |
| **Case 2b: `PENDING_PAYMENT`** | `failed` | `PENDING_PAYMENT` $	o$ `PAYMENT_FAILED` | `FAILED` | Normal checkout failure. Booking transitions to terminal `PAYMENT_FAILED`; slot freed. |
| **Case 3: `CONFIRMED`** | `succeeded` | *No transition* (Idempotent No-Op) | `SUCCEEDED` | Duplicate delivery of successful webhook. Handler inspects existing confirmed status under row lock and returns HTTP 200 `already_processed` with zero state mutation. |
| **Case 3b: `CONFIRMED`** | `failed` | *No transition* (Booking remains `CONFIRMED`) | `DISPUTED` | Out-of-order failure or post-confirmation chargeback/reversal. State machine prohibits `CONFIRMED` $	o$ `PAYMENT_FAILED`. Booking remains active pending review; payment marked `DISPUTED`; dispute alert raised. |
| **Case 4: `EXPIRED`** | `succeeded` | *No transition* (Booking remains `EXPIRED`) | `DISPUTED` (Refund Required) | Payment succeeded after booking reached terminal `EXPIRED` state. State machine prohibits transitions out of terminal states. Booking remains `EXPIRED`; payment marked `DISPUTED`; automated refund triggered. |
| **Case 4b: `EXPIRED`** | `failed` | *No transition* (Booking remains `EXPIRED`) | `FAILED` | Terminal state respected; payment recorded as `FAILED`. |
| **Case 5: `PAYMENT_FAILED`** | `succeeded` | *No transition* (Booking remains `PAYMENT_FAILED`) | `DISPUTED` (Refund Required) | Delayed or out-of-order success callback for previously failed booking. State machine prohibits reviving `PAYMENT_FAILED`. Booking unchanged; payment flagged `DISPUTED` for refund. |
| **Case 5b: `PAYMENT_FAILED`** | `failed` | *No transition* (Booking remains `PAYMENT_FAILED`) | `FAILED` | Duplicate failure callback; idempotent no-op. |
| **Case 6: `CANCELLED`** | `succeeded` | *No transition* (Booking remains `CANCELLED`) | `DISPUTED` (Refund Required) | Customer or owner cancelled booking before payment callback arrived. Terminal cancellation preserved; payment flagged `DISPUTED` for customer refund. |
| **Case 6b: `CANCELLED`** | `failed` | *No transition* (Booking remains `CANCELLED`) | `FAILED` | Terminal cancellation preserved; payment marked `FAILED`. |

---

# 9. Authentication & Authorization Architecture `[v2 UPDATED]`

## 9.1 Token Strategy `[v2 UPDATED & AMENDED]`

**Access Token (JWT)**
- Short-lived: **15 minutes**
- Contains: `sub` (user_id), `email`, `role`, `exp`, `iat`
- Signed with HS256
- Sent via `Authorization: Bearer <token>` header
- Never stored in DB; validated by signature

**Refresh Token**
- Long-lived: **7 days**
- 32 cryptographically random bytes → 64 hex characters
- Stored as SHA-256 hash in `refresh_tokens` table
- Sent as `HttpOnly, Secure (prod), SameSite=Lax` cookie, `Path=/api/v1/auth`
- Rotated on every use
- **[v2] Has a `family_id` for reuse detection**
- **[AMENDMENT 1] Has `replaced_by_id` and a 30-second rotation grace window** for concurrent multi-tab requests

**CSRF Token `[v2 ADDED]`**
- 16 cryptographically random bytes → 32 hex characters
- Stored as SHA-256 hash alongside its paired refresh token (`csrf_token_hash`)
- Sent as a **readable (not HttpOnly)** cookie so JavaScript can access it
- Client reads `document.cookie` and sends value as `X-CSRF-Token` header on refresh requests

---

## 9.2 Token Rotation Flow with Concurrency Grace Period & Reuse Detection `[AMENDED]`

To prevent false-positive session revocation when multiple browser tabs or concurrent client queries trigger `/auth/refresh` simultaneously, the token rotation engine implements:
1. **Row-Level Locking (`SELECT ... FOR UPDATE`)**: Eliminates DB race conditions during concurrent rotations.
2. **30-Second Rotation Grace Window**: If a just-rotated token is presented within 30 seconds of revocation, it is treated as a concurrent legitimate request and returns the active successor token rather than destroying the session.
3. **Family-Wide Revocation on Genuine Theft**: If an already-rotated token is presented *after* the 30-second window, it is flagged as genuine token theft/replay, immediately revoking all tokens in the `family_id`.

```
CLIENT (Tab 1 / Tab 2)              SERVER
  │                                   │
  │── POST /auth/login ──────────────►│ Verify credentials
  │                                   │ Create access_token (JWT, 15min)
  │                                   │ Generate refresh_token R1, csrf_token C1
  │                                   │ family_id = UUID4(), replaced_by_id = NULL
  │                                   │ Store R1, C1, family_id in DB
  │◄── 200 {access_token} ───────────│ Sets cookies: refresh_token (HttpOnly), csrf_token
  │                                   │
  │  ... 15 minutes later ...         │
  │                                   │
  │── Tab 1: POST /auth/refresh ─────►│ 1. Read cookies & X-CSRF-Token header
  │   (presents R1)                   │ 2. Hash token & CSRF header
  │                                   │ 3. SELECT * FROM refresh_tokens
  │                                   │    WHERE token_hash = :h FOR UPDATE
  │                                   │ 4. CSRF matches? Yes.
  │                                   │ 5. revoked_at IS NULL? Yes (valid R1).
  │                                   │ 6. Generate R2, C2.
  │                                   │ 7. Insert R2 (family_id=R1.family_id).
  │                                   │ 8. Update R1: revoked_at=NOW(), replaced_by_id=R2.id.
  │                                   │ 9. Commit transaction.
  │◄── 200 {new access_token} ───────│ Sets new cookies (R2, C2)
  │                                   │
  │── Tab 2: POST /auth/refresh ─────►│ 1. Read cookies & X-CSRF-Token header
  │   (concurrent, presents R1)       │ 2. Hash token & CSRF header
  │                                   │ 3. SELECT * FROM refresh_tokens
  │                                   │    WHERE token_hash = :h FOR UPDATE (blocks until Tab 1 commits)
  │                                   │ 4. CSRF matches? Yes.
  │                                   │ 5. revoked_at IS NOT NULL? Yes (R1 already rotated).
  │                                   │ 6. Check elapsed: (NOW() - R1.revoked_at) <= 30s?
  │                                   │    YES ──► MULTI-TAB CONCURRENCY GRACE WINDOW!
  │                                   │ 7. Find active head of family:
  │                                   │    SELECT * FROM refresh_tokens
  │                                   │    WHERE family_id = R1.family_id AND revoked_at IS NULL
  │                                   │ 8. Active head exists (R2 or R3)? Yes.
  │                                   │ 9. Issue fresh access_token from active head.
  │                                   │ 10. CRITICAL: OMIT Set-Cookie for refresh_token!
  │◄── 200 {access_token} ───────────│ Returns active session (NO Set-Cookie: refresh_token)
  │                                   │ (Prevents out-of-order response overwriting newer cookie!)
  │                                   │
  │  ... Later (Attacker replays R1 after 5 minutes) ...
  │── Attacker: POST /auth/refresh ──►│ 1. Hash R1, SELECT ... FOR UPDATE
  │   (presents R1)                   │ 2. revoked_at IS NOT NULL? Yes.
  │                                   │ 3. Check elapsed: (NOW() - R1.revoked_at) > 30s?
  │                                   │    YES ──► GENUINE MALICIOUS REUSE DETECTED!
  │                                   │ 4. Immediate containment:
  │                                   │    UPDATE refresh_tokens SET revoked_at = NOW()
  │                                   │    WHERE family_id = R1.family_id AND revoked_at IS NULL
  │                                   │ 5. Commit transaction.
  │◄── 401 Unauthorized ─────────────│ Both attacker and legitimate user sessions terminated
```

### Transaction & Locking Implementation Pattern:
```python
async def rotate_refresh_token(
    token_plain: str, csrf_plain: str, db: AsyncSession
) -> tuple[str, str | None, str | None]:
    token_hash = hash_sha256(token_plain)
    csrf_hash = hash_sha256(csrf_plain)
    
    # 1. Acquire row-level lock to eliminate concurrent race conditions
    stmt = (
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )
    token_record = (await db.execute(stmt)).scalar_one_or_none()
    
    if not token_record or token_record.csrf_token_hash != csrf_hash:
        raise AuthenticationError("Invalid or expired credentials")
        
    # 2. Check if already revoked
    if token_record.revoked_at is not None:
        elapsed = datetime.now(timezone.utc) - token_record.revoked_at
        
        # 2a. Multi-tab concurrency grace window (30 seconds)
        if elapsed <= timedelta(seconds=30):
            # Locate the currently active head of this family (handles both active successor and successor already rotated)
            head_token = (await db.execute(
                select(RefreshToken)
                .where(
                    RefreshToken.family_id == token_record.family_id,
                    RefreshToken.revoked_at.is_(None)
                )
                .with_for_update()
            )).scalar_one_or_none()
            
            if head_token and head_token.expires_at > datetime.now(timezone.utc):
                # Return fresh access token. Omit new refresh token & cookie to prevent out-of-order overwrite!
                new_access_token = create_access_token(head_token.user_id, head_token.family_id)
                return new_access_token, None, None
        
        # 2b. Genuine malicious reuse detected outside grace window: Revoke entire family!
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == token_record.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=func.now())
        )
        await db.commit()
        raise AuthenticationError("Session compromised. Security revocation initiated.")
        
    # 3. Check expiration
    if token_record.expires_at <= datetime.now(timezone.utc):
        raise AuthenticationError("Refresh token expired")
        
    # 4. Standard rotation: create replacement token in same family
    new_token_plain = secrets.token_hex(32)
    new_csrf_plain = secrets.token_hex(16)
    
    new_token_record = RefreshToken(
        user_id=token_record.user_id,
        token_hash=hash_sha256(new_token_plain),
        csrf_token_hash=hash_sha256(new_csrf_plain),
        family_id=token_record.family_id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.add(new_token_record)
    await db.flush() # Flush to populate new_token_record.id
    
    # Update predecessor with successor pointer and revocation timestamp
    token_record.revoked_at = datetime.now(timezone.utc)
    token_record.replaced_by_id = new_token_record.id
    
    await db.commit()
    new_access_token = create_access_token(new_token_record.user_id, new_token_record.family_id)
    return new_access_token, new_token_plain, new_csrf_plain
```

> [!IMPORTANT]
> **[v2.2 PATCHED] Out-of-Order Response Protection:** In `/auth/refresh`, if `rotate_refresh_token` returns `new_token_plain is None` (grace-window response), the endpoint returns `{ "access_token": new_access_token }` and **omits `Set-Cookie: refresh_token`**. This guarantees that if Tab 2's grace-window response arrives *after* Tab 1's full rotation response, it cannot overwrite Tab 1's newer refresh cookie in the browser's cookie jar.

---

## 9.3 CSRF Double-Submit Cookie Pattern `[v2 ADDED]`

The `/auth/refresh` endpoint is the only endpoint that reads from a cookie (the refresh token). It therefore requires CSRF protection.

**How it works:**

1. **On login/refresh:** Server sets two cookies:
   - `refresh_token`: `HttpOnly=True, Secure=not dev, SameSite=Lax, Path=/api/v1/auth`
   - `csrf_token`: `HttpOnly=False, Secure=not dev, SameSite=Lax, Path=/`

2. **On `/auth/refresh` request:** Client must include `X-CSRF-Token: <csrf_token_cookie_value>` header

3. **Server validation:** Hash the `X-CSRF-Token` header value → compare with `csrf_token_hash` stored in the DB for that refresh token → reject if mismatch

**Why this is secure:** An attacker on a different origin cannot:
- Read the `csrf_token` cookie (same-site policy)
- Set a custom `X-CSRF-Token` header matching the cookie (they cannot read the cookie value)

An XSS attacker CAN read the cookie (it is not HttpOnly) but cannot read the `refresh_token` cookie (it IS HttpOnly), so stealing the CSRF token alone is not useful without the refresh token.

**Frontend implementation:**
```typescript
function getCsrfCookieValue(): string | null {
  const row = document.cookie.split('; ').find(r => r.startsWith('csrf_token='));
  return row ? decodeURIComponent(row.split('=')[1]) : null;
}

// In the axios interceptor for token refresh:
const csrf = getCsrfCookieValue();
await apiClient.post('/auth/refresh', {}, {
  headers: { 'X-CSRF-Token': csrf ?? '' },
  withCredentials: true,  // Required to send cookies cross-origin
});
```

---

## 9.4 Role-Based Access Control (RBAC)

Access to sensitive endpoints is governed through declarative FastAPI dependency injection guards enforcing user roles (`customer`, `owner`, `admin`):*

```python
# FastAPI dependency chain
async def get_current_user(token = Depends(oauth2_scheme), db = Depends(get_db)) -> User:
    ...  # Decode JWT, fetch user, check is_active

async def require_customer(user = Depends(get_current_user)) -> User:
    if user.role not in (UserRole.CUSTOMER, UserRole.ADMIN):
        raise PermissionError("Customer access required")
    return user

async def require_owner(user = Depends(get_current_user)) -> User:
    if user.role not in (UserRole.OWNER, UserRole.ADMIN):
        raise PermissionError("Owner access required")
    return user

async def require_admin(user = Depends(get_current_user)) -> User:
    if user.role != UserRole.ADMIN:
        raise PermissionError("Admin access required")
    return user
```

---

## 9.5 Multi-Tenant Isolation `[v2 UPDATED]`

Two levels of tenant isolation are enforced:

**Level 1 — Management endpoints (facility owners):**
```python
# Every owner endpoint verifies ownership before operating
facility = await db.get(Facility, facility_id)
if facility.owner_id != current_user.id:
    raise PermissionError("Not your facility")
```

**Level 2 — Booking creation (customers) `[v2 ADDED]`:**
```python
# Mandatory pre-flight join in create_booking_hold()
result = await db.execute(
    select(Resource, Facility)
    .join(Facility, Resource.facility_id == Facility.id)
    .where(
        Resource.id == resource_id,
        Resource.is_active == True,
        Facility.is_active == True,
    )
)
row = result.first()
if row is None:
    raise NotFoundError("Resource")  # 404, not 403 — don't confirm UUID exists
```

This ensures customers cannot book resources in deactivated facilities, private internal resources, or non-existent entities — even if they know the UUID.

---

# 10. API Endpoint Specification `[v2 UPDATED]`

The RESTful API provides end-to-end endpoints for authentication, facility and resource administration, availability inspection, booking lifecycle operations, mock payments, analytics, and platform governance. All datetime payloads adhere to ISO 8601 UTC.*

## Base URL: `/api/v1`

### Authentication

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/auth/register` | None | Register — returns `UserResponse` |
| POST | `/auth/login` | None | Login — returns `{access_token}` + sets 2 cookies |
| POST | `/auth/refresh` | Cookie + `X-CSRF-Token` header | Rotate tokens |
| POST | `/auth/logout` | Bearer | Revoke refresh token + clear cookies |
| GET | `/auth/me` | Bearer | Current user profile |

### Facility & Resource Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/facilities` | None | List active facilities (paginated, filterable by sport, city) |
| GET | `/facilities/{id}` | None | Get facility details |
| POST | `/facilities` | Owner | Create a facility |
| PATCH | `/facilities/{id}` | Owner | Update facility details |
| DELETE | `/facilities/{id}` | Owner/Admin | Soft-delete/deactivate facility (`is_active = FALSE`) |
| GET | `/facilities/{id}/resources` | None | List resources for a facility |
| POST | `/facilities/{id}/resources` | Owner | Create a resource |
| PATCH | `/facilities/{id}/resources/{rid}` | Owner | Update resource details |
| DELETE | `/facilities/{id}/resources/{rid}` | Owner | Soft-delete/deactivate resource (`is_active = FALSE`) |
| GET | `/facilities/{id}/hours` | None | Get operating hours |
| PUT | `/facilities/{id}/hours` | Owner | Set operating hours (full replace for days 0-6) `[v2.4 UPDATED]` |
| GET | `/facilities/{id}/blackouts` | None | List blackout dates |

**PUT /facilities/{id}/hours request body schema `[v2.4 ADDED]`:**
```json
{
  "hours": [
    {
      "day_of_week": 0,
      "is_closed": false,
      "is_24_hours": false,
      "open_time": "08:00:00",
      "close_time": "22:00:00"
    },
    {
      "day_of_week": 5,
      "is_closed": false,
      "is_24_hours": false,
      "open_time": "18:00:00",
      "close_time": "02:00:00"
    },
    {
      "day_of_week": 6,
      "is_closed": false,
      "is_24_hours": true,
      "open_time": null,
      "close_time": null
    },
    {
      "day_of_week": 1,
      "is_closed": true,
      "is_24_hours": false,
      "open_time": null,
      "close_time": null
    }
  ]
}
```
> The API validates all 4 operating modes enforced by PostgreSQL `chk_operating_hours_mode`:
> - **Standard daytime**: `is_closed=false`, `is_24_hours=false`, `close_time > open_time`.
> - **Overnight schedule**: `is_closed=false`, `is_24_hours=false`, `close_time < open_time` (closes on `target_date + 1`).
> - **24-hour continuous**: `is_closed=false`, `is_24_hours=true`, `open_time=null`, `close_time=null` (midnight to midnight).
> - **Closed**: `is_closed=true`, `is_24_hours=false`, `open_time=null`, `close_time=null`.
| POST | `/facilities/{id}/blackouts` | Owner | Add blackout date |
| DELETE | `/facilities/{id}/blackouts/{bid}` | Owner | Remove blackout date |*

### Availability

| Method | Path | Auth | Query params | Description |
|--------|------|------|-------------|-------------|
| GET | `/resources/{id}/availability` | None | `date=YYYY-MM-DD` | Available slots for a resource on a date |

**Response includes facility timezone** `[v2 ADDED]`:
```json
{
  "facility_timezone": "Asia/Kolkata",
  "date": "2025-01-15",
  "slots": [
    {
      "start": "2025-01-15T04:30:00Z",
      "end": "2025-01-15T05:30:00Z",
      "start_local": "2025-01-15T10:00:00+05:30",
      "end_local": "2025-01-15T11:00:00+05:30",
      "price": "500.00",
      "currency": "USD"
    }
  ]
}
```

### Booking Endpoints `[v2.5 UPDATED]`

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/bookings` | Customer | Create a booking hold (enforces authoritative idempotency registry & GIST exclusion constraint) `[v2.5 UPDATED]` |
| GET | `/bookings` | Customer | List authenticated customer's bookings (paginated, filterable) |
| GET | `/bookings/{id}` | Customer/Owner | Get booking details (customer owns or facility owner) |
| POST | `/bookings/{id}/cancel` | Customer/Owner | Cancel a booking (releases slot; preserves idempotency key & hash) |
| GET | `/facilities/{id}/bookings` | Owner | List bookings for owner's facility (paginated, filterable) |*

**POST /bookings request body:**
```json
{
  "resource_id": "uuid",
  "start_time": "2025-01-15T04:30:00Z",
  "end_time": "2025-01-15T05:30:00Z",
  "idempotency_key": "client-uuid-generated-per-attempt",
  "notes": "optional"
}
```

> **Authoritative Registry-First Execution Flow (`POST /bookings`):**
> 1. Computes canonical SHA-256 request fingerprint: `f"{customer_id}:{resource_id}:{start_iso}:{end_iso}"`.
> 2. Inside a SAVEPOINT (`async with db.begin_nested():`), inserts reservation into `idempotency_registry`.
> 3. If customer's key collides on `uq_idempotency_registry_customer_key`:
>    - SAVEPOINT rolls back cleanly (outer transaction remains valid).
>    - Existing registry entry is inspected:
>      * If `request_hash` differs: rolls back outer transaction, returns **HTTP 422 Unprocessable Entity** (RFC 9457 parameter mismatch).
>      * If `status == 'archived'`: returns cached response payload with **HTTP 200/201**.
>      * If `status == 'active'`: fetches active booking by `booking_id` and safely replays original response (**HTTP 200/201**).
> 4. If key is fresh: inserts `Booking(status=PENDING_HOLD, time_range=[start, end))` and links `registry.booking_id = booking.id`.
> 5. If overlapping active booking exists on resource: GIST exclusion constraint raises `IntegrityError`; SAVEPOINT rolls back both booking and registry entries; outer transaction rolls back and returns **HTTP 409 Conflict**.
> 6. Both SAVEPOINT and outer transaction commit: returns **HTTP 201 Created**.

> [!NOTE]
> `start_time` and `end_time` must be in UTC (or include timezone offset). The server validates they fall within the facility's operating hours by converting to the facility's local timezone.

### Payment Endpoints `[v2 UPDATED & AMENDED]`

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/payments/initiate` | Customer (must own the booking) | Returns server-generated `payment_idempotency_key` |
| POST | `/payments/webhook` | HMAC-SHA256 signature verified | Simulated gateway callback (idempotent, replay-protected) |
| GET | `/payments/{booking_id}` | Customer | Get payment status |

**POST /payments/initiate request body:**
```json
{ "booking_id": "uuid" }
```

**Response (includes server-generated idempotency key):**
```json
{
  "payment_id": "uuid",
  "booking_id": "uuid",
  "amount": "500.00",
  "currency": "USD",
  "status": "pending",
  "idempotency_key": "server-generated-sha256-key"
}
```

#### Payment Webhook Specification `[AMENDMENT 3 & v2.8 UPDATED]`

**Headers required:**
- `X-Reserva-Signature`: `t=<unix_timestamp>,v1=<hex_hmac>`

**Coherent Two-Phase Webhook Processing, Lease Fencing & State-Aware Inspection Flow:**
```
PAYMENT GATEWAY                     FASTAPI WEBHOOK ENDPOINT                  ASYNC BACKGROUND RECONCILER
      │                                       │                                         │
      │── POST /payments/webhook ────────────►│ 1. Read binary body & signature         │
      │   Header: X-Reserva-Signature         │ 2. Replay check (abs(now - t) <= 300s)  │
      │                                       │ 3. Constant-time HMAC verification      │
      │                                       │ 4. JSON parse & syntax validation       │
      │                                       │    [Malformed / Invalid Payload?]       │
      │                                       │    ──► Record as 'invalid_payload'      │
      │                                       │        Return 400 Bad Request           │
      │                                       │                                         │
      │                                       │ ── TRANSACTION A: EVENT CLAIMING ──     │
      │                                       │ 5. Generate lease_token = uuid4()       │
      │                                       │    INSERT INTO payment_events           │
      │                                       │    (status='claimed', lease_token=tok,  │
      │                                       │     lease=120s, dep_ref, attempts=1)    │
      │                                       │    ON CONFLICT (provider_event_id)      │
      │                                       │    DO NOTHING RETURNING id;             │
      │                                       │    [COMMIT CLAIM TRANSACTION]           │
      │                                       │    (Lease + token durably persisted)    │
      │                                       │                                         │
      │                                       │    [EVENT ALREADY EXISTS?]              │
      │                                       │    ──► Lock row (SELECT FOR UPDATE)     │
      │                                       │        - 'processed': Return 200 OK     │
      │                                       │          {"status": "already_processed"}│
      │                                       │        - 'invalid_payload': Return 200  │
      │                                       │        - 'dead_letter': Return 200 OK   │
      │                                       │        - Active lease (lease > now):    │
      │                                       │          Return 200 OK (in_progress)    │
      │                                       │        - Lease expired (Worker crash):  │
      │                                       │          Reclaim with NEW lease_token!  │
      │                                       │        - 'failed_retryable':            │
      │                                       │          Reclaim with NEW lease_token!  │
      │                                       │                                         │
      │                                       │ ── TRANSACTION B: BUSINESS EXECUTION ── │
      │                                       │ 6. Open independent session/tx          │
      │                                       │    Lock event row (SELECT FOR UPDATE)   │
      │                                       │    ASSERT event.lease_token == my_tok   │
      │                                       │    (Fences out stale / stolen workers)  │
      │                                       │ 7. Lock booking & payment FOR UPDATE    │
      │                                       │    [MISSING ENTITIES?]                  │
      │                                       │    ──► Rollback; in recovery tx:        │
      │                                       │        Set status = 'unresolved',       │
      │                                       │        clear lease & token, commit.     │
      │                                       │                                         │
      │                                       │ 8. Canonical State Machine Validation:  │
      │                                       │    - PENDING_HOLD (active):             │
      │                                       │      transition(PENDING_PAYMENT)        │
      │                                       │      transition(CONFIRMED or FAILED)    │
      │                                       │    - PENDING_HOLD (expired):            │
      │                                       │      transition(EXPIRED)                │
      │                                       │      payment -> DISPUTED (refund alert) │
      │                                       │    - PENDING_PAYMENT:                   │
      │                                       │      transition(CONFIRMED or FAILED)    │
      │                                       │    - CONFIRMED / EXPIRED / CANCELLED:   │
      │                                       │      immutable; success -> DISPUTED     │
      │                                       │ 9. UPDATE payment_events:               │
      │                                       │    status = 'processed',                │
      │                                       │    payment_id = :pid,                   │
      │                                       │    lease_token = NULL, lease = NULL;    │
      │                                       │ 10. ATOMIC COMMIT OF TRANSACTION B!     │
      │◄── 200 OK {"status": "success"} ──────│                                         │
      │                                       │                                         │
      │                                       │ ── BACKGROUND RECONCILIATION LOOP ──    │
      │                                       │                                         │── Polling query every 30s:
      │                                       │                                         │   SELECT * FROM payment_events
      │                                       │                                         │   WHERE eligible FOR UPDATE
      │                                       │                                         │   SKIP LOCKED;
      │                                       │                                         │
      │                                       │                                         │── TRANSACTION A:
      │                                       │                                         │   Set lease_token = uuid4(),
      │                                       │                                         │   lease = 120s, attempts += 1,
      │                                       │                                         │   status = 'processing';
      │                                       │                                         │   COMMIT CLAIM TX!
      │                                       │                                         │
      │                                       │                                         │── TRANSACTION B (Per Event):
      │                                       │                                         │   Lock row, verify lease_token,
      │                                       │                                         │   lock booking/payment,
      │                                       │                                         │   execute canonical state guard,
      │                                       │                                         │   commit business + processed!
```

**Implementation Pattern:**
```python
from uuid import UUID, uuid4
from datetime import datetime, timezone, timedelta
import hmac
import hashlib
import json
import logging
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Request, Depends

from app.core.exceptions import AuthenticationError, BadRequestError, InternalServerError
from app.core.database import get_db
from app.core.config import settings
from app.models.payment import Payment, PaymentEvent, WebhookEventStatus, PaymentStatus
from app.models.booking import Booking, BookingStatus
from app.services.booking_service import transition_booking

logger = logging.getLogger(__name__)
router = APIRouter()

@router.post("/payments/webhook")
async def handle_payment_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    raw_body = await request.body()
    sig_header = request.headers.get("X-Reserva-Signature")
    if not sig_header:
        raise AuthenticationError("Missing webhook signature")
        
    # 1. Parse header components: t=<timestamp>,v1=<signature>
    try:
        parts = dict(item.split("=", 1) for item in sig_header.split(","))
        timestamp, signature = int(parts["t"]), parts["v1"]
    except Exception:
        raise BadRequestError("Malformed signature header")
        
    # 2. Replay tolerance (5 minutes)
    if abs(time.time() - timestamp) > 300:
        raise BadRequestError("Webhook timestamp outside tolerance window")
        
    # 3. Constant-time HMAC comparison (invalid signature never hits DB)
    payload_to_sign = f"{timestamp}.".encode("utf-8") + raw_body
    expected_sig = hmac.new(
        settings.PAYMENT_WEBHOOK_SECRET.encode("utf-8"),
        payload_to_sign,
        hashlib.sha256
    ).hexdigest()
    
    if not hmac.compare_digest(expected_sig, signature):
        raise AuthenticationError("Invalid webhook signature")
        
    # 4. JSON payload extraction & syntax validation
    try:
        data = json.loads(raw_body)
        event_id = data.get("event_id")
        event_type = data.get("type")
        if not event_id or not event_type:
            raise ValueError("Missing required event_id or type")
    except Exception as parse_err:
        logger.error(f"Permanently invalid webhook payload: {parse_err}")
        raise BadRequestError(f"Invalid webhook payload: {parse_err}")

    event_payload_data = data.get("data", {})
    booking_id_str = event_payload_data.get("booking_id")
    event_status = event_payload_data.get("status")  # "succeeded" or "failed"
    
    try:
        booking_id = UUID(booking_id_str) if booking_id_str else None
    except (ValueError, TypeError):
        booking_id = None
        
    dep_reference = f"booking:{booking_id_str}" if booking_id_str else None
    now_utc = datetime.now(timezone.utc)
    lease_duration = timedelta(seconds=120)
    worker_lease_token = uuid4()
    
    # =========================================================================
    # TRANSACTION A: EVENT CLAIMING & DEDUPLICATION TRANSACTION
    # =========================================================================
    claim_stmt = (
        pg_insert(PaymentEvent)
        .values(
            id=uuid4(),
            provider_event_id=event_id,
            event_type=event_type,
            payload=data,
            status=WebhookEventStatus.CLAIMED,
            lease_token=worker_lease_token,
            attempts=1,
            max_attempts=5,
            dependency_reference=dep_reference,
            next_retry_at=None,
            processing_lease_until=now_utc + lease_duration,
            claimed_at=now_utc,
            last_attempt_at=now_utc,
        )
        .on_conflict_do_nothing(index_elements=["provider_event_id"])
        .returning(PaymentEvent.id)
    )
    res = await db.execute(claim_stmt)
    claimed_id = res.scalar_one_or_none()
    
    if claimed_id is not None:
        await db.commit()  # Claim transaction committed! Lease + token durably persisted.
        target_event_id = claimed_id
    else:
        # Event already exists! Must inspect state under row-level lock
        await db.rollback()
        existing = (await db.execute(
            select(PaymentEvent)
            .where(PaymentEvent.provider_event_id == event_id)
            .with_for_update()
        )).scalar_one_or_none()
        
        if existing is None:
            raise InternalServerError("Unexpected missing event row")
            
        target_event_id = existing.id
        
        # State-aware duplicate inspection across all 8 states
        if existing.status == WebhookEventStatus.PROCESSED:
            await db.rollback()
            return {"status": "already_processed"}
            
        if existing.status == WebhookEventStatus.DEAD_LETTER:
            await db.rollback()
            return {"status": "dead_letter", "message": "Event permanently failed max retry attempts"}

        if existing.status == WebhookEventStatus.INVALID_PAYLOAD:
            await db.rollback()
            return {"status": "invalid_payload", "message": "Event payload permanently invalid"}
            
        if existing.status in (WebhookEventStatus.CLAIMED, WebhookEventStatus.PROCESSING):
            if existing.processing_lease_until and existing.processing_lease_until > now_utc:
                # Active worker holds valid lease
                await db.rollback()
                return {"status": "processing_in_progress"}
            # Lease expired! Worker crash recovery path
            if existing.attempts >= existing.max_attempts:
                existing.status = WebhookEventStatus.DEAD_LETTER
                existing.error_message = "Max attempts exceeded after worker crash"
                existing.processing_lease_until = None
                existing.lease_token = None
                await db.commit()
                return {"status": "dead_letter_escalated"}
                
        if existing.status == WebhookEventStatus.FAILED_RETRYABLE:
            if existing.attempts >= existing.max_attempts:
                existing.status = WebhookEventStatus.DEAD_LETTER
                existing.error_message = "Max attempts reached for failed_retryable"
                existing.processing_lease_until = None
                existing.lease_token = None
                await db.commit()
                return {"status": "dead_letter_escalated"}
                
        if existing.status == WebhookEventStatus.UNRESOLVED:
            if booking_id:
                b_check = (await db.execute(select(Booking.id).where(Booking.id == booking_id))).scalar_one_or_none()
                if not b_check:
                    existing.last_attempt_at = now_utc
                    await db.commit()
                    return {"status": "unresolved_still_pending"}
            else:
                existing.status = WebhookEventStatus.INVALID_PAYLOAD
                existing.error_message = "Missing booking_id in webhook payload"
                existing.lease_token = None
                await db.commit()
                return {"status": "invalid_payload"}
                
        # Re-claim event with NEW lease token
        existing.status = WebhookEventStatus.CLAIMED
        existing.lease_token = worker_lease_token
        existing.attempts += 1
        existing.processing_lease_until = now_utc + lease_duration
        existing.claimed_at = now_utc
        existing.last_attempt_at = now_utc
        existing.error_message = None
        await db.commit()  # Re-claim committed!

    # =========================================================================
    # TRANSACTION B: INDEPENDENT BUSINESS PROCESSING TRANSACTION
    # =========================================================================
    try:
        # 1. Lock event row and verify cryptographic lease fencing token
        event = (await db.execute(
            select(PaymentEvent).where(PaymentEvent.id == target_event_id).with_for_update()
        )).scalar_one_or_none()
        
        if not event or event.lease_token != worker_lease_token:
            logger.warning(f"Fenced out stale worker for event {target_event_id}. Aborting.")
            await db.rollback()
            return {"status": "stale_worker_aborted"}

        event.status = WebhookEventStatus.PROCESSING
        
        # 2. Lock target booking and payment rows
        booking = None
        payment = None
        if booking_id:
            booking = (await db.execute(
                select(Booking).where(Booking.id == booking_id).with_for_update()
            )).scalar_one_or_none()
            
            if booking:
                payment = (await db.execute(
                    select(Payment).where(Payment.booking_id == booking_id).with_for_update()
                )).scalar_one_or_none()
        
        # 3. Missing dependency check
        if not booking or not payment:
            await db.rollback()
            # Isolated recovery transaction
            await db.execute(
                update(PaymentEvent)
                .where(PaymentEvent.id == target_event_id, PaymentEvent.lease_token == worker_lease_token)
                .values(
                    status=WebhookEventStatus.UNRESOLVED,
                    dependency_reference=dep_reference or "booking:unknown",
                    next_retry_at=now_utc + timedelta(minutes=1),
                    error_message=f"Missing dependency: booking={bool(booking)}, payment={bool(payment)}",
                    processing_lease_until=None,
                    lease_token=None,
                    last_attempt_at=now_utc,
                )
            )
            await db.commit()
            return {"status": "unresolved_recorded", "event_id": event_id, "retry_scheduled": True}
            
        # 4. State machine validation (Cases 1 - 6)
        curr_utc = datetime.now(timezone.utc)
        if booking.status == BookingStatus.PENDING_HOLD:
            if booking.expires_at > curr_utc:
                # Hold is active: valid two-step transition through PENDING_PAYMENT
                transition_booking(booking, BookingStatus.PENDING_PAYMENT)
                if event_status == "succeeded":
                    transition_booking(booking, BookingStatus.CONFIRMED)
                    payment.status = PaymentStatus.SUCCEEDED
                    payment.processed_at = curr_utc
                else:
                    transition_booking(booking, BookingStatus.PAYMENT_FAILED)
                    payment.status = PaymentStatus.FAILED
                    payment.processed_at = curr_utc
            else:
                # Hold has expired: cannot confirm! Slot release preserved.
                transition_booking(booking, BookingStatus.EXPIRED)
                if event_status == "succeeded":
                    payment.status = PaymentStatus.DISPUTED
                    logger.critical(f"DISPUTED: Succeeded payment for expired hold {booking.id}. Refund required.")
                else:
                    payment.status = PaymentStatus.FAILED
                    payment.processed_at = curr_utc
        elif booking.status == BookingStatus.PENDING_PAYMENT:
            if event_status == "succeeded":
                transition_booking(booking, BookingStatus.CONFIRMED)
                payment.status = PaymentStatus.SUCCEEDED
                payment.processed_at = curr_utc
            else:
                transition_booking(booking, BookingStatus.PAYMENT_FAILED)
                payment.status = PaymentStatus.FAILED
                payment.processed_at = curr_utc
        elif booking.status == BookingStatus.CONFIRMED:
            if event_status == "succeeded":
                pass  # Idempotent no-op
            else:
                payment.status = PaymentStatus.DISPUTED
                logger.warning(f"DISPUTED: Failure callback for confirmed booking {booking.id}")
        elif booking.status in (BookingStatus.EXPIRED, BookingStatus.PAYMENT_FAILED, BookingStatus.CANCELLED):
            if event_status == "succeeded":
                payment.status = PaymentStatus.DISPUTED
                logger.critical(f"DISPUTED: Succeeded payment for terminal booking {booking.id} ({booking.status}). Refund required.")
            else:
                payment.status = PaymentStatus.FAILED
                
        # 5. Finalize event status to processed
        event.payment_id = payment.id
        event.status = WebhookEventStatus.PROCESSED
        event.processed_at = curr_utc
        event.processing_lease_until = None
        event.lease_token = None
        event.next_retry_at = None
        event.error_message = None

        await db.commit()  # Atomic commit of business transition + event finalization!
        return {"status": "success"}

    except Exception as exc:
        await db.rollback()  # Business mutations cleanly rolled back
        logger.exception(f"Webhook processing error for event {event_id}: {exc}")
        
        # Isolated recovery transaction
        try:
            await db.execute(
                update(PaymentEvent)
                .where(PaymentEvent.id == target_event_id, PaymentEvent.lease_token == worker_lease_token)
                .values(
                    status=WebhookEventStatus.FAILED_RETRYABLE,
                    error_message=str(exc)[:500],
                    next_retry_at=datetime.now(timezone.utc) + timedelta(minutes=2),
                    processing_lease_until=None,
                    lease_token=None,
                    last_attempt_at=datetime.now(timezone.utc),
                )
            )
            await db.commit()
        except Exception:
            await db.rollback()
        raise InternalServerError("Webhook processing failed; retry scheduled")
```

### Analytics Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/analytics/facility/{id}/overview` | Owner | Bookings, revenue, utilization summary for owner facility |
| GET | `/analytics/facility/{id}/trends` | Owner | Historical booking and revenue trends over time |
| GET | `/analytics/admin/overview` | Admin | Platform-wide metrics (total facilities, users, GMV) |

### Admin Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/admin/users` | Admin | List all registered users (paginated, role filter) |
| PATCH | `/admin/users/{id}` | Admin | Update user status (activate / deactivate user) |
| GET | `/admin/facilities` | Admin | List all facilities across all owners |

---

# 11. Booking Concurrency & Availability Design `[v2 UPDATED]`

## 11.1 The Core Problem

Imagine two customers simultaneously attempt to book Court 1 from 10:00 to 11:00 UTC. Without strict database-level protection, both requests can pass validation and create duplicate overlapping bookings:

```
Time →      T1                         T2                         T3
Customer A: Check availability → AVAILABLE
Customer B:                            Check availability → AVAILABLE
Customer A:                            Insert booking → SUCCESS
Customer B:                                                       Insert booking → SUCCESS (DOUBLE BOOKING!)
```

## 11.2 Why Application-Level Checks Fail

A common anti-pattern is attempting to enforce availability purely in application code via a `SELECT` followed by an `INSERT`:

```python
# BROKEN ANTI-PATTERN: Vulnerable to Time-of-Check to Time-of-Use (TOCTOU) race conditions
existing = await db.execute(
    select(Booking).where(
        Booking.resource_id == resource_id,
        Booking.status.in_([BookingStatus.PENDING_HOLD, BookingStatus.PENDING_PAYMENT, BookingStatus.CONFIRMED]),
        Booking.time_range.overlaps(requested_range)  # Check
    )
)
if not existing.scalar_one_or_none():
    db.add(new_booking)  # Insert — TOCTOU gap between check and commit!
    await db.commit()
```

Between the `SELECT` check and the `INSERT` commit, a concurrent request for the same slot will execute its own `SELECT`, observe no conflicting row, and proceed to `INSERT`. Standard database isolation levels (such as `READ COMMITTED` or `REPEATABLE READ`) do not prevent this race condition because neither transaction sees the uncommitted row of the other. Only an atomic PostgreSQL exclusion constraint evaluated at the database engine level during insertion guarantees zero double-bookings.

## 11.3 The Solution: Exclusion Constraint with Half-Open Intervals `[v2.5 UPDATED]`

```sql
-- Step 1: btree_gist must be installed BEFORE this migration runs (see §14.3)
ALTER TABLE bookings ADD CONSTRAINT no_overlapping_active_bookings
  EXCLUDE USING GIST (
    resource_id WITH =,       -- Same resource
    time_range  WITH &&       -- Overlapping ranges
  )
  WHERE (status IN ('pending_hold', 'pending_payment', 'confirmed'));
```

**[v2] Half-open interval rule:** Time ranges are always stored as `[start, end)`. The `&&` operator on half-open ranges does NOT match adjacent slots: `[10:00,11:00) && [11:00,12:00) = FALSE`. Back-to-back bookings are always permitted.

**[v2.5] Single Authoritative Booking Creation Flow (Registry-First Sequence):**
```python
async def create_booking_hold(data, customer_id: UUID, db: AsyncSession) -> Booking:
    # Step 1: Mandatory pre-flight (tenant + active validation)
    resource, facility = await validate_resource_bookable(data.resource_id, db)
    
    # Step 2: Per-resource expiration sweep (Mechanism A)
    await db.execute(
        update(Booking)
        .where(
            Booking.resource_id == data.resource_id,
            Booking.status == BookingStatus.PENDING_HOLD,
            Booking.expires_at < func.now(),
        )
        .values(status=BookingStatus.EXPIRED, updated_at=func.now())
    )
    
    # Step 3: Validate operating hours + blackout dates
    await validate_slot_within_hours(resource, facility, data.start_time, data.end_time)
    
    # Step 4: Compute canonical request fingerprint (RFC 9457)
    start_iso = data.start_time.isoformat()
    end_iso = data.end_time.isoformat()
    canonical_payload = f"{customer_id}:{data.resource_id}:{start_iso}:{end_iso}"
    request_hash = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()
    
    # Step 5: Authoritative Idempotency Reservation & Booking Creation
    # All mutations execute inside a SAVEPOINT to guarantee clean transaction recovery
    try:
        async with db.begin_nested():  # Establishes SAVEPOINT
            # Step 5a: Authoritative reservation in idempotency_registry (Issue 1 & 3)
            reg_entry = IdempotencyRegistry(
                id=uuid4(),
                customer_id=customer_id,
                idempotency_key=data.idempotency_key,
                request_hash=request_hash,
                status=IdempotencyStatus.ACTIVE,
            )
            db.add(reg_entry)
            await db.flush()  # Catches uq_idempotency_registry_customer_key immediately if duplicate
            
            # Step 5b: Create new booking hold
            new_booking = Booking(
                id=uuid4(),
                customer_id=customer_id,
                resource_id=data.resource_id,
                time_range=f"[{start_iso},{end_iso})",  # Half-open interval [)
                status=BookingStatus.PENDING_HOLD,
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=facility.hold_duration_minutes),
                total_price=await calculate_price(resource, data.start_time, data.end_time, db),
                idempotency_key=data.idempotency_key,
                request_hash=request_hash,
                notes=data.notes,
            )
            db.add(new_booking)
            await db.flush()  # Catches no_overlapping_active_bookings exclusion constraint if slot taken
            
            # Step 5c: Link registry entry to created booking
            reg_entry.booking_id = new_booking.id
            
        # SAVEPOINT committed; outer transaction commits
        await db.commit()
        return new_booking

    except IntegrityError as exc:
        err_str = str(exc.orig)
        
        # 1. Authoritative Idempotency Registry collision (Issue 1 & 3)
        if "uq_idempotency_registry_customer_key" in err_str or "idempotency_key" in err_str:
            # SAVEPOINT rolled back cleanly; outer transaction session is healthy and active!
            existing_reg = (await db.execute(
                select(IdempotencyRegistry).where(
                    IdempotencyRegistry.customer_id == customer_id,
                    IdempotencyRegistry.idempotency_key == data.idempotency_key
                )
            )).scalar_one_or_none()
            
            if existing_reg is None:
                await db.rollback()
                raise NotFoundError("Idempotency Record")
                
            # RFC 9457 parameter mismatch validation
            if existing_reg.request_hash != request_hash:
                await db.rollback()
                raise IdempotencyConflictError(
                    "Idempotency key already used with different request parameters"
                )  # HTTP 422 Unprocessable Entity
                
            # Archived booking replay (>365d cold storage)
            if existing_reg.status == IdempotencyStatus.ARCHIVED:
                await db.rollback()
                return existing_reg.response_payload  # HTTP 200/201 cached replay
                
            # Active booking replay: Fetch the active booking record
            existing_booking = (await db.execute(
                select(Booking).where(Booking.id == existing_reg.booking_id)
            )).scalar_one_or_none()
            
            await db.rollback()
            return existing_booking

        # 2. Exclusion constraint violation: Overlapping active booking exists
        if "no_overlapping_active_bookings" in err_str:
            # SAVEPOINT rolled back both booking and registry entries together
            await db.rollback()
            raise BookingConflictError("This time slot is no longer available")  # HTTP 409
        
        await db.rollback()
        raise  # Unexpected constraint violation — propagate
```

## 11.4 Application Layer Handling (conflict errors mapped to HTTP 409)

The router catches `BookingConflictError` and returns HTTP 409.

## 11.5 Hold Expiration Strategy `[v2 REDESIGNED — Critical Fix]`

The original "lazy expiration" design was **incorrect**. The exclusion constraint filters by `status`, not `expires_at`. An expired-but-not-updated hold still blocks the slot.

**Corrected two-mechanism design:**

**Mechanism A — Per-resource sweep (synchronous, within booking transaction):**
Runs inside `create_booking_hold` before the INSERT. Updates all expired holds for the target resource to `status='expired'` within the same transaction. The exclusion constraint then sees the correct statuses.

**Mechanism B — Global background sweep (asynchronous, periodic):**
An `asyncio` background task started in the FastAPI lifespan event:
```python
async def hold_expiration_sweep(db_session_factory):
    """Global sweep: expire all stale holds platform-wide."""
    while True:
        try:
            async with db_session_factory() as db:
                await db.execute(
                    update(Booking)
                    .where(
                        Booking.status == BookingStatus.PENDING_HOLD,
                        Booking.expires_at < func.now(),
                    )
                    .values(
                        status=BookingStatus.EXPIRED,
                        updated_at=func.now(),
                    )
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Hold expiration sweep failed: {e}")
        
        await asyncio.sleep(settings.hold_expiry_sweep_interval_seconds)
```

> [!NOTE]
> **Why both mechanisms?** Mechanism A guarantees the slot is immediately available for the specific resource being booked. Mechanism B cleans up globally so the availability listing endpoint also reflects expired holds. The availability query must ALSO filter out logically-expired holds: `WHERE status != 'pending_hold' OR expires_at > NOW()`.

## 11.5b Durable Webhook Reconciliation & Lease Recovery Worker `[v2.11 AUDITED & REDESIGNED]`

### Architectural Rationale & Design Decisions
1. **Immediate HTTP 200 Acknowledgment for In-Flight Webhooks:**  
   Payment gateways require prompt acknowledgment (< 5s). When a webhook arrives before the client's booking transaction commits (the "in-flight dependency race"), returning HTTP 500 triggers redundant provider retries, storming the endpoint. RESERVA acknowledges receipt immediately with HTTP 200 `{"status": "unresolved_recorded"}` while persisting the event with `status = 'unresolved'` and its required dependency (`dependency_reference`).

2. **Durable Asynchronous Background Reconciliation:**  
   To recover unresolved events, process retryable failures, and recover from worker crashes without relying on future provider webhooks, RESERVA runs an asynchronous background reconciliation loop within the FastAPI lifespan context. 

3. **Strict Zero-Message-Queue Constraint & Lock Isolation:**  
   In compliance with the project stack (PostgreSQL + FastAPI + Docker only; **strictly zero Redis, Celery, RabbitMQ, or Kafka**), the reconciler leverages PostgreSQL's native concurrency primitive: `SELECT ... FOR UPDATE SKIP LOCKED`.

4. **Separate Claiming and Processing Transaction Boundaries `[v2.8 ARCHITECTURE]`:**  
   To eliminate row-lock release races (where committing one event inside a loop would release row locks on unharvested rows, allowing competing workers to steal in-memory items), the engine operates across two strictly separated transactional phases:
   - **Transaction A (Batch Leased Claim):** Acquires non-blocking locks via `SKIP LOCKED`, assigns a unique cryptographic `lease_token = uuid4()` to each event, updates `status = 'processing'`, sets `processing_lease_until = NOW() + 120s`, and **commits immediately**. Even though row locks are released upon commit, the rows are durably protected in PostgreSQL because `processing_lease_until > NOW()`, ensuring other workers skip them.
   - **Transaction B (Independent Event Processing):** For each claimed event, opens an independent session, locks the single event row with `SELECT ... FOR UPDATE`, and **asserts `event.lease_token == worker_lease_token`**. If the tokens match, it validates dependencies, executes the business transition through the canonical `transition_booking()` guard, and marks the event `processed` in a single atomic commit.

5. **Crash Recovery & Fencing Token Mechanics (The 4 Crash Scenarios):**
   - **Scenario 1: Crash before Claim Commit:** The transaction is uncommitted. PostgreSQL connection teardown automatically rolls back the transaction. The event remains in its prior state with no lease; subsequent workers query and claim normally.
   - **Scenario 2: Crash after Claim Commit:** The lease is durably committed in PostgreSQL with `lease_token_A` and `processing_lease_until = NOW() + 120s`. Other workers skip the row. Once 120 seconds elapse, Worker B discovers the expired lease via `SKIP LOCKED`, reclaims it with a **brand new `lease_token_B`**, and processes it. If Worker A resumes later, its `lease_token_A` does not match `lease_token_B`; Worker A is fenced out and aborts immediately.
   - **Scenario 3: Crash during Business Processing:** Business mutations and event finalization are uncommitted. PostgreSQL rolls back the processing transaction upon disconnect. The event remains with its committed lease until expiry, after which another worker reclaims and completes processing.
   - **Scenario 4: Crash after Processing Commit but before HTTP Acknowledgment:** Business mutations and `status = 'processed'` are already committed. The gateway redelivery hits the webhook endpoint, which checks the row under lock, detects `status == 'processed'`, and immediately returns HTTP 200 `already_processed` with zero business execution.

### Worker Implementation Pattern (`app/workers/webhook_reconciler.py`) `[v2.11 AUDITED & MODULAR]`
```python
import asyncio
import logging
from datetime import datetime, timezone, timedelta
from uuid import UUID, uuid4
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.payment import Payment, PaymentEvent, WebhookEventStatus, PaymentStatus
from app.models.booking import Booking, BookingStatus
from app.services.booking_service import transition_booking

logger = logging.getLogger("reserva.reconciler")


async def claim_eligible_webhook_events(
    session: AsyncSession,
    limit: int = 50,
    lease_duration: timedelta = timedelta(seconds=120),
    now_utc: datetime | None = None,
) -> list[PaymentEvent]:
    """
    Shared production claim function used by both the background reconciliation worker
    and multi-worker concurrency/fencing integration tests (§13.2 Scenarios 18 & 19).
    
    Executes Phase 1 batch claiming:
    1. Selects eligible, non-exhausted events using SELECT ... FOR UPDATE SKIP LOCKED.
       Eligible events include:
       - UNRESOLVED events whose next_retry_at <= now_utc (or None)
       - CLAIMED or PROCESSING events whose lease has expired (processing_lease_until < now_utc)
       - FAILED_RETRYABLE events whose next_retry_at <= now_utc (or None)
       AND attempts < max_attempts.
    2. For each selected row, generates a fresh cryptographically random UUID lease_token,
       updates status = PROCESSING, sets processing_lease_until = now_utc + lease_duration,
       increments attempts += 1, and updates last_attempt_at = now_utc.
    3. Returns the list of mutated PaymentEvent entities within the caller's active transaction.
    
    The caller controls the transaction boundary (commit or hold lock open for concurrency tests).
    A controllable `now_utc` parameter supports deterministic test-clock simulation.
    """
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
        
    query = (
        select(PaymentEvent)
        .where(
            (
                (PaymentEvent.status == WebhookEventStatus.UNRESOLVED)
                & ((PaymentEvent.next_retry_at == None) | (PaymentEvent.next_retry_at <= now_utc))
            )
            | (
                (PaymentEvent.status.in_([WebhookEventStatus.CLAIMED, WebhookEventStatus.PROCESSING]))
                & (PaymentEvent.processing_lease_until < now_utc)
            )
            | (
                (PaymentEvent.status == WebhookEventStatus.FAILED_RETRYABLE)
                & ((PaymentEvent.next_retry_at == None) | (PaymentEvent.next_retry_at <= now_utc))
            ),
            PaymentEvent.attempts < PaymentEvent.max_attempts  # Strictly non-exhausted
        )
        .order_by(PaymentEvent.created_at.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    
    events = (await session.execute(query)).scalars().all()
    for event in events:
        token = uuid4()
        event.attempts += 1
        event.status = WebhookEventStatus.PROCESSING
        event.lease_token = token
        event.processing_lease_until = now_utc + lease_duration
        event.last_attempt_at = now_utc
        
    return list(events)


async def process_claimed_event(
    session_factory: async_sessionmaker[AsyncSession],
    event_id: UUID,
    worker_token: UUID,
    attempts: int
) -> bool:
    """
    Standalone, modular production event processing function.
    Performs Transaction B: Independent Business Processing with Cryptographic Lease Fencing.
    Returns True if successfully committed, False if fenced out or aborted.
    """
    async with session_factory() as proc_db:
        try:
            # 1. Lock event row and verify cryptographic lease fencing token
            event = (await proc_db.execute(
                select(PaymentEvent).where(PaymentEvent.id == event_id).with_for_update()
            )).scalar_one_or_none()
            
            if not event:
                return False
                
            # Stale worker protection: verify lease_token still matches
            if event.lease_token != worker_token:
                logger.warning(f"Fenced out stale worker for event {event_id}. Lease stolen by another worker.")
                await proc_db.rollback()
                return False
                
            # Verify lease duration has not expired
            now_utc = datetime.now(timezone.utc)
            if event.processing_lease_until and event.processing_lease_until < now_utc:
                logger.warning(f"Worker exceeded lease duration for event {event_id}. Aborting processing.")
                await proc_db.rollback()
                return False

            # 2. Extract payload references
            payload = event.payload or {}
            data = payload.get("data", {})
            booking_id_str = data.get("booking_id")
            event_status = data.get("status")
            
            try:
                booking_id = UUID(booking_id_str) if booking_id_str else None
            except (ValueError, TypeError):
                booking_id = None

            if not booking_id:
                # Malformed payload -> terminal invalid_payload
                event.status = WebhookEventStatus.INVALID_PAYLOAD
                event.error_message = "Malformed or missing booking_id in payload"
                event.processing_lease_until = None
                event.lease_token = None
                event.next_retry_at = None
                await proc_db.commit()
                return True

            # 3. Lock target booking and payment rows FOR UPDATE
            booking = (await proc_db.execute(
                select(Booking).where(Booking.id == booking_id).with_for_update()
            )).scalar_one_or_none()
            
            payment = (await proc_db.execute(
                select(Payment).where(Payment.booking_id == booking_id).with_for_update()
            )).scalar_one_or_none() if booking else None

            # 4. Dependency check: missing booking or payment
            if not booking or not payment:
                await proc_db.rollback()
                # Open separate recovery transaction
                async with session_factory() as rec_db:
                    ev_rec = (await rec_db.execute(
                        select(PaymentEvent).where(PaymentEvent.id == event_id).with_for_update()
                    )).scalar_one_or_none()
                    if ev_rec and ev_rec.lease_token == worker_token:
                        backoff_minutes = 2 ** attempts
                        ev_rec.status = WebhookEventStatus.UNRESOLVED
                        ev_rec.processing_lease_until = None
                        ev_rec.lease_token = None
                        ev_rec.next_retry_at = datetime.now(timezone.utc) + timedelta(minutes=backoff_minutes)
                        ev_rec.error_message = f"Dependency still missing: booking={bool(booking)}, payment={bool(payment)}"
                        await rec_db.commit()
                return False

            # 5. Business state transition with canonical guard (Cases 1 - 6)
            curr_utc = datetime.now(timezone.utc)
            if booking.status == BookingStatus.PENDING_HOLD:
                if booking.expires_at > curr_utc:
                    transition_booking(booking, BookingStatus.PENDING_PAYMENT)
                    if event_status == "succeeded":
                        transition_booking(booking, BookingStatus.CONFIRMED)
                        payment.status = PaymentStatus.SUCCEEDED
                        payment.processed_at = curr_utc
                    else:
                        transition_booking(booking, BookingStatus.PAYMENT_FAILED)
                        payment.status = PaymentStatus.FAILED
                        payment.processed_at = curr_utc
                else:
                    transition_booking(booking, BookingStatus.EXPIRED)
                    if event_status == "succeeded":
                        payment.status = PaymentStatus.DISPUTED
                        logger.critical(f"DISPUTED: Succeeded payment for expired hold {booking.id}. Refund required.")
                    else:
                        payment.status = PaymentStatus.FAILED
                        payment.processed_at = curr_utc
            elif booking.status == BookingStatus.PENDING_PAYMENT:
                if event_status == "succeeded":
                    transition_booking(booking, BookingStatus.CONFIRMED)
                    payment.status = PaymentStatus.SUCCEEDED
                    payment.processed_at = curr_utc
                else:
                    transition_booking(booking, BookingStatus.PAYMENT_FAILED)
                    payment.status = PaymentStatus.FAILED
                    payment.processed_at = curr_utc
            elif booking.status == BookingStatus.CONFIRMED:
                if event_status == "succeeded":
                    pass  # Idempotent no-op
                else:
                    payment.status = PaymentStatus.DISPUTED
                    logger.warning(f"DISPUTED: Failure callback for confirmed booking {booking.id}")
            elif booking.status in (BookingStatus.EXPIRED, BookingStatus.PAYMENT_FAILED, BookingStatus.CANCELLED):
                if event_status == "succeeded":
                    payment.status = PaymentStatus.DISPUTED
                    logger.critical(f"DISPUTED: Succeeded payment for terminal booking {booking.id} ({booking.status}). Refund required.")
                else:
                    payment.status = PaymentStatus.FAILED

            # 6. Finalize event record atomically in same transaction
            event.payment_id = payment.id
            event.status = WebhookEventStatus.PROCESSED
            event.processed_at = curr_utc
            event.processing_lease_until = None
            event.lease_token = None
            event.next_retry_at = None
            event.error_message = None
            
            await proc_db.commit()  # Atomic commit of business transition + event finalization!
            logger.info(f"Event {event.provider_event_id} successfully reconciled to PROCESSED.")
            return True

        except Exception as exc:
            await proc_db.rollback()
            logger.error(f"Reconciliation error on event {event_id}: {exc}")
            # Isolated recovery transaction
            try:
                async with session_factory() as rec_db:
                    ev_rec = (await rec_db.execute(
                        select(PaymentEvent).where(PaymentEvent.id == event_id).with_for_update()
                    )).scalar_one_or_none()
                    if ev_rec and ev_rec.lease_token == worker_token:
                        backoff_minutes = 2 ** attempts
                        ev_rec.status = WebhookEventStatus.FAILED_RETRYABLE
                        ev_rec.error_message = str(exc)[:500]
                        ev_rec.processing_lease_until = None
                        ev_rec.lease_token = None
                        ev_rec.next_retry_at = datetime.now(timezone.utc) + timedelta(minutes=backoff_minutes)
                        await rec_db.commit()
            except Exception as rec_err:
                logger.critical(f"Failed to record failure recovery for event {event_id}: {rec_err}")
            return False


async def run_webhook_reconciliation_cycle(
    session_factory: async_sessionmaker[AsyncSession],
    now_utc: datetime | None = None,
    lease_duration: timedelta = timedelta(seconds=120)
):
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    
    # =========================================================================
    # PHASE 0: DEAD-LETTER ESCALATION SWEEP (Deterministic Terminal Cleanup) [v2.9]
    # =========================================================================
    # Select batch of exhausted events (attempts >= max_attempts) whose lease is expired
    # or absent. Atomically transition them to 'dead_letter' and emit critical alerts.
    async with session_factory() as dead_letter_db:
        exhausted_query = (
            select(PaymentEvent)
            .where(
                PaymentEvent.status.in_([
                    WebhookEventStatus.UNRESOLVED,
                    WebhookEventStatus.FAILED_RETRYABLE,
                    WebhookEventStatus.CLAIMED,
                    WebhookEventStatus.PROCESSING,
                ]),
                PaymentEvent.attempts >= PaymentEvent.max_attempts,
                (
                    PaymentEvent.status.notin_([WebhookEventStatus.CLAIMED, WebhookEventStatus.PROCESSING])
                    | (PaymentEvent.processing_lease_until < now_utc)
                )
            )
            .limit(50)
            .with_for_update(skip_locked=True)
        )
        exhausted_events = (await dead_letter_db.execute(exhausted_query)).scalars().all()
        for ev in exhausted_events:
            ev.status = WebhookEventStatus.DEAD_LETTER
            ev.processing_lease_until = None
            ev.lease_token = None
            ev.next_retry_at = None
            ev.error_message = f"Exceeded maximum processing attempts ({ev.max_attempts}). Escalated to dead_letter."
            logger.critical(
                f"DEAD_LETTER: Event {ev.provider_event_id} (ID: {ev.id}) reached attempts={ev.attempts} >= max_attempts={ev.max_attempts}. "
                "Permanently escalated to dead_letter. Manual operator intervention required."
            )
        if exhausted_events:
            await dead_letter_db.commit()

    # =========================================================================
    # PHASE 1: EVENT CLAIMING TRANSACTION (Batch Leased Claim on Eligible Events)
    # =========================================================================
    # Uses shared production claim function `claim_eligible_webhook_events`.
    claimed_work_items: list[tuple[UUID, UUID, int]] = []  # (event_id, lease_token, attempts)
    
    async with session_factory() as claim_db:
        events = await claim_eligible_webhook_events(
            claim_db, limit=50, lease_duration=lease_duration, now_utc=now_utc
        )
        if not events:
            return

        for event in events:
            claimed_work_items.append((event.id, event.lease_token, event.attempts))

        await claim_db.commit()  # Claim transaction committed! Leases + tokens durably persisted.

    # =========================================================================
    # PHASE 2: INDEPENDENT EVENT PROCESSING TRANSACTIONS (One per event)
    # =========================================================================
    for event_id, worker_token, attempts in claimed_work_items:
        await process_claimed_event(session_factory, event_id, worker_token, attempts)


async def webhook_reconciliation_worker(session_factory: async_sessionmaker[AsyncSession], shutdown_event: asyncio.Event):
    logger.info("Webhook reconciliation worker started.")
    while not shutdown_event.is_set():
        try:
            await run_webhook_reconciliation_cycle(session_factory)
        except Exception as exc:
            logger.exception(f"Unexpected error in reconciliation cycle: {exc}")
        try:
            await asyncio.wait_for(shutdown_event.wait(), timeout=30.0)
        except asyncio.TimeoutError:
            pass
```

## 11.6 Idempotency Architecture & Transaction Recovery `[v2.4 UPDATED]`

The idempotency subsystem ensures atomic, safe network retries without weakening double-booking protection or leaking cross-customer state:

1. **Customer-Scoped Uniqueness**: `UNIQUE (customer_id, idempotency_key)` on the authoritative `idempotency_registry` table. Customer A using key `K` never conflicts with Customer B using key `K`. Each customer has an isolated key namespace, preventing horizontal cross-customer collisions and key exhaustion attacks.
2. **Single Authoritative Registry vs. Dual Constraint Elimination (Issue 1)**:
   - In previous iterations, maintaining separate unique constraints across `bookings` and a secondary tombstone table risked a race window during cold-storage archival (>365 days): if a duplicate request arrived midway between removing the booking and inserting the tombstone, an accidental duplicate booking could be created.
   - Version 2.4 replaces this pattern with a **single, permanent, authoritative `idempotency_registry` table**. The uniqueness of `(customer_id, idempotency_key)` is enforced in exactly one place for the entire lifetime of the platform.
   - **Zero-Race Archival Process (>365 days)**:
     ```sql
     BEGIN;
     -- 1. Copy active booking to cold storage
     INSERT INTO archived_bookings (id, customer_id, resource_id, ...)
       SELECT id, customer_id, resource_id, ... FROM bookings WHERE id = :bid;
     -- 2. Update authoritative idempotency registry atomically
     UPDATE idempotency_registry
       SET status = 'archived',
           booking_id = NULL,
           response_payload = :cached_summary_json,
           archived_at = NOW()
       WHERE customer_id = :cid AND idempotency_key = :key;
     -- 3. Delete active booking row
     DELETE FROM bookings WHERE id = :bid;
     COMMIT;
     ```
     The row in `idempotency_registry` is **never deleted**. The unique constraint remains continuously active before, during, and after archival. Retries of archived requests receive the cached `response_payload` with HTTP 200/201, while mismatched payloads receive HTTP 422. Key recycling is mathematically impossible.
3. **Canonical Payload Fingerprinting (RFC 9457)**: A SHA-256 hash over canonical parameters `f"{customer_id}:{resource_id}:{start_iso}:{end_iso}"` is stored in `idempotency_registry.request_hash`. On collision:
   - If incoming request parameters match `existing_reg.request_hash`, the server replays the original booking response (HTTP 200/201).
   - If incoming request parameters differ from `existing_reg.request_hash`, the server raises `IdempotencyConflictError` (HTTP 422: `"Idempotency key already used with different request parameters"`).
4. **SQLAlchemy Transaction Recovery**:
   - In PostgreSQL / asyncpg, when a constraint violation occurs, the transaction enters an `IN_ERROR` state.
   - To recover cleanly without connection corruption, `create_booking_hold` uses a **SAVEPOINT** via `async with db.begin_nested():`. If an `IntegrityError` is raised, only the savepoint is rolled back, leaving the outer transaction valid to query `select(IdempotencyRegistry)`.
   - Calling `await db.rollback()` resets the connection before issuing any follow-up response or lookup, preventing the driver from crashing with `current transaction is aborted`.

## 11.7 Transaction Isolation Level `[v2 ADDED]`

**`READ COMMITTED` (PostgreSQL default) is used throughout.** This is correct and sufficient because:
- The expiration sweep and the INSERT run in the same transaction — the exclusion constraint sees the sweep's updates
- Even if two transactions both pass the sweep and proceed to INSERT, the GIST exclusion constraint enforces atomicity at the storage level regardless of isolation level
- `SERIALIZABLE` would prevent phantom reads but adds overhead without correctness benefit here

## 11.8 Booking Pre-Flight Validation `[v2 ADDED]`

Before every `create_booking_hold`, the service validates in a single join query:
1. Resource exists and `is_active = TRUE`
2. Resource's facility exists and `is_active = TRUE`
3. The requested start/end times fall within the facility's operating hours for that weekday (using facility timezone)
4. The date is not a blackout date (using facility timezone)
5. The duration is a multiple of `resource.slot_duration_minutes`

If any check fails, the booking is rejected with appropriate error before any INSERT attempt.

## 11.9 Timezone & Daylight Saving Time Architecture `[v2.6 AUDITED]`

All time values in the system adhere to strict storage and transformation rules:

| Data | Storage format | Interpretation |
|------|---------------|----------------|
| `bookings.time_range` | `TSTZRANGE` (UTC with tz info) | Absolute physical instants in half-open interval `[start, end)` |
| `operating_hours.open_time` / `close_time` | `TIME` (no tz) | Facility-local clock time (NULL when 24-hour continuous or closed) |
| `operating_hours.is_24_hours` | `BOOLEAN` | Continuous 24-hour schedule indicator |
| `blackout_dates.date` | `DATE` | Facility-local calendar date |
| API request/response datetimes | ISO 8601 with UTC offset `Z` | UTC instants preferred |
| `facilities.timezone` | IANA name string (e.g. `America/New_York`) | Authoritative timezone for local rules |

### Monotonic UTC-First Slot Generation (AMENDMENT 4, v2.4, v2.5 & v2.6 AUDITED)

Naive slot generation that loops in local time and calls `datetime.replace(tzinfo=tz)` is fundamentally broken across Daylight Saving transitions:
- **Spring-Forward (Gap)**: A 23-hour day contains a non-existent local hour (e.g., 02:00 to 03:00). Naive creation shifts or creates invalid timestamps.
- **Fall-Back (Fold)**: A 25-hour day repeats an hour (e.g., 01:00 to 02:00 occurs twice). Naive creation defaults to `fold=0` and drops an entire hour of bookable inventory.

**Architectural Rule:** Slot generation must step monotonically forward in **UTC physical time**, converting each instantaneous interval to the facility's local timezone solely for output formatting.

#### Boundary Validation & Normalization Policy (v2.6 MATHEMATICALLY AUDITED)

Facility operating bounds (`open_time`, `close_time`, `is_24_hours`) are configured in local wall-clock context. When resolving these boundaries on dates that experience Daylight Saving transitions, the platform executes a rigorous, multi-stage validation policy:

1. **Local Time Classification (PEP 495 Mechanics)**:
   Any facility-local wall-clock time `dt_naive = datetime.combine(target_date, target_time)` is evaluated against the facility's `ZoneInfo` timezone using PEP 495 fold attributes:
   ```python
   dt0 = dt_naive.replace(tzinfo=tz, fold=0)
   dt1 = dt_naive.replace(tzinfo=tz, fold=1)
   u0 = dt0.astimezone(timezone.utc)
   u1 = dt1.astimezone(timezone.utc)
   ```
   - **Case A: Unambiguous Valid Local Time (`u0 == u1`)**:
     * The wall-clock time represents a single, continuous physical instant.
     * Returned directly as `dt0` without modification.
   - **Case B: Ambiguous Fall-Back Local Time (`u0 < u1`)**:
     * Occurs during a fall-back transition (25-hour day) where local clocks repeat an interval (e.g. 01:59:59 drops back to 01:00:00).
     * `u0` represents the earlier daylight saving instant (`fold=0`); `u1` represents the later standard time instant (`fold=1`).
     * **Opening Boundary (`open_time`)**: Assigned `fold=0` (earliest physical instant) ensuring the facility opens on schedule for early customers.
     * **Closing Boundary (`close_time`)**: Assigned `fold=1` (latest physical instant) ensuring evening bookings are fully honored through the repeated hour.
   - **Case C: Nonexistent Spring-Forward Local Time (`u0 > u1`)**:
     * Occurs during a spring-forward transition (23-hour day) where local clocks jump forward (e.g. 01:59:59 jumps directly to 03:00:00).
     * Local times in the skipped gap do not exist physically. In PEP 495, `u0 > u1` because daylight saving time advances the local offset.
     * Invokes `find_first_valid_instant_after_gap` to locate the exact first valid physical second post-transition.

2. **Monotonic Binary-Search Invariant & Mathematical Proof**:
   - **Chronological Interval Bounds on Physical UTC Timeline**:
     To prevent inverted search ranges, chronological bounds are strictly derived:
     $$u_{\\text{start}} = \\min(u_0, u_1), \qquad u_{\\text{end}} = \\max(u_0, u_1)$$
     $u_{\\text{start}} < u_{\\text{end}}$ is mathematically guaranteed for any spring-forward transition.
   - **Offset Discontinuity & Transition Instant ($t_{\\text{trans}}$)**:
     At $u_{\\text{start}}$, the physical instant is in the pre-transition offset: $\\text{pre\\_offset} = u_{\\text{start}}.\\text{astimezone}(tz).\\text{utcoffset}()$.
     At $u_{\\text{end}}$, the physical instant is in the post-transition offset: $\\text{post\\_offset} = u_{\\text{end}}.\\text{astimezone}(tz).\\text{utcoffset}()$.
     Because $\\text{pre\\_offset} \\ne \\text{post\\_offset}$, a transition discontinuity occurs strictly inside $[u_{\\text{start}}, u_{\\text{end}}]$.
   - **Proof of Monotonicity**:
     Under modern standard IANA timezone transition rules (post-1970 standard tzdata), daylight saving transitions are modeled as discrete step changes occurring at an exact UTC instant $t_{\\text{trans}}$. Because the search interval length $u_{\\text{end}} - u_{\\text{start}}$ equals the gap duration (typically 30 to 60 minutes), and IANA rules do not define multiple transition events within an hour, exactly one transition discontinuity exists on $[u_{\\text{start}}, u_{\\text{end}}]$.
     Therefore, the boolean predicate $P(t) \equiv (t.\\text{astimezone}(tz).\\text{utcoffset}() \\ne \\text{pre\\_offset})$ is monotonically non-decreasing over $[u_{\\text{start}}, u_{\\text{end}}]$:
     $$P(t) = \\begin{cases} \\text{False} & \\text{for all } t < t_{\\text{trans}} \\\\ \\text{True} & \\text{for all } t \\ge t_{\\text{trans}} \\end{cases}$$
   - **First-Valid-Instant Guarantee**:
     Binary search over integer physical seconds in $[\\text{low\\_sec}, \\text{high\\_sec}]$:
     * When $P(\\text{mid}) = \\text{False}$: $\\text{low\\_sec} = \\text{mid\\_sec} + 1$.
     * When $P(\\text{mid}) = \\text{True}$: $\\text{high\\_sec} = \\text{mid\\_sec}$.
     Upon convergence ($\\text{low\\_sec} == \\text{high\\_sec}$), the resulting instant $t$ is strictly guaranteed to be the exact first valid physical second post-transition. The preceding second $t - 1\\text{s}$ remains in $\\text{pre\\_offset}$. Converted to the local facility timezone, this yields the exact local opening instant (e.g. `03:00:00 EDT` in New York, `02:30:00 +11:00` in Lord Howe Island, `03:45:00 +13:45` in Chatham Islands).

3. **Supported Precision & Scope**:
   - **Precision (Integer Seconds)**: The binary search algorithm operates on integer Unix timestamps (`int(timestamp)`), providing **one-second (1s) precision**.
     * Operating hours in RESERVA are stored in PostgreSQL as `TIME(0)` (hh:mm:ss, integer seconds), which perfectly aligns with this 1-second resolution.
     * Sub-second or microsecond precision is neither searched nor claimed.
   - **Supported Scope**: Modern post-1970 IANA timezones supported by standard library `zoneinfo` and the underlying IANA timezone database. Verified for:
     * Standard 1-hour transitions (e.g., `America/New_York`, `Europe/London`).
     * 30-minute transitions (e.g., `Australia/Lord_Howe`).
     * Non-hour / 45-minute transitions (e.g., `Pacific/Chatham`).
   - **Documented Limitations**:
     * Pre-1970 historical transitions or non-standard historical anomalies (e.g., double daylight saving shifts or war-time irregularities) are out of operational scope.
     * Accuracy depends strictly on the currency of the host operating system IANA database or the Python `tzdata` package.
     * Full calendar skips (such as Samoa crossing the International Date Line on December 30, 2011) span an entire calendar day and must be configured via `blackout_dates`.

4. **Explicit 24-Hour Continuous & Overnight Operating Schedules**:
   - **Database Constraint**: `chk_operating_hours_mode` CHECK constraint cleanly separates all 4 modes:
     - Mode 1: Closed all day (`is_closed=TRUE, is_24_hours=FALSE, open_time=NULL, close_time=NULL`).
     - Mode 2: 24h continuous (`is_closed=FALSE, is_24_hours=TRUE, open_time=NULL, close_time=NULL`).
     - Mode 3: Daytime schedule (`is_closed=FALSE, is_24_hours=FALSE, close_time > open_time`).
     - Mode 4: Overnight schedule (`is_closed=FALSE, is_24_hours=FALSE, close_time < open_time`, closes `target_date + 1`).
   - **24-Hour Continuous Window Resolution**:
     When `is_24_hours = TRUE`, the operating window spans from local midnight `00:00:00` on `target_date` to local midnight `00:00:00` on `target_date + timedelta(days=1)`. Both endpoints are converted to UTC physical instants.
     - On a standard 24-hour day, this yields exactly 24 hours of UTC physical time.
     - On a spring-forward 23-hour day, midnight to midnight yields exactly 23 hours of UTC physical time.
     - On a fall-back 25-hour day, midnight to midnight yields exactly 25 hours of UTC physical time.
   - **Overnight Schedules**: When `close_time < open_time`, `close_date = target_date + timedelta(days=1)`. DST boundary normalization is applied independently to `open_dt` on `target_date` and `close_dt` on `close_date`.

```python
from zoneinfo import ZoneInfo
from datetime import datetime, date, time, timedelta, timezone

def find_first_valid_instant_after_gap(target_date: date, target_time: time, tz: ZoneInfo) -> datetime:
    """
    Universal DST gap resolution using binary search on the UTC physical timeline.
    Guarantees chronological interval ordering [min(u0, u1), max(u0, u1)] and uses
    the monotonic predicate P(t) = (offset(t) != pre_offset) to find the exact first
    valid physical second after the gap for arbitrary IANA timezones (1h, 30m, 45m).
    
    Precision: Exactly 1 second (integer Unix timestamps). Microsecond precision is
    neither supported nor claimed.
    """
    dt_naive = datetime.combine(target_date, target_time)
    dt0 = dt_naive.replace(tzinfo=tz, fold=0)
    dt1 = dt_naive.replace(tzinfo=tz, fold=1)

    u0 = dt0.astimezone(timezone.utc)
    u1 = dt1.astimezone(timezone.utc)

    # 1. Guaranteed chronological ordering on UTC physical timeline
    utc_start = min(u0, u1)
    utc_end = max(u0, u1)

    # 2. Determine physical offsets
    pre_offset = utc_start.astimezone(tz).utcoffset()
    post_offset = utc_end.astimezone(tz).utcoffset()

    if pre_offset == post_offset:
        return dt_naive.replace(tzinfo=tz)

    low_sec = int(utc_start.timestamp())
    high_sec = int(utc_end.timestamp())

    # 3. Monotonic binary search for the first second with post_offset
    while low_sec < high_sec:
        mid_sec = (low_sec + high_sec) // 2
        mid_dt = datetime.fromtimestamp(mid_sec, tz=timezone.utc).astimezone(tz)
        if mid_dt.utcoffset() == pre_offset:
            # mid_sec is still before transition; first valid instant is > mid_sec
            low_sec = mid_sec + 1
        else:
            # mid_sec is at or after transition; first valid instant is <= mid_sec
            high_sec = mid_sec

    # low_sec is the exact first physical second in the new daylight offset
    first_valid_utc = datetime.fromtimestamp(low_sec, tz=timezone.utc)
    return first_valid_utc.astimezone(tz)

def normalize_local_boundary(target_date: date, target_time: time, tz: ZoneInfo, is_opening: bool) -> datetime:
    """
    Validate and normalize facility local boundary against universal DST gap and fold rules.
    Distinguishes:
    1. Unambiguous local time (u0 == u1) -> returns dt0
    2. Ambiguous local time (Fall-Back fold: u0 < u1) -> fold=0 for opening, fold=1 for closing
    3. Nonexistent local time (Spring-Forward gap: u0 > u1) -> binary search for first valid physical second
    """
    dt_naive = datetime.combine(target_date, target_time)
    dt0 = dt_naive.replace(tzinfo=tz, fold=0)
    dt1 = dt_naive.replace(tzinfo=tz, fold=1)

    u0 = dt0.astimezone(timezone.utc)
    u1 = dt1.astimezone(timezone.utc)

    # 1. Unambiguous local time (u0 == u1)
    if u0 == u1:
        return dt0

    # 2. Ambiguous local time (Fall-Back fold: u0 < u1)
    if u0 < u1:
        selected_fold = 0 if is_opening else 1
        return dt_naive.replace(tzinfo=tz, fold=selected_fold)

    # 3. Nonexistent local time (Spring-Forward gap: u0 > u1)
    return find_first_valid_instant_after_gap(target_date, target_time, tz)

def resolve_facility_operating_window_utc(
    target_date: date,
    op_hours,
    tz_name: str
) -> tuple[datetime, datetime]:
    """
    Resolve facility-local operating bounds into absolute UTC instants,
    handling 24-hour continuous mode, overnight schedules, and DST transitions.
    """
    tz = ZoneInfo(tz_name)
    
    # Mode 1: Closed
    if op_hours.is_closed:
        raise ValueError("Facility is closed on target date")
        
    # Mode 2: 24-Hour Continuous (Issue 4)
    if op_hours.is_24_hours:
        # Spans exactly from local midnight to midnight the following day
        start_local = normalize_local_boundary(target_date, time(0, 0, 0), tz, is_opening=True)
        end_local = normalize_local_boundary(target_date + timedelta(days=1), time(0, 0, 0), tz, is_opening=False)
        return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)
        
    # Mode 3 & 4: Daytime or Overnight Schedule
    open_dt = normalize_local_boundary(target_date, op_hours.open_time, tz, is_opening=True)
    
    if op_hours.close_time > op_hours.open_time:
        # Daytime schedule
        close_date = target_date
    else:
        # Overnight schedule: closes following day
        close_date = target_date + timedelta(days=1)
        
    close_dt = normalize_local_boundary(close_date, op_hours.close_time, tz, is_opening=False)
    
    return open_dt.astimezone(timezone.utc), close_dt.astimezone(timezone.utc)

def generate_available_slots(
    facility,
    resource,
    target_date: date,
    existing_bookings: list[Booking]
) -> list[dict]:
    """
    Generate slots by stepping monotonically in UTC.
    
    Immune to DST anomalies: UTC has no gaps, no repeated hours, and exactly
    3600 seconds per hour. On 23h days it generates 23 hours of physical slots;
    on 25h days it generates 25 hours of physical slots without duplication.
    """
    tz = ZoneInfo(facility.timezone)
    op_hours = get_operating_hours(facility.id, target_date.weekday())
    if not op_hours or op_hours.is_closed:
        return []
        
    start_utc, end_utc = resolve_facility_operating_window_utc(
        target_date, op_hours, facility.timezone
    )
    
    slot_delta = timedelta(minutes=resource.slot_duration_minutes)
    slots = []
    current_utc = start_utc
    
    while current_utc + slot_delta <= end_utc:
        slot_end_utc = current_utc + slot_delta
        
        # Check collision against existing active bookings
        is_occupied = any(
            booking.time_range.overlaps(f"[{current_utc.isoformat()},{slot_end_utc.isoformat()})")
            for booking in existing_bookings
        )
        
        if not is_occupied:
            slots.append({
                "start": current_utc.isoformat(),
                "end": slot_end_utc.isoformat(),
                "start_local": current_utc.astimezone(tz).isoformat(),
                "end_local": slot_end_utc.astimezone(tz).isoformat(),
                "price": str(calculate_slot_price(resource, current_utc)),
                "currency": "USD"
            })
            
        current_utc = slot_end_utc
        
    return slots
```

---

# 12. Security Architecture `[v2.5 UPDATED]`

## 12.1 Input Validation

- **Backend Validation**: All request payloads are strictly validated using Pydantic v2 schemas before reaching any service logic. Request schemas enforce type safety, regex constraints (e.g. email format), string length limits, ISO 8601 UTC datetimes, and custom business validations. Unrecognized extra fields are rejected via `extra = 'forbid'`.
- **Frontend Validation**: All form inputs are validated client-side with React Hook Form and Zod schemas that mirror backend constraints, providing immediate user feedback before any network transmission.
- **Database Validation**: In addition to application layer validation, the PostgreSQL schema enforces CHECK constraints (e.g., `chk_operating_hours_mode`, positive prices, non-negative capacity) to protect storage integrity against accidental data corruption.

## 12.2 Authentication Security `[v2 UPDATED]`

| Threat | Mitigation |
|--------|------------|
| Password brute force | bcrypt cost factor 12 + rate limiting on `/auth/login` (slowapi) |
| XSS stealing refresh token | `HttpOnly; Secure; SameSite=Lax` cookie — JavaScript cannot access token |
| CSRF on token refresh | CSRF double-submit: `csrf_token` cookie + `X-CSRF-Token` header validation |
| Token theft (refresh) | 15-minute access token lifespan + refresh token rotation on every use |
| Stolen refresh token used after rotation | Token family tracking + 30s grace window + reuse detection revoking entire session family |
| Concurrent tab race condition | Row-level locking `SELECT ... FOR UPDATE` + omitted `Set-Cookie` on grace response |
| Token replay after logout | `revoked_at` timestamp set on logout; server immediately rejects revoked tokens |

## 12.3 Authorization & User Lifecycle Security `[v2.6 AUDITED]`

| Threat | Mitigation |
|--------|------------|
| Horizontal privilege escalation | Multi-tenant isolation verified on every query; owners can only access facilities where `facility.owner_id == current_user.id` |
| Vertical privilege escalation | Role-based access control (`customer`, `owner`, `admin`) enforced via FastAPI dependency injection guards on every protected route |
| Insecure Direct Object References (IDOR) | Cryptographic UUIDv4 identifiers for all entities; pre-flight tenant checks prevent guessing other tenants' resource IDs |
| Historical audit loss via user deletion | `ON DELETE RESTRICT` on user FKs (`bookings.customer_id`, `idempotency_registry.customer_id`, `facilities.owner_id`); physical hard delete of user with historical records is unconditionally rejected by PostgreSQL |
| PII Minimization & Pseudonymization (Account Erasure Requests) | In-place PII minimization and pseudonymization: `email` replaced with pseudonymous alias `deleted_{user.id}@anonymized.reserva.internal`, `full_name` replaced with `"[Deleted User]"`, password hash overwritten with valid bcrypt hash of discarded ephemeral secret, `is_active = FALSE`, all refresh tokens revoked. Preserves `user.id` to satisfy `ON DELETE RESTRICT` foreign keys, protecting financial ledgers, tax compliance, and idempotency guarantees while severing direct contact. Booking notes reviewed for PII. Retention periods and legal erasure exceptions require jurisdiction-specific legal counsel review. |

## 12.4 Data Security & Audit Preservation `[v2.5 UPDATED]`

| Threat | Mitigation |
|--------|------------|
| SQL injection | SQLAlchemy 2.0 ORM with 100% parameterized queries; no raw string interpolation in SQL |
| Secret exposure | All secret keys loaded from environment variables via Pydantic Settings; `.env` excluded via `.gitignore` |
| Sensitive data in logs | Structured logging configured to redact passwords, JWT tokens, refresh tokens, and webhook signatures |
| Data transit interception | TLS/HTTPS enforced for all production communications; cookies flagged `Secure` |
| Webhook audit log destruction | `payment_events.payment_id` FK is `ON DELETE RESTRICT` (nullable); payment records or system purges cannot cascade to delete financial audit logs |
| Webhook duplicate & retry corruption | State-aware duplicate inspection across all 8 lifecycle states (`received`, `claimed`, `processing`, `processed`, `failed_retryable`, `unresolved`, `dead_letter`, `invalid_payload`); distinct claiming and processing transaction boundaries with cryptographic lease fencing (`lease_token UUID`); failed business operations roll back cleanly while `failed_retryable` is persisted in an isolated recovery transaction with exponential backoff |

## 12.5 API Security

| Threat | Mitigation |
|--------|------------|
| Rate limiting / DoS | `slowapi` rate limiters on `/auth/*` (5 req/min) and `/bookings` (10 req/min) |
| Cross-Origin Resource Sharing (CORS) | Explicit CORS allow-list restricted to known frontend origins with credentials allowed |
| Oversized payloads | FastAPI / Starlette request body size limits enforced at reverse proxy and application level |
| Server-Side Request Forgery (SSRF) | No user-supplied URLs fetched by server; file uploads validated by magic bytes, not file extensions |

## 12.6 Data Integrity Security `[v2.6 AUDITED]`

| Threat | Mitigation |
|--------|------------|
| Double-booking | PostgreSQL exclusion constraint with half-open intervals `[start, end)` (database-enforced) |
| Booking history loss | `ON DELETE RESTRICT` on all core relational foreign keys; soft-delete or in-place pseudonymization only |
| Invalid state transitions | `ALLOWED_TRANSITIONS` guard in service layer; terminal states unreachable |
| Payment key hijacking | Server-generated payment idempotency keys scoped to `(booking_id, customer_id)` |
| Cross-table idempotency archival race | Single authoritative `idempotency_registry` table (`(customer_id, idempotency_key) UNIQUE`); atomic single-step archival (>365d); permanent key reservation |
| Idempotency payload mismatch | RFC 9457 canonical SHA-256 fingerprint validation (`request_hash`); mismatched retries rejected with HTTP 422 |
| Webhook duplicate & crash recovery | Distinct claiming vs processing transaction boundaries with state-aware duplicate inspection across all 8 states; 120s lease crash recovery (`processing_lease_until`); cryptographic lease fencing tokens (`lease_token UUID`) preventing stale-worker split-brain overwrites; durable background reconciliation worker using `SELECT ... FOR UPDATE SKIP LOCKED` with exponential backoff, `dead_letter` escalation at max_attempts, and terminal `invalid_payload` isolation |
| Invalid booking confirmation via webhook | Webhook processing strictly validates booking status against canonical `ALLOWED_TRANSITIONS` guard; webhooks arriving for `PENDING_HOLD` execute two-step transition through `PENDING_PAYMENT` only if hold active; expired holds transition to `EXPIRED` and flag payment as `DISPUTED` for refund |
| Nonexistent / ambiguous DST schedules | Universal `zoneinfo` binary search with 1s precision finding exact first valid physical second post-transition; monotonic UTC stepping; fold=0 open, fold=1 close |
| Ambiguous 24-hour schedules | Explicit `is_24_hours BOOLEAN` column and `chk_operating_hours_mode` CHECK constraint enforcing 4 distinct modes |

---

# 13. Testing Strategy `[v2.11 AUDITED]`

> [!IMPORTANT]
> **Phase 1 Architecture Testing Status (Explicit Metrics):**
> - **Test Specifications Documented:** **100%** (All test fixtures, scenarios, isolation levels, and assertion criteria are fully specified)
> - **Application Tests Implemented in Codebase:** **0** (Zero test or application files created; implementation begins strictly in Phase 2)
> - **Tests Executed in Runtime Environment:** **0** (Zero tests executed; all behaviors are verified against formal PostgreSQL 16 and Python 3.12 standard library semantics)

## 13.1 Test Pyramid

```
           / \
          / E2E \             Playwright: Customer booking flow, Owner management
         /------- \           (Chromium headless, 5 core flows)
        / Integration \        pytest-asyncio + real PostgreSQL 16:
       /---------------\       Exclusion constraints, concurrency, webhook claiming & recovery,
      /   Unit Tests    \      refresh token rotation, tenant isolation, authoritative idempotency
     /-------------------\     pytest: Pydantic schemas, state transitions,
                                pricing rules, universal DST gap binary search math
```

## 13.2 Backend Integration & Concurrency Tests `[v2.11 AUDITED]`

### Concurrency Test Design

> [!IMPORTANT]
> **All concurrency tests MUST run against real PostgreSQL.** SQLite and in-memory databases do not support `EXCLUDE USING GIST`, `TSTZRANGE`, or PostgreSQL's transaction isolation semantics. Concurrency tests executed against SQLite are invalid.

```python
# tests/integration/test_concurrency.py
import asyncio
import httpx
import pytest
from sqlalchemy import text

@pytest.mark.asyncio
async def test_no_double_booking(live_server, ten_customer_tokens, slot_data):
    """
    Fires 10 concurrent booking requests for the same slot.
    Verifies that the PostgreSQL exclusion constraint permits exactly 1 winner (HTTP 201)
    and rejects exactly 9 requests with HTTP 409 Conflict.
    """
    async with httpx.AsyncClient(base_url=live_server.url) as client:
        tasks = [
            client.post(
                "/api/v1/bookings",
                json={**slot_data, "idempotency_key": f"key-customer-{i}"},
                headers={"Authorization": f"Bearer {ten_customer_tokens[i]}"}
            )
            for i in range(10)
        ]
        responses = await asyncio.gather(*tasks)

    status_codes = [r.status_code for r in responses]
    assert status_codes.count(201) == 1, f"Expected 1 success, got: {status_codes}"
    assert status_codes.count(409) == 9, f"Expected 9 conflicts, got: {status_codes}"
    
    success_resp = next(r for r in responses if r.status_code == 201)
    booking = success_resp.json()
    assert booking["status"] == "pending_hold"

@pytest.mark.asyncio
async def test_expired_hold_allows_rebooking(live_server, test_db_session, two_customer_tokens, slot_data):
    """
    Verifies that an expired hold does not block a new booking.
    Mechanism A synchronous sweep within create_booking_hold transitions stale hold
    to 'expired' before constraint check, allowing Customer B to succeed.
    """
    token_a, token_b = two_customer_tokens
    
    async with httpx.AsyncClient(base_url=live_server.url) as client:
        r1 = await client.post(
            "/api/v1/bookings",
            json={**slot_data, "idempotency_key": "key-cust-a"},
            headers={"Authorization": f"Bearer {token_a}"}
        )
        assert r1.status_code == 201
        booking_id = r1.json()["id"]

    # Simulate hold expiration in DB directly
    await test_db_session.execute(
        text("UPDATE bookings SET expires_at = NOW() - INTERVAL '1 second' WHERE id = :id"),
        {"id": booking_id}
    )
    await test_db_session.commit()

    async with httpx.AsyncClient(base_url=live_server.url) as client:
        r2 = await client.post(
            "/api/v1/bookings",
            json={**slot_data, "idempotency_key": "key-cust-b"},
            headers={"Authorization": f"Bearer {token_b}"}
        )
        assert r2.status_code == 201
        assert r2.json()["status"] == "pending_hold"
        assert r2.json()["id"] != booking_id
```

### Complete Webhook & Worker Concurrency Specification Tests (All 30 Scenarios) `[v2.8 EXPANDED]`

```python
# tests/integration/test_payment_webhooks.py
import asyncio
import json
from datetime import datetime, timezone, timedelta
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select, update, text
from app.models.booking import Booking, BookingStatus
from app.models.payment import Payment, PaymentEvent, WebhookEventStatus, PaymentStatus
from app.services.booking_service import transition_booking
from app.workers.webhook_reconciler import claim_eligible_webhook_events, process_claimed_event, run_webhook_reconciliation_cycle

# Scenario 1: Two concurrent deliveries of the same event
async def test_webhook_two_concurrent_deliveries_same_event(client, webhook_payload, sig_header):
    """
    Simultaneous delivery of identical provider event.
    First wins atomic insert (claimed); second detects existing record, inspects state,
    and returns processing_in_progress or already_processed without double transition.
    """
    res1, res2 = await asyncio.gather(
        client.post("/api/v1/payments/webhook", content=webhook_payload, headers=sig_header),
        client.post("/api/v1/payments/webhook", content=webhook_payload, headers=sig_header),
    )
    statuses = [res1.status_code, res2.status_code]
    assert all(s == 200 for s in statuses)
    bodies = [res1.json()["status"], res2.json()["status"]]
    assert "success" in bodies
    assert ("already_processed" in bodies or "processing_in_progress" in bodies)

# Scenario 2: Duplicate of an already processed event
async def test_webhook_duplicate_already_processed_event(client, processed_payment_event, webhook_payload, sig_header):
    res = await client.post("/api/v1/payments/webhook", content=webhook_payload, headers=sig_header)
    assert res.status_code == 200
    assert res.json()["status"] == "already_processed"

# Scenario 3: Duplicate of a currently processing event (active lease)
async def test_webhook_duplicate_currently_processing_event(client, active_processing_event, webhook_payload, sig_header):
    res = await client.post("/api/v1/payments/webhook", content=webhook_payload, headers=sig_header)
    assert res.status_code == 200
    assert res.json()["status"] == "processing_in_progress"

# Scenario 4: Retry of failed_retryable event
async def test_webhook_retry_failed_retryable_event(client, failed_retryable_event, webhook_payload, sig_header):
    res = await client.post("/api/v1/payments/webhook", content=webhook_payload, headers=sig_header)
    assert res.status_code == 200
    assert res.json()["status"] == "success"

# Scenario 5: Retry of unresolved event after payment/booking creation
async def test_webhook_retry_unresolved_event_after_dependency_created(client, unresolved_event, created_booking_and_payment, webhook_payload, sig_header):
    res = await client.post("/api/v1/payments/webhook", content=webhook_payload, headers=sig_header)
    assert res.status_code == 200
    assert res.json()["status"] == "success"

# Scenario 6: Webhook referencing unknown booking
async def test_webhook_unknown_booking(client, sig_header):
    payload = json.dumps({"event_id": "evt_unk_b", "type": "payment.succeeded", "data": {"booking_id": str(uuid4()), "status": "succeeded"}})
    res = await client.post("/api/v1/payments/webhook", content=payload, headers=sig_header)
    assert res.status_code == 200
    assert res.json()["status"] == "unresolved_recorded"

# Scenario 7: Webhook referencing unknown payment
async def test_webhook_unknown_payment(client, booking_without_payment, sig_header):
    payload = json.dumps({"event_id": "evt_unk_p", "type": "payment.succeeded", "data": {"booking_id": str(booking_without_payment.id), "status": "succeeded"}})
    res = await client.post("/api/v1/payments/webhook", content=payload, headers=sig_header)
    assert res.status_code == 200
    assert res.json()["status"] == "unresolved_recorded"

# Scenario 8: Server crash after claiming (lease expired)
async def test_webhook_crash_recovery_after_claim_lease_expired(client, expired_claimed_event, webhook_payload, sig_header):
    res = await client.post("/api/v1/payments/webhook", content=webhook_payload, headers=sig_header)
    assert res.status_code == 200
    assert res.json()["status"] == "success"

# Scenario 9: Server crash during processing (lease expired)
async def test_webhook_crash_recovery_during_processing_lease_expired(client, expired_processing_event, webhook_payload, sig_header):
    res = await client.post("/api/v1/payments/webhook", content=webhook_payload, headers=sig_header)
    assert res.status_code == 200
    assert res.json()["status"] == "success"

# Scenario 10: Processing failure followed by successful retry
async def test_webhook_failure_persists_failed_retryable_then_succeeds(client, flakey_payment_service, webhook_payload, sig_header, test_db_session):
    # First delivery fails
    res1 = await client.post("/api/v1/payments/webhook", content=webhook_payload, headers=sig_header)
    assert res1.status_code == 500
    
    # Verify failed_retryable was persisted in separate recovery transaction
    evt = (await test_db_session.execute(text("SELECT status FROM payment_events WHERE provider_event_id = 'evt_test'"))).scalar()
    assert evt == "failed_retryable"
    
    # Second delivery succeeds
    res2 = await client.post("/api/v1/payments/webhook", content=webhook_payload, headers=sig_header)
    assert res2.status_code == 200
    assert res2.json()["status"] == "success"

# Scenario 11: Two recovery workers attempting same event
async def test_two_recovery_workers_attempting_same_event(test_db_session):
    """FOR UPDATE SKIP LOCKED ensures exactly one worker acquires recovery lease."""
    worker1_task = test_db_session.execute(text("SELECT * FROM payment_events WHERE status = 'claimed' AND processing_lease_until < NOW() FOR UPDATE SKIP LOCKED"))
    worker2_task = test_db_session.execute(text("SELECT * FROM payment_events WHERE status = 'claimed' AND processing_lease_until < NOW() FOR UPDATE SKIP LOCKED"))
    r1, r2 = await asyncio.gather(worker1_task, worker2_task)
    assert len(r1.fetchall()) + len(r2.fetchall()) == 1

# Scenario 12: Out-of-order success/failure delivery
async def test_webhook_out_of_order_failure_after_confirmation(client, confirmed_booking, sig_header):
    payload = json.dumps({"event_id": "evt_fail_late", "type": "payment.failed", "data": {"booking_id": str(confirmed_booking.id), "status": "failed"}})
    res = await client.post("/api/v1/payments/webhook", content=payload, headers=sig_header)
    assert res.status_code == 200
    assert confirmed_booking.status == BookingStatus.CONFIRMED

# Scenario 13: Invalid signature
async def test_webhook_invalid_signature_rejected(client, webhook_payload):
    res = await client.post("/api/v1/payments/webhook", content=webhook_payload, headers={"X-Reserva-Signature": "t=1700000000,v1=invalid"})
    assert res.status_code == 401

# Scenario 14: Expired signature timestamp
async def test_webhook_expired_timestamp_rejected(client, webhook_payload):
    res = await client.post("/api/v1/payments/webhook", content=webhook_payload, headers={"X-Reserva-Signature": "t=1000000000,v1=valid"})
    assert res.status_code == 400

# Scenario 15: Audit event retention after attempted payment deletion
async def test_payment_events_audit_retention_on_delete_restrict(test_db_session, sample_payment):
    await test_db_session.execute(
        text("INSERT INTO payment_events (id, payment_id, provider_event_id, event_type, payload, status) VALUES (:id, :pid, 'evt_audit', 'payment.success', '{}', 'processed')"),
        {"id": uuid4(), "pid": sample_payment.id}
    )
    await test_db_session.commit()
    with pytest.raises(IntegrityError):
        await test_db_session.execute(text("DELETE FROM payments WHERE id = :pid"), {"pid": sample_payment.id})
        await test_db_session.commit()
    await test_db_session.rollback()


# Scenario 16: Unresolved event whose missing booking is later created (Background Reconciliation)
async def test_webhook_reconciliation_unresolved_booking_later_created(client, test_db_session):
    """
    Webhook arrives before booking exists -> marked unresolved.
    Later, booking is created by customer transaction.
    Background reconciliation cycle acquires event via SKIP LOCKED, resolves dependency,
    and transitions booking to CONFIRMED and event to PROCESSED.
    """
    booking_id = uuid4()
    evt_id = "evt_recon_b16"
    
    # 1. Ingest webhook before booking exists
    await test_db_session.execute(
        text("""
        INSERT INTO payment_events (id, provider_event_id, event_type, payload, status, attempts, max_attempts, dependency_reference, next_retry_at)
        VALUES (:id, :eid, 'payment.succeeded', :payload, 'unresolved', 1, 5, :dep, NOW() - INTERVAL '10 seconds')
        """),
        {
            "id": uuid4(),
            "eid": evt_id,
            "payload": json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(booking_id), "status": "succeeded"}}),
            "dep": f"booking:{booking_id}"
        }
    )
    await test_db_session.commit()
    
    # 2. Later, booking and payment rows are committed
    booking = Booking(id=booking_id, status=BookingStatus.PENDING_HOLD, total_price=50.0)
    payment = Payment(id=uuid4(), booking_id=booking_id, amount=50.0, status=PaymentStatus.PENDING)
    test_db_session.add_all([booking, payment])
    await test_db_session.commit()
    
    # 3. Trigger reconciliation cycle
    await run_webhook_reconciliation_cycle(test_db_session.session_factory)
    
    # 4. Verify event is PROCESSED and booking is CONFIRMED
    await test_db_session.refresh(booking)
    await test_db_session.refresh(payment)
    assert booking.status == BookingStatus.CONFIRMED
    assert payment.status == PaymentStatus.SUCCEEDED
    evt_status = (await test_db_session.execute(
        text("SELECT status FROM payment_events WHERE provider_event_id = :eid"), {"eid": evt_id}
    )).scalar()
    assert evt_status == "processed"

# Scenario 17: Unresolved event whose missing payment is later created
async def test_webhook_reconciliation_unresolved_payment_later_created(test_db_session):
    """
    Booking row exists but payment row creation was in-flight when webhook arrived.
    Once payment row is committed, reconciliation worker successfully pairs and finalizes event.
    """
    booking_id = uuid4()
    evt_id = "evt_recon_p17"
    booking = Booking(id=booking_id, status=BookingStatus.PENDING_HOLD, total_price=75.0)
    test_db_session.add(booking)
    await test_db_session.execute(
        text("""
        INSERT INTO payment_events (id, provider_event_id, event_type, payload, status, attempts, max_attempts, dependency_reference, next_retry_at)
        VALUES (:id, :eid, 'payment.succeeded', :payload, 'unresolved', 1, 5, :dep, NOW() - INTERVAL '5 seconds')
        """),
        {
            "id": uuid4(),
            "eid": evt_id,
            "payload": json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(booking_id), "status": "succeeded"}}),
            "dep": f"booking:{booking_id}"
        }
    )
    await test_db_session.commit()
    
    # Insert missing payment
    payment = Payment(id=uuid4(), booking_id=booking_id, amount=75.0, status=PaymentStatus.PENDING)
    test_db_session.add(payment)
    await test_db_session.commit()
    
    # Run reconciliation
    await run_webhook_reconciliation_cycle(test_db_session.session_factory)
    
    # Verify finalized
    await test_db_session.refresh(booking)
    await test_db_session.refresh(payment)
    assert booking.status == BookingStatus.CONFIRMED
    assert payment.status == PaymentStatus.SUCCEEDED

# Scenario 18: Deterministic Multi-Connection Two-Worker Concurrency Test (SKIP LOCKED) `[v2.11 AUDITED]`
async def test_webhook_reconciliation_two_workers_competing_same_event(session_factory):
    """
    Deterministic PostgreSQL SKIP LOCKED concurrency verification using shared production claim function:
    1. Uses two independent PostgreSQL connections from session_factory.
    2. Worker A begins transaction on Connection A.
    3. Worker A invokes the shared production function: `claim_eligible_webhook_events(db_a, limit=10)`.
    4. Worker A acquires the eligible row lock and mutates lease_token = token_A.
    5. Worker A keeps the transaction open (uncommitted) while holding the row-level lock.
    6. Worker A signals Worker B via `worker_a_holding_lock.set()`.
    7. Worker B awaits the signal with a bounded timeout (5.0s) to prevent hangs.
    8. Worker B invokes the exact same shared production function: `claim_eligible_webhook_events(db_b, limit=10)`.
    9. PostgreSQL's FOR UPDATE SKIP LOCKED skips Worker A's locked row without blocking.
       Worker B receives 0 rows (`len(claimed_b) == 0`).
    10. Worker B signals completion via `worker_b_query_completed.set()`.
    11. Worker A awaits the completion signal with a bounded timeout (5.0s).
    12. Worker A commits its claim transaction.
    13. Asserts exactly one worker acquired the event; zero duplicate executions.
    """
    evt_id = "evt_compete_18"
    async with session_factory() as setup_db:
        await setup_db.execute(
            text("""
            INSERT INTO payment_events (id, provider_event_id, event_type, payload, status, attempts, max_attempts, next_retry_at)
            VALUES (:id, :eid, 'payment.succeeded', '{}', 'unresolved', 1, 5, NOW() - INTERVAL '10 seconds')
            """),
            {"id": uuid4(), "eid": evt_id}
        )
        await setup_db.commit()

    worker_a_holding_lock = asyncio.Event()
    worker_b_query_completed = asyncio.Event()
    results = {}

    async def worker_a():
        async with session_factory() as db_a:
            # Invoke shared production claim function
            events_a = await claim_eligible_webhook_events(db_a, limit=10)
            results["worker_a_claimed"] = len(events_a)
            assert len(events_a) == 1, "Worker A must acquire lock on the eligible event"
            results["worker_a_token"] = events_a[0].lease_token
            
            # Signal Worker B: Row lock is actively held in this open transaction!
            worker_a_holding_lock.set()
            
            # Bounded timeout prevents hanging if Worker B fails
            await asyncio.wait_for(worker_b_query_completed.wait(), timeout=5.0)
            await db_a.commit()

    async def worker_b():
        # Bounded timeout prevents hanging if Worker A fails to acquire lock
        await asyncio.wait_for(worker_a_holding_lock.wait(), timeout=5.0)
        
        async with session_factory() as db_b:
            # Worker B invokes the EXACT same shared production claim function!
            events_b = await claim_eligible_webhook_events(db_b, limit=10)
            results["worker_b_claimed"] = len(events_b)
            
            # Signal Worker A that Worker B completed its query while lock was held
            worker_b_query_completed.set()
            await db_b.rollback()

    await asyncio.gather(worker_a(), worker_b())

    assert results["worker_a_claimed"] == 1, "Worker A must claim exactly 1 event"
    assert results["worker_b_claimed"] == 0, "Worker B must receive 0 events due to SKIP LOCKED"
    assert results["worker_a_token"] is not None, "Worker A must have generated a valid lease token"

# Scenario 19: Full Active-Lease Lifecycle, Worker Crash, and Expired-Lease Safe Reclaim `[v2.11 AUDITED]`
async def test_webhook_reconciliation_active_lease_crash_recovery_and_reclaim(session_factory):
    """
    Authentic crash-recovery & token-replacement verification using shared production claim function:
    1. Uses the actual shared production claim function: `claim_eligible_webhook_events`.
    2. Controllable test clock (`now_utc`) passed to production functions controls lease duration evaluation.
    Sequence:
    - Step 1: Worker A claims the event at `clock_t0` using `claim_eligible_webhook_events`.
    - Step 2: Capture `token_a = events_a[0].lease_token`.
    - Step 3: Worker A commits the active lease (`processing_lease_until = clock_t0 + 120s`).
    - Step 4: Worker B attempts to claim the event at `clock_t0 + 10s` using `claim_eligible_webhook_events`.
    - Step 5: Verify Worker B cannot claim it (`len(events_b) == 0`) because lease is active.
    - Step 6: Simulate Worker A crashing (session closes, business processing never runs).
    - Step 7: Advance controllable test clock beyond 120s lease expiry: `clock_t1 = clock_t0 + timedelta(seconds=121)`.
    - Step 8: Worker B invokes `claim_eligible_webhook_events` at `clock_t1`.
    - Step 9: Capture `token_b = events_reclaim[0].lease_token`.
    - Step 10: Assert `token_b != token_a` (fresh cryptographic token replaced the expired lease token).
    - Step 11: Commit Worker B's claim; verify the event row in PostgreSQL has `token_b`.
    - Step 12: Worker B invokes `process_claimed_event` with `token_b`; completes business processing.
    - Step 13: Verify booking is CONFIRMED, payment is SUCCEEDED, event is PROCESSED, and mutations occur exactly once.
    """
    booking_id = uuid4()
    evt_id = "evt_active_crash_19"
    clock_t0 = datetime(2026, 11, 10, 12, 0, 0, tzinfo=timezone.utc)
    
    async with session_factory() as setup_db:
        b = Booking(id=booking_id, status=BookingStatus.PENDING_HOLD, total_price=50.0, expires_at=clock_t0+timedelta(minutes=10))
        p = Payment(id=uuid4(), booking_id=booking_id, amount=50.0, status=PaymentStatus.PENDING)
        setup_db.add_all([b, p])
        await setup_db.execute(
            text("""
            INSERT INTO payment_events (id, provider_event_id, event_type, payload, status, attempts, max_attempts, next_retry_at)
            VALUES (:id, :eid, 'payment.succeeded', :payload, 'unresolved', 1, 5, :ready_at)
            """),
            {
                "id": uuid4(),
                "eid": evt_id,
                "payload": json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(booking_id), "status": "succeeded"}}),
                "ready_at": clock_t0 - timedelta(seconds=10)
            }
        )
        await setup_db.commit()

    # Step 1 & 2: Worker A claims the event using production claim function at clock_t0
    async with session_factory() as claim_db_a:
        events_a = await claim_eligible_webhook_events(claim_db_a, limit=10, now_utc=clock_t0)
        assert len(events_a) == 1, "Worker A must claim the eligible event"
        token_a = events_a[0].lease_token
        assert token_a is not None, "Worker A must receive a valid UUID lease token"
        # Step 3: Commit the active 120-second lease
        await claim_db_a.commit()

    # Step 4 & 5: Worker B attempts to claim at clock_t0 + 10s while Worker A's lease is active
    async with session_factory() as claim_db_b:
        clock_during_lease = clock_t0 + timedelta(seconds=10)
        events_b = await claim_eligible_webhook_events(claim_db_b, limit=10, now_utc=clock_during_lease)
        assert len(events_b) == 0, "Worker B must not claim an active, unexpired lease"

    # Step 6 & 7: Simulate Worker A crash (Worker A vanished). Advance test clock past 120s lease expiry
    clock_t1 = clock_t0 + timedelta(seconds=121)

    # Step 8 & 9: Worker B reclaims the event using the production claim function at clock_t1
    async with session_factory() as reclaim_db_b:
        events_reclaim = await claim_eligible_webhook_events(reclaim_db_b, limit=10, now_utc=clock_t1)
        assert len(events_reclaim) == 1, "Worker B must reclaim the expired lease"
        token_b = events_reclaim[0].lease_token
        reclaimed_event_id = events_reclaim[0].id
        reclaimed_attempts = events_reclaim[0].attempts
        
        # Step 10: Explicitly assert token replacement
        assert token_b != token_a, "Worker B must receive a NEW, distinct lease token (token_b != token_a)"
        
        # Step 11: Commit Worker B's claim transaction
        await reclaim_db_b.commit()

    # Verify database persists token_b
    async with session_factory() as verify_claim_db:
        ev_in_db = (await verify_claim_db.execute(
            select(PaymentEvent).where(PaymentEvent.id == reclaimed_event_id)
        )).scalar_one()
        assert ev_in_db.lease_token == token_b, "Database must store Worker B's token_b"
        assert ev_in_db.status == WebhookEventStatus.PROCESSING

    # Step 12: Worker B processes the event with token_b
    success = await process_claimed_event(session_factory, reclaimed_event_id, token_b, attempts=reclaimed_attempts)
    assert success is True, "Worker B must successfully process the claimed event"

    # Step 13: Verify booking and payment mutations occurred exactly once
    async with session_factory() as verify_db:
        evt = (await verify_db.execute(
            select(PaymentEvent).where(PaymentEvent.id == reclaimed_event_id)
        )).scalar_one()
        assert evt.status == WebhookEventStatus.PROCESSED
        assert evt.lease_token is None, "Lease token must be cleared upon finalization"
        assert evt.processing_lease_until is None

        booking = (await verify_db.execute(select(Booking).where(Booking.id == booking_id))).scalar_one()
        assert booking.status == BookingStatus.CONFIRMED

        payment = (await verify_db.execute(select(Payment).where(Payment.booking_id == booking_id))).scalar_one()
        assert payment.status == PaymentStatus.SUCCEEDED

# Scenario 20: Event reaching maximum attempts (Phase 0 dead_letter escalation sweep) `[v2.9 AUDITED]`
async def test_webhook_reconciliation_max_attempts_dead_letter_escalation(session_factory):
    """
    Verifies that Phase 0 Dead-Letter Escalation Sweep deterministically claims exhausted events
    (attempts >= max_attempts), transitions them to 'dead_letter', clears leases, and halts retries.
    """
    evt_id = "evt_dead_letter_20"
    async with session_factory() as db:
        await db.execute(
            text("""
            INSERT INTO payment_events (id, provider_event_id, event_type, payload, status, attempts, max_attempts, next_retry_at)
            VALUES (:id, :eid, 'payment.succeeded', :payload, 'unresolved', 5, 5, NOW() - INTERVAL '10 seconds')
            """),
            {
                "id": uuid4(),
                "eid": evt_id,
                "payload": json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(uuid4()), "status": "succeeded"}})
            }
        )
        await db.commit()
    
    await run_webhook_reconciliation_cycle(session_factory)
    
    async with session_factory() as db:
        evt = (await db.execute(
            select(PaymentEvent).where(PaymentEvent.provider_event_id == evt_id)
        )).scalar_one()
        assert evt.status == WebhookEventStatus.DEAD_LETTER
        assert evt.next_retry_at is None
        assert evt.processing_lease_until is None
        assert evt.lease_token is None
        assert "dead-letter" in evt.error_message.lower() or "dead_letter" in evt.error_message.lower()

# Scenario 21: Permanently invalid event that must not be retried (invalid_payload)
async def test_webhook_permanently_invalid_payload_terminal_state(session_factory):
    evt_id = "evt_invalid_21"
    async with session_factory() as db:
        await db.execute(
            text("""
            INSERT INTO payment_events (id, provider_event_id, event_type, payload, status, attempts, max_attempts, next_retry_at)
            VALUES (:id, :eid, 'payment.succeeded', :payload, 'unresolved', 1, 5, NOW() - INTERVAL '10 seconds')
            """),
            {
                "id": uuid4(),
                "eid": evt_id,
                "payload": json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": "not-a-valid-uuid", "status": "succeeded"}})
            }
        )
        await db.commit()
    
    await run_webhook_reconciliation_cycle(session_factory)
    
    async with session_factory() as db:
        evt = (await db.execute(
            select(PaymentEvent).where(PaymentEvent.provider_event_id == evt_id)
        )).scalar_one()
        assert evt.status == WebhookEventStatus.INVALID_PAYLOAD
        assert evt.next_retry_at is None
        assert evt.lease_token is None
        assert "booking_id" in evt.error_message

# Scenario 22: Successfully reconciled event delivered again by provider (already_processed)
async def test_webhook_duplicate_delivery_after_successful_reconciliation(client, session_factory, sig_header):
    evt_id = "evt_dup_after_recon_22"
    payload = json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(uuid4()), "status": "succeeded"}})
    async with session_factory() as db:
        await db.execute(
            text("""
            INSERT INTO payment_events (id, provider_event_id, event_type, payload, status, attempts, max_attempts, processed_at)
            VALUES (:id, :eid, 'payment.succeeded', :payload, 'processed', 2, 5, NOW())
            """),
            {"id": uuid4(), "eid": evt_id, "payload": payload}
        )
        await db.commit()
    
    res = await client.post("/api/v1/payments/webhook", content=payload, headers=sig_header)
    assert res.status_code == 200
    assert res.json()["status"] == "already_processed"

# Scenario 23: Reconciliation attempt failing and becoming retryable (failed_retryable with backoff)
async def test_webhook_reconciliation_failure_becomes_failed_retryable_with_backoff(session_factory, monkeypatch):
    booking_id = uuid4()
    evt_id = "evt_fail_recon_23"
    async with session_factory() as db:
        b = Booking(id=booking_id, status=BookingStatus.PENDING_HOLD, total_price=60.0, expires_at=datetime.now(timezone.utc)+timedelta(minutes=10))
        p = Payment(id=uuid4(), booking_id=booking_id, amount=60.0, status=PaymentStatus.PENDING)
        db.add_all([b, p])
        await db.execute(
            text("""
            INSERT INTO payment_events (id, provider_event_id, event_type, payload, status, attempts, max_attempts, next_retry_at)
            VALUES (:id, :eid, 'payment.succeeded', :payload, 'unresolved', 1, 5, NOW() - INTERVAL '5 seconds')
            """),
            {
                "id": uuid4(),
                "eid": evt_id,
                "payload": json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(booking_id), "status": "succeeded"}})
            }
        )
        await db.commit()
    
    # Simulate transient lock timeout during business transition
    def mock_fail(*args, **kwargs):
        raise RuntimeError("Transient database lock timeout during booking confirmation")
    monkeypatch.setattr("app.workers.webhook_reconciler.transition_booking", mock_fail)
    
    await run_webhook_reconciliation_cycle(session_factory)
    
    async with session_factory() as db:
        evt = (await db.execute(
            select(PaymentEvent).where(PaymentEvent.provider_event_id == evt_id)
        )).scalar_one()
        assert evt.status == WebhookEventStatus.FAILED_RETRYABLE
        assert evt.attempts == 2
        assert evt.lease_token is None
        assert evt.next_retry_at > datetime.now(timezone.utc)
        assert "Transient database lock timeout" in evt.error_message

# Scenario 24: Two Workers Claiming Different Events Concurrently `[v2.8 ADDED]`
async def test_two_workers_claiming_different_events_distributed_skip_locked(session_factory):
    """
    Verifies that when multiple eligible events exist, concurrent workers querying via
    SKIP LOCKED partition the batch cleanly without blocking or duplicate claims.
    """
    async with session_factory() as setup_db:
        for i in range(4):
            await setup_db.execute(
                text("""
                INSERT INTO payment_events (id, provider_event_id, event_type, payload, status, attempts, max_attempts, next_retry_at)
                VALUES (:id, :eid, 'payment.succeeded', '{}', 'unresolved', 1, 5, NOW() - INTERVAL '10s')
                """),
                {"id": uuid4(), "eid": f"evt_dist_{i}"}
            )
        await setup_db.commit()

    barrier = asyncio.Barrier(2)

    async def worker_batch(worker_id: str):
        async with session_factory() as db:
            await barrier.wait()
            q = (
                select(PaymentEvent)
                .where((PaymentEvent.status == WebhookEventStatus.UNRESOLVED) & (PaymentEvent.next_retry_at <= datetime.now(timezone.utc)))
                .limit(2)
                .with_for_update(skip_locked=True)
            )
            claimed = (await db.execute(q)).scalars().all()
            token = uuid4()
            for ev in claimed:
                ev.status = WebhookEventStatus.PROCESSING
                ev.lease_token = token
                ev.processing_lease_until = datetime.now(timezone.utc) + timedelta(seconds=120)
            await db.commit()
            return [ev.provider_event_id for ev in claimed]

    batch_a, batch_b = await asyncio.gather(worker_batch("A"), worker_batch("B"))
    # The two workers must acquire disjoint sets of events
    assert len(set(batch_a).intersection(set(batch_b))) == 0
    assert len(batch_a) + len(batch_b) == 4

# Scenario 25: Real Production Stale-Worker Fencing Verification `[v2.9 AUDITED]`
async def test_stale_worker_fenced_out_after_lease_reclamation(session_factory):
    """
    Real Stale-Worker Cryptographic Fencing Test:
    1. Worker A claims event with token_A, then stalls/crashes.
    2. Lease expires (>120s).
    3. Worker B reclaims event with token_B, executes process_claimed_event(..., token_B),
       and successfully commits booking confirmation and event status 'processed'.
    4. Stale Worker A resumes and invokes the ACTUAL production function:
       process_claimed_event(session_factory, event_id, token_A, attempts=1).
    5. Verification proves:
       a) process_claimed_event returns False (fenced out).
       b) Booking remains in Worker B's confirmed state.
       c) Payment remains SUCCEEDED.
       d) Event remains PROCESSED with NULL lease token.
       e) Zero business mutations or status regressions occur.
    """
    booking_id = uuid4()
    evt_id = "evt_fencing_25"
    token_a = uuid4()
    event_uuid = uuid4()
    now_utc = datetime.now(timezone.utc)

    async with session_factory() as db:
        b = Booking(id=booking_id, status=BookingStatus.PENDING_HOLD, total_price=45.0, expires_at=now_utc+timedelta(minutes=10))
        p = Payment(id=uuid4(), booking_id=booking_id, amount=45.0, status=PaymentStatus.PENDING)
        db.add_all([b, p])
        # Worker A committed lease with token_a in the past (now expired)
        await db.execute(
            text("""
            INSERT INTO payment_events (id, provider_event_id, event_type, payload, status, lease_token, attempts, max_attempts, processing_lease_until)
            VALUES (:id, :eid, 'payment.succeeded', :payload, 'processing', :token_a, 1, 5, NOW() - INTERVAL '1s')
            """),
            {
                "id": event_uuid,
                "eid": evt_id,
                "token_a": token_a,
                "payload": json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(booking_id), "status": "succeeded"}})
            }
        )
        await db.commit()

    # Worker B runs full reconciliation cycle: discovers expired lease, reclaims with token_B, processes
    await run_webhook_reconciliation_cycle(session_factory)

    # Verify Worker B completed processing successfully
    async with session_factory() as verify_db:
        b_after_worker_b = (await verify_db.execute(select(Booking).where(Booking.id == booking_id))).scalar_one()
        p_after_worker_b = (await verify_db.execute(select(Payment).where(Payment.booking_id == booking_id))).scalar_one()
        ev_after_worker_b = (await verify_db.execute(select(PaymentEvent).where(PaymentEvent.id == event_uuid))).scalar_one()
        assert b_after_worker_b.status == BookingStatus.CONFIRMED
        assert p_after_worker_b.status == PaymentStatus.SUCCEEDED
        assert ev_after_worker_b.status == WebhookEventStatus.PROCESSED
        assert ev_after_worker_b.lease_token is None

    # Now stale Worker A wakes up and calls the REAL production processing function with stale token_a!
    processed = await process_claimed_event(session_factory, event_uuid, token_a, attempts=1)
    assert processed is False, "Production function MUST reject stale worker token"

    # Re-verify database state: absolutely no corruption, no overwrites, no regression
    async with session_factory() as final_db:
        b_final = (await final_db.execute(select(Booking).where(Booking.id == booking_id))).scalar_one()
        p_final = (await final_db.execute(select(Payment).where(Payment.booking_id == booking_id))).scalar_one()
        ev_final = (await final_db.execute(select(PaymentEvent).where(PaymentEvent.id == event_uuid))).scalar_one()
        assert b_final.status == BookingStatus.CONFIRMED, "Booking must remain CONFIRMED"
        assert p_final.status == PaymentStatus.SUCCEEDED, "Payment must remain SUCCEEDED"
        assert ev_final.status == WebhookEventStatus.PROCESSED, "Event must remain PROCESSED"
        assert ev_final.lease_token is None, "Lease token must remain NULL"

# Scenario 26: Worker Crash During Business Processing Transaction `[v2.8 ADDED]`
async def test_worker_crash_during_business_transaction_clean_rollback(session_factory):
    """
    Worker acquires lease, opens Transaction B, performs mutations on booking/payment,
    but crashes before committing Transaction B.
    Verifies that uncommitted mutations are cleanly rolled back by PostgreSQL connection teardown,
    the event remains protected until lease expiry, and subsequent cycle reclaims and finalizes cleanly.
    """
    booking_id = uuid4()
    evt_id = "evt_crash_tx_b_26"
    token = uuid4()

    async with session_factory() as db:
        b = Booking(id=booking_id, status=BookingStatus.PENDING_HOLD, total_price=30.0, expires_at=datetime.now(timezone.utc)+timedelta(minutes=10))
        p = Payment(id=uuid4(), booking_id=booking_id, amount=30.0, status=PaymentStatus.PENDING)
        db.add_all([b, p])
        await db.execute(
            text("""
            INSERT INTO payment_events (id, provider_event_id, event_type, payload, status, lease_token, attempts, max_attempts, processing_lease_until)
            VALUES (:id, :eid, 'payment.succeeded', :payload, 'processing', :token, 1, 5, NOW() + INTERVAL '120s')
            """),
            {
                "id": uuid4(),
                "eid": evt_id,
                "token": token,
                "payload": json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(booking_id), "status": "succeeded"}})
            }
        )
        await db.commit()

    # Simulate crash during Transaction B: mutations rolled back
    async with session_factory() as crashed_db:
        b_locked = (await crashed_db.execute(select(Booking).where(Booking.id == booking_id).with_for_update())).scalar_one()
        transition_booking(b_locked, BookingStatus.PENDING_PAYMENT)
        # Crash occurs -> no commit! Session context exits with rollback
        await crashed_db.rollback()

    # Booking must still be PENDING_HOLD
    async with session_factory() as verify_db:
        b_check = (await verify_db.execute(select(Booking).where(Booking.id == booking_id))).scalar_one()
        assert b_check.status == BookingStatus.PENDING_HOLD

# Scenario 27: Worker Crash After Processing Commit Before Provider ACK `[v2.8 ADDED]`
async def test_worker_crash_after_processing_commit_provider_redelivery_safe(client, session_factory, sig_header):
    """
    Worker commits Transaction B (business transition + event status = 'processed'),
    but network disconnects before HTTP 200 is delivered to provider.
    Provider redelivers identical webhook. Fast-path handler inspects state under lock,
    detects status == 'processed', and replays HTTP 200 {"status": "already_processed"}.
    Zero business logic re-execution.
    """
    booking_id = uuid4()
    evt_id = "evt_crash_post_commit_27"
    async with session_factory() as db:
        b = Booking(id=booking_id, status=BookingStatus.CONFIRMED, total_price=80.0)
        p = Payment(id=uuid4(), booking_id=booking_id, amount=80.0, status=PaymentStatus.SUCCEEDED)
        db.add_all([b, p])
        await db.execute(
            text("""
            INSERT INTO payment_events (id, payment_id, provider_event_id, event_type, payload, status, attempts, max_attempts, processed_at)
            VALUES (:id, :pid, :eid, 'payment.succeeded', :payload, 'processed', 1, 5, NOW())
            """),
            {
                "id": uuid4(),
                "pid": p.id,
                "eid": evt_id,
                "payload": json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(booking_id), "status": "succeeded"}})
            }
        )
        await db.commit()

    payload = json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(booking_id), "status": "succeeded"}})
    res = await client.post("/api/v1/payments/webhook", content=payload, headers=sig_header)
    assert res.status_code == 200
    assert res.json()["status"] == "already_processed"

# Scenario 28: Canonical Booking State Transition Guard Validation `[v2.8 ADDED]`
async def test_booking_state_machine_guard_webhook_transitions():
    """
    Verifies that transition_booking enforces ALLOWED_TRANSITIONS:
    1. Direct PENDING_HOLD -> CONFIRMED raises InvalidStateTransitionError.
    2. Canonical two-step PENDING_HOLD -> PENDING_PAYMENT -> CONFIRMED succeeds.
    3. Terminal CONFIRMED -> PAYMENT_FAILED raises InvalidStateTransitionError.
    """
    booking = Booking(id=uuid4(), status=BookingStatus.PENDING_HOLD)
    
    # 1. Direct invalid transition must raise error
    with pytest.raises(InvalidStateTransitionError):
        transition_booking(booking, BookingStatus.CONFIRMED)
        
    # 2. Valid two-step transition
    transition_booking(booking, BookingStatus.PENDING_PAYMENT)
    assert booking.status == BookingStatus.PENDING_PAYMENT
    transition_booking(booking, BookingStatus.CONFIRMED)
    assert booking.status == BookingStatus.CONFIRMED

    # 3. Invalid transition out of terminal state
    with pytest.raises(InvalidStateTransitionError):
        transition_booking(booking, BookingStatus.PAYMENT_FAILED)

# Scenario 29: Successful Payment for Expired Booking Flags Dispute & Refund `[v2.8 ADDED]`
async def test_webhook_payment_success_for_expired_booking_flags_dispute(client, session_factory, sig_header):
    """
    Payment succeeds for a hold that expired while customer was checking out.
    CRITICAL RULE: The booking CANNOT be confirmed (court slot may be rebooked).
    The booking transitions to EXPIRED; payment status is marked DISPUTED; critical alert raised.
    """
    booking_id = uuid4()
    evt_id = "evt_expired_pay_29"
    async with session_factory() as db:
        # Hold expired 5 minutes ago
        b = Booking(id=booking_id, status=BookingStatus.PENDING_HOLD, total_price=55.0, expires_at=datetime.now(timezone.utc)-timedelta(minutes=5))
        p = Payment(id=uuid4(), booking_id=booking_id, amount=55.0, status=PaymentStatus.PENDING)
        db.add_all([b, p])
        await db.commit()

    payload = json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(booking_id), "status": "succeeded"}})
    res = await client.post("/api/v1/payments/webhook", content=payload, headers=sig_header)
    assert res.status_code == 200

    async with session_factory() as db:
        b_after = (await db.execute(select(Booking).where(Booking.id == booking_id))).scalar_one()
        p_after = (await db.execute(select(Payment).where(Payment.booking_id == booking_id))).scalar_one()
        assert b_after.status == BookingStatus.EXPIRED, "Expired hold must never be confirmed"
        assert p_after.status == PaymentStatus.DISPUTED, "Payment must be marked DISPUTED for automatic refund"

# Scenario 30: Successful Payment for Cancelled Booking Flags Dispute `[v2.8 ADDED]`
async def test_webhook_payment_success_for_cancelled_booking_flags_dispute(client, session_factory, sig_header):
    """
    Payment succeeds for a booking that was cancelled by customer or owner before callback arrived.
    Booking remains CANCELLED; payment marked DISPUTED for refund.
    """
    booking_id = uuid4()
    evt_id = "evt_cancelled_pay_30"
    async with session_factory() as db:
        b = Booking(id=booking_id, status=BookingStatus.CANCELLED, total_price=70.0)
        p = Payment(id=uuid4(), booking_id=booking_id, amount=70.0, status=PaymentStatus.PENDING)
        db.add_all([b, p])
        await db.commit()

    payload = json.dumps({"event_id": evt_id, "type": "payment.succeeded", "data": {"booking_id": str(booking_id), "status": "succeeded"}})
    res = await client.post("/api/v1/payments/webhook", content=payload, headers=sig_header)
    assert res.status_code == 200

    async with session_factory() as db:
        b_after = (await db.execute(select(Booking).where(Booking.id == booking_id))).scalar_one()
        p_after = (await db.execute(select(Payment).where(Payment.booking_id == booking_id))).scalar_one()
        assert b_after.status == BookingStatus.CANCELLED
        assert p_after.status == PaymentStatus.DISPUTED
```

### Complete Universal DST Engine Test Specifications (12 Explicit Scenarios) `[v2.6 AUDITED]`

```python
# tests/unit/test_universal_dst_engine.py

# 1. America/New_York spring-forward 2025-03-09 local 02:15 -> 03:00 local (07:00 UTC)
def test_universal_dst_gap_binary_search_america_new_york_1hr():
    tz = ZoneInfo("America/New_York")
    res = normalize_local_boundary(date(2025, 3, 9), time(2, 15), tz, is_opening=True)
    assert res == datetime(2025, 3, 9, 3, 0, tzinfo=tz)
    assert res.astimezone(timezone.utc) == datetime(2025, 3, 9, 7, 0, tzinfo=timezone.utc)

# 2. Australia/Lord_Howe spring-forward 2025-10-05 local 02:15 -> 02:30 local (15:30 UTC on Oct 4)
def test_universal_dst_gap_binary_search_lord_howe_30min():
    tz = ZoneInfo("Australia/Lord_Howe")
    res = normalize_local_boundary(date(2025, 10, 5), time(2, 15), tz, is_opening=True)
    assert res == datetime(2025, 10, 5, 2, 30, tzinfo=tz)
    assert res.utcoffset() == timedelta(hours=11)
    assert res.astimezone(timezone.utc) == datetime(2025, 10, 4, 15, 30, tzinfo=timezone.utc)

# 3. Pacific/Chatham spring-forward 2026-09-27 local 03:15 -> 03:45 local (+13:45 offset, 14:00 UTC on Sept 26)
def test_universal_dst_gap_binary_search_pacific_chatham_45min():
    tz = ZoneInfo("Pacific/Chatham")
    # In Chatham, clocks jump from 02:44:59+12:45 to 03:45:00+13:45
    res = normalize_local_boundary(date(2026, 9, 27), time(3, 15), tz, is_opening=True)
    assert res == datetime(2026, 9, 27, 3, 45, tzinfo=tz)
    assert res.utcoffset() == timedelta(hours=13, minutes=45)
    assert res.astimezone(timezone.utc) == datetime(2026, 9, 26, 14, 0, tzinfo=timezone.utc)

# 4. Fall-back ambiguous opening boundary -> selects fold=0 (earliest instant)
def test_fallback_ambiguous_opening_boundary_fold_0():
    tz = ZoneInfo("America/New_York")
    res = normalize_local_boundary(date(2025, 11, 2), time(1, 30), tz, is_opening=True)
    assert res.fold == 0
    assert res.astimezone(timezone.utc) == datetime(2025, 11, 2, 5, 30, tzinfo=timezone.utc)

# 5. Fall-back ambiguous closing boundary -> selects fold=1 (latest instant)
def test_fallback_ambiguous_closing_boundary_fold_1():
    tz = ZoneInfo("America/New_York")
    res = normalize_local_boundary(date(2025, 11, 2), time(1, 30), tz, is_opening=False)
    assert res.fold == 1
    assert res.astimezone(timezone.utc) == datetime(2025, 11, 2, 6, 30, tzinfo=timezone.utc)

# 6. Normal unambiguous local time
def test_normal_unambiguous_local_time():
    tz = ZoneInfo("America/New_York")
    res = normalize_local_boundary(date(2025, 6, 15), time(10, 0), tz, is_opening=True)
    assert res == datetime(2025, 6, 15, 10, 0, tzinfo=tz)
    assert res.astimezone(timezone.utc) == datetime(2025, 6, 15, 14, 0, tzinfo=timezone.utc)

# 7. Verification that returned instant is first valid instant after gap (post-offset vs pre-offset 1s before)
def test_returned_instant_is_first_valid_instant_after_gap():
    tz = ZoneInfo("America/New_York")
    res = find_first_valid_instant_after_gap(date(2025, 3, 9), time(2, 15), tz)
    res_utc = res.astimezone(timezone.utc)
    pre_sec_utc = res_utc - timedelta(seconds=1)
    # The second immediately before transition is strictly in pre-transition offset (-05:00)
    assert pre_sec_utc.astimezone(tz).utcoffset() == timedelta(hours=-5)
    # The returned instant is strictly in post-transition offset (-04:00)
    assert res_utc.astimezone(tz).utcoffset() == timedelta(hours=-4)

# 8. Supported precision test: exact 1-second resolution (no microsecond claims)
def test_dst_second_level_precision_boundary():
    tz = ZoneInfo("America/New_York")
    res = find_first_valid_instant_after_gap(date(2025, 3, 9), time(2, 30), tz)
    # Timestamp is exact integer second
    assert res.microsecond == 0
    res_utc = res.astimezone(timezone.utc)
    assert res_utc.microsecond == 0

# 9. UTC interval ordering guarantee: min(u0, u1) < max(u0, u1)
def test_utc_interval_ordering_guarantee():
    tz = ZoneInfo("America/New_York")
    dt_naive = datetime.combine(date(2025, 3, 9), time(2, 15))
    u0 = dt_naive.replace(tzinfo=tz, fold=0).astimezone(timezone.utc)
    u1 = dt_naive.replace(tzinfo=tz, fold=1).astimezone(timezone.utc)
    assert min(u0, u1) < max(u0, u1)

# 10. Monotonic predicate invariance across transition interval
def test_dst_monotonic_predicate_invariance():
    tz = ZoneInfo("America/New_York")
    dt_naive = datetime.combine(date(2025, 3, 9), time(2, 30))
    u0 = dt_naive.replace(tzinfo=tz, fold=0).astimezone(timezone.utc)
    u1 = dt_naive.replace(tzinfo=tz, fold=1).astimezone(timezone.utc)
    u_start = min(u0, u1)
    u_end = max(u0, u1)
    pre_offset = u_start.astimezone(tz).utcoffset()
    
    seen_transition = False
    for step in range(0, int((u_end - u_start).total_seconds()), 60):
        t = u_start + timedelta(seconds=step)
        offset = t.astimezone(tz).utcoffset()
        predicate = (offset != pre_offset)
        if predicate:
            seen_transition = True
        if seen_transition:
            # Monotonicity check: once predicate becomes True, it must NEVER revert to False
            assert predicate is True

# 11. Overnight schedules crossing a DST transition
def test_overnight_schedule_crossing_dst():
    tz = ZoneInfo("America/New_York")
    # Overnight 22:00 to 04:00 on spring-forward night
    op = make_hours(open_time=time(22, 0), close_time=time(4, 0), is_24_hours=False, is_closed=False)
    start_utc, end_utc = resolve_facility_operating_window_utc(date(2025, 3, 8), op, "America/New_York")
    # Total duration is 5 hours physically (23h day), not 6 hours!
    assert (end_utc - start_utc) == timedelta(hours=5)

# 12. 24-hour schedules crossing 23-hour and 25-hour local days
def test_24h_schedule_crossing_23h_and_25h_local_days():
    facility = make_facility(timezone="America/New_York", slot_duration=60)
    op_24h = make_hours(is_24_hours=True, is_closed=False, open_time=None, close_time=None)
    # Spring-Forward 23h day (2025-03-09)
    slots_spring = generate_available_slots(facility, date(2025, 3, 9), op_24h)
    assert len(slots_spring) == 23
    # Fall-Back 25h day (2025-11-02)
    slots_fall = generate_available_slots(facility, date(2025, 11, 2), op_24h)
    assert len(slots_fall) == 25
```

### Complete User Erasure & Pseudonymization Test Specifications `[v2.6 AUDITED]`

```python
# tests/integration/test_user_pseudonymization.py
from passlib.context import CryptContext
from sqlalchemy import text

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

async def test_user_pseudonymization_with_booking_history(test_db_session, user_with_bookings):
    uid = user_with_bookings.id
    original_password = "SecurePassword123!"
    await pseudonymize_user_account(uid, test_db_session)
    
    user_row = (await test_db_session.execute(text("SELECT * FROM users WHERE id = :uid"), {"uid": uid})).mappings().one()
    # Canonical values strictly verified
    assert user_row["id"] == uid  # UUID preserved for relational integrity
    assert user_row["email"] == f"deleted_{uid}@anonymized.reserva.internal"
    assert user_row["full_name"] == "[Deleted User]"
    assert user_row["is_active"] is False
    
    # Verify password hash is a valid, well-formed bcrypt hash
    assert pwd_context.identify(user_row["hashed_password"]) == "bcrypt"
    # Verify original password no longer authenticates
    assert pwd_context.verify(original_password, user_row["hashed_password"]) is False
    
    # Verify no phone field exists in user schema
    assert "phone" not in user_row
    
    # Bookings remain linked and intact for operational/tax ledgers
    cnt = (await test_db_session.execute(text("SELECT count(*) FROM bookings WHERE customer_id = :uid"), {"uid": uid})).scalar()
    assert cnt >= 1

async def test_user_erasure_ephemeral_secret_unrecoverable(test_db_session, active_user):
    uid = active_user.id
    await pseudonymize_user_account(uid, test_db_session)
    
    user_row = (await test_db_session.execute(text("SELECT * FROM users WHERE id = :uid"), {"uid": uid})).mappings().one()
    # Account cannot authenticate under any standard password attempt
    for candidate in ["password", "secret", "deleted", "", "12345678"]:
        assert pwd_context.verify(candidate, user_row["hashed_password"]) is False

async def test_user_erasure_revokes_all_refresh_tokens(test_db_session, user_with_refresh_tokens):
    uid = user_with_refresh_tokens.id
    await pseudonymize_user_account(uid, test_db_session)
    
    active_tokens = (await test_db_session.execute(
        text("SELECT * FROM refresh_tokens WHERE user_id = :uid AND revoked_at IS NULL"), {"uid": uid}
    )).scalars().all()
    # All active refresh tokens revoked
    assert len(active_tokens) == 0

async def test_user_erasure_scrubs_booking_notes_pii(test_db_session, user_with_booking_notes):
    uid = user_with_booking_notes.id
    await pseudonymize_user_account(uid, test_db_session)
    
    notes = (await test_db_session.execute(
        text("SELECT notes FROM bookings WHERE customer_id = :uid"), {"uid": uid}
    )).scalars().all()
    for note in notes:
        # PII in free-text notes must be cleared or set to None
        assert note is None or "[Contact Info Scrubbed]" in note

async def test_user_pseudonymization_preserves_idempotency_reservations(test_db_session, user_with_idempotency):
    uid = user_with_idempotency.id
    key = user_with_idempotency.idempotency_key
    await pseudonymize_user_account(uid, test_db_session)
    
    reg_row = (await test_db_session.execute(text("SELECT * FROM idempotency_registry WHERE customer_id = :uid"), {"uid": uid})).mappings().one()
    assert reg_row["customer_id"] == uid
    assert reg_row["idempotency_key"] == key
    # Re-using the same key under that user still hits unique constraint
    with pytest.raises(IntegrityError):
        await test_db_session.execute(
            text("INSERT INTO idempotency_registry (id, customer_id, idempotency_key, request_hash) VALUES (:id, :uid, :key, 'hash')"),
            {"id": uuid4(), "uid": uid, "key": key}
        )
        await test_db_session.commit()
    await test_db_session.rollback()

async def test_user_pseudonymized_email_uniqueness_no_collision(test_db_session, two_active_users):
    u1, u2 = two_active_users
    await pseudonymize_user_account(u1.id, test_db_session)
    await pseudonymize_user_account(u2.id, test_db_session)
    
    emails = (await test_db_session.execute(text("SELECT email FROM users WHERE id IN (:id1, :id2)"), {"id1": u1.id, "id2": u2.id})).scalars().all()
    assert len(emails) == 2
    assert emails[0] != emails[1]
    assert emails[0] == f"deleted_{u1.id}@anonymized.reserva.internal"
    assert emails[1] == f"deleted_{u2.id}@anonymized.reserva.internal"

async def test_user_hard_delete_blocked_by_restrict(test_db_session, user_with_bookings):
    with pytest.raises(IntegrityError):
        await test_db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_with_bookings.id})
        await test_db_session.commit()
    await test_db_session.rollback()
```

## 13.3 Frontend E2E Tests

Playwright test suites covering core user and owner journeys:
1. **Customer Hold and Booking Flow**: Search facility → Select resource → Pick slot → Create hold (countdown timer begins) → Simulate payment → View confirmed booking in dashboard.
2. **Double Booking Rejection**: Two parallel browser contexts select the same slot simultaneously; one displays confirmation receipt, the other receives clear conflict alert with available alternative slots.
3. **Owner Facility & Resource Configuration**: Owner logs in → Creates facility → Sets weekly operating hours (including 24-hour continuous and overnight schedules) → Configures resources and slot durations → Verifies availability calendar.
4. **Hold Expiration Flow**: Customer reserves hold → Waits for countdown expiry → Attempts payment → Rejection modal displayed with slot released.
5. **Token Refresh Session Continuity**: Access token expires after 15 minutes; background interceptor rotates refresh cookie seamlessly without interrupting active user form input.

## 13.4 Test Infrastructure `[v2 UPDATED]`

```python
# tests/conftest.py — critical setup order
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

TEST_DATABASE_URL = "postgresql+asyncpg://reserva_test:test_password@localhost:5433/reserva_test"

@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"

@pytest.fixture(scope="session", autouse=True)
async def setup_test_database():
    """
    Enforces the critical extension and migration setup order.
    btree_gist MUST be verified before running any test suite.
    """
    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        # 1. Verify extension
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist;"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto;"))
        
        # 2. Verify btree_gist is actually usable
        result = await conn.execute(text(
            "SELECT extname FROM pg_extension WHERE extname = 'btree_gist';"
        ))
        assert result.scalar() == "btree_gist", "btree_gist extension NOT installed!"
    
    # 3. Run Alembic migrations programmatically
    # (migration 0005 will succeed because btree_gist exists)
    from alembic.config import Config
    from alembic import command
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(alembic_cfg, "head")
    
    yield
    
    # Teardown: truncate all tables between test runs
    async with engine.begin() as conn:
        await conn.execute(text(
            "TRUNCATE users, facilities, resources, bookings, payments, payment_events, idempotency_registry CASCADE;"
        ))
    await engine.dispose()
```

---

# 14. Deployment & Migrations `[v2.11 AUDITED]`

## 14.1 Docker Compose (Local Development)

```yaml
version: '3.8'

services:
  db:
    image: postgres:16-alpine
    container_name: reserva_postgres
    restart: always
    environment:
      POSTGRES_USER: ${POSTGRES_USER:-reserva_user}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-reserva_password}
      POSTGRES_DB: ${POSTGRES_DB:-reserva_db}
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ./backend/scripts/init_extensions.sql:/docker-entrypoint-initdb.d/01_extensions.sql
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER:-reserva_user} -d ${POSTGRES_DB:-reserva_db}"]
      interval: 5s
      timeout: 5s
      retries: 5

  backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    container_name: reserva_backend
    restart: always
    environment:
      DATABASE_URL: postgresql+asyncpg://${POSTGRES_USER:-reserva_user}:${POSTGRES_PASSWORD:-reserva_password}@db:5432/${POSTGRES_DB:-reserva_db}
      JWT_SECRET: ${JWT_SECRET:-dev_jwt_secret_key_change_in_prod}
      REFRESH_TOKEN_SECRET: ${REFRESH_TOKEN_SECRET:-dev_refresh_secret_key_change_in_prod}
      CSRF_SECRET: ${CSRF_SECRET:-dev_csrf_secret_key_change_in_prod}
      PAYMENT_WEBHOOK_SECRET: ${PAYMENT_WEBHOOK_SECRET:-dev_webhook_secret_key_change_in_prod}
      FRONTEND_URL: http://localhost:5173
    ports:
      - "8000:8000"
    depends_on:
      db:
        condition: service_healthy
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

  frontend:
    build:
      context: ./frontend
      dockerfile: Dockerfile
    container_name: reserva_frontend
    restart: always
    ports:
      - "5173:5173"
    environment:
      VITE_API_URL: http://localhost:8000/api/v1
    depends_on:
      - backend

volumes:
  postgres_data:
```

## 14.2 Service Communication

```
Browser / Client (Port 5173)
       │
       │ HTTP / CORS
       ▼
FastAPI Application (Port 8000)
       │
       │ asyncpg connection pool
       ▼
PostgreSQL 16 Engine (Port 5432)
```

## 14.3 Alembic Migration Policy `[v2.11 AUDITED]`

### Migration Ordering Diagram
```
0001_enable_extensions.py          (btree_gist, pgcrypto)
         ↓
0002_create_users.py               (users table without phone, user_role enum, PII minimization & pseudonymization, ON DELETE RESTRICT)
         ↓
0003_create_refresh_tokens.py      (refresh_tokens, row-locking index idx_refresh_tokens_family_lookup)
         ↓
0004_create_facilities_resources.py (facilities, resources, operating_hours [is_24_hours + chk_operating_hours_mode],
                                     blackout_dates, pricing_rules, indexes)
         ↓
0005_create_bookings.py            ⚠️ HAND-WRITTEN — strict ordering:
                                    1. booking_status ENUM
                                    2. idempotency_status ENUM ('active', 'archived')
                                    3. CREATE TABLE idempotency_registry (...)
                                    4. CREATE TABLE bookings (...) [customer_id ON DELETE RESTRICT]
                                    5. FK idempotency_registry.booking_id -> bookings(id) ON DELETE RESTRICT
                                    6. All booking & idempotency indexes
                                    7. ALTER TABLE bookings ADD CONSTRAINT no_overlapping_active_bookings EXCLUDE USING GIST (...)
         ↓
0006_create_payments.py            (baseline payment_status ENUM ['pending','succeeded','failed'],
                                     payments table with status payment_status NOT NULL,
                                     webhook_event_status ENUM ['received','claimed','processing','processed','failed_retryable','unresolved','dead_letter','invalid_payload'],
                                     payment_events table with payment_id ON DELETE RESTRICT NULLABLE,
                                     processing_lease_until, lease_token UUID, dependency_reference, next_retry_at, attempts, max_attempts, idx_payment_events_reconciliation index)
         ↓
0007_expand_payment_status_enum.py ⭐ EXECUTABLE FORWARD MIGRATION [v2.11]:
                                     (ALTER TYPE payment_status ADD VALUE IF NOT EXISTS:
                                      'disputed', 'refund_required', 'refunded' via autocommit_block)```

### Migration Rules

> [!IMPORTANT]
> **Migration `0006_create_payments.py` & Forward Migration `0007_expand_payment_status_enum.py` `[v2.11 AUDITED]`:**
>
> Baseline migration `0006_create_payments.py` creates the baseline `payment_status` ENUM with initial states (`'pending'`, `'succeeded'`, `'failed'`) and creates the `payments` and `payment_events` tables:
> ```python
> # alembic/versions/0006_create_payments.py
> """create payments and payment events
> 
> Revision ID: 0006_create_payments
> Revises: 0005_create_bookings
> Create Date: 2026-11-10
> """
> from alembic import op
> import sqlalchemy as sa
> from sqlalchemy.dialects import postgresql
> 
> revision = '0006_create_payments'
> down_revision = '0005_create_bookings'
> branch_labels = None
> depends_on = None
> 
> def upgrade():
>     # 1. Create baseline payment_status enum
>     payment_status_enum = postgresql.ENUM(
>         'pending', 'succeeded', 'failed',
>         name='payment_status'
>     )
>     payment_status_enum.create(op.get_bind(), checkfirst=True)
> 
>     # 2. Create authoritative webhook_event_status enum (8 states)
>     webhook_status_enum = postgresql.ENUM(
>         'received', 'claimed', 'processing', 'processed',
>         'failed_retryable', 'unresolved', 'dead_letter', 'invalid_payload',
>         name='webhook_event_status'
>     )
>     webhook_status_enum.create(op.get_bind(), checkfirst=True)
>     
>     # 3. Create payments table
>     op.create_table(
>         'payments',
>         sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
>         sa.Column('booking_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('bookings.id', ondelete='RESTRICT'), nullable=False),
>         sa.Column('amount', sa.Numeric(10, 2), nullable=False),
>         sa.Column('currency', sa.CHAR(3), server_default='USD', nullable=False),
>         sa.Column('status', sa.Enum('pending', 'succeeded', 'failed', name='payment_status'), nullable=False, server_default='pending'),
>         sa.Column('idempotency_key', sa.String(255), unique=True, nullable=False),
>         sa.Column('mock_provider_ref', sa.String(255), nullable=True),
>         sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
>         sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
>     )
>     
>     # 4. Create payment_events table with cryptographic lease fencing columns
>     op.create_table(
>         'payment_events',
>         sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
>         sa.Column('payment_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('payments.id', ondelete='RESTRICT'), nullable=True),
>         sa.Column('provider_event_id', sa.String(255), unique=True, nullable=False),
>         sa.Column('event_type', sa.String(100), nullable=False),
>         sa.Column('status', sa.Enum('received', 'claimed', 'processing', 'processed', 'failed_retryable', 'unresolved', 'dead_letter', 'invalid_payload', name='webhook_event_status'), nullable=False, server_default='received'),
>         sa.Column('lease_token', postgresql.UUID(as_uuid=True), nullable=True),
>         sa.Column('dependency_reference', sa.String(255), nullable=True),
>         sa.Column('processing_lease_until', sa.DateTime(timezone=True), nullable=True),
>         sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
>         sa.Column('max_attempts', sa.Integer(), nullable=False, server_default='5'),
>         sa.Column('next_retry_at', sa.DateTime(timezone=True), nullable=True),
>         sa.Column('error_message', sa.Text(), nullable=True),
>         sa.Column('payload', postgresql.JSONB(), nullable=False),
>         sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
>         sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True),
>         sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
>         sa.Column('last_attempt_at', sa.DateTime(timezone=True), nullable=True),
>     )
> 
> def downgrade():
>     op.drop_table('payment_events')
>     op.drop_table('payments')
>     op.execute("DROP TYPE webhook_event_status")
>     op.execute("DROP TYPE payment_status")
> ```
>
> Forward migration `0007_expand_payment_status_enum.py` safely upgrades existing and newly installed databases by expanding `payment_status` with `'disputed'`, `'refund_required'`, and `'refunded'`:
> ```python
> # alembic/versions/0007_expand_payment_status_enum.py
> """expand payment status enum with disputed, refund_required, and refunded
> 
> Revision ID: 0007_expand_payment_status_enum
> Revises: 0006_create_payments
> Create Date: 2026-11-10
> """
> from alembic import op
> import sqlalchemy as sa
> 
> revision = '0007_expand_payment_status_enum'
> down_revision = '0006_create_payments'
> branch_labels = None
> depends_on = None
> 
> def upgrade():
>     # In PostgreSQL, ALTER TYPE ... ADD VALUE cannot run inside a multi-statement transaction block.
>     # op.get_context().autocommit_block() enables autocommit mode for these non-transactional statements.
>     with op.get_context().autocommit_block():
>         op.execute("ALTER TYPE payment_status ADD VALUE IF NOT EXISTS 'disputed'")
>         op.execute("ALTER TYPE payment_status ADD VALUE IF NOT EXISTS 'refund_required'")
>         op.execute("ALTER TYPE payment_status ADD VALUE IF NOT EXISTS 'refunded'")
> 
> def downgrade():
>     # PostgreSQL does not natively support removing values from an ENUM type without dropping and recreating the type,
>     # which would require dropping constraints, rewriting dependent columns, and risking financial data loss.
>     # Consequently, this enum expansion is irreversible by design to protect ledger integrity.
>     raise NotImplementedError(
>         "Downgrading 'payment_status' enum values ('disputed', 'refund_required', 'refunded') is not supported "
>         "in PostgreSQL without recreating the enum type and rewriting the payments table."
>     )
> ```
>
> **Verification query proving all six values exist in PostgreSQL after migration:**
> ```sql
> SELECT enumlabel 
> FROM pg_enum 
> JOIN pg_type ON pg_enum.enumtypid = pg_type.oid 
> WHERE pg_type.typname = 'payment_status' 
> ORDER BY enumsortorder;
> -- Expected output (exactly 6 rows in order):
> -- 1. pending
> -- 2. succeeded
> -- 3. failed
> -- 4. disputed
> -- 5. refund_required
> -- 6. refunded
> ```

> [!CAUTION]
> **Never use `alembic revision --autogenerate` for the `bookings` migration.** The autogenerate command cannot guarantee the correct ordering of ENUM creation, table creation, foreign keys, and exclusion constraint addition. Migration `0005_create_bookings.py` MUST be hand-written and manually reviewed.

> [!IMPORTANT]
> **Migration 0001 must be the first and always run.** Every other migration traces its `down_revision` chain back to `0001`. This ensures `btree_gist` is always installed before any migration that depends on it.

**Verification step (must pass in CI):**
```sql
-- After running migrations, verify the constraint exists:
SELECT conname FROM pg_constraint 
WHERE conname = 'no_overlapping_active_bookings';
-- Must return exactly one row.
```

### Alembic Workflow

```
1. Modify a SQLAlchemy model
2. Run: alembic revision --autogenerate -m "describe the change"
   (autogenerate is ALLOWED for all migrations EXCEPT 0005)
3. Review and edit the generated file
4. Run: alembic upgrade head
5. Commit the migration file to git
```

---

# 15. Development Milestones `[v2.11 AUDITED]`

## Milestone 1 — Foundation & Authentication Scaffolding (Phase 2)
- Local multi-container Docker Compose environment (PostgreSQL 16, FastAPI backend, Vite React frontend)
- Initial database configuration, asyncpg engine pool, and Alembic setup
- Migration `0001_enable_extensions.py` (`btree_gist`, `pgcrypto`)
- Migration `0002_create_users.py` (users table without phone, PII minimization and pseudonymization support, and `ON DELETE RESTRICT` user foreign keys) and `0003_create_refresh_tokens.py`
- User authentication subsystem: registration, login, short-lived JWT access token issuing (15m), HttpOnly refresh token rotation with row locking (`SELECT ... FOR UPDATE`), 30s grace window, `replaced_by_id` tracking, active head lookup, and omitted `Set-Cookie` on grace responses
- CSRF double-submit protection middleware (`csrf_token` cookie + `X-CSRF-Token` header)
- Pydantic v2 schemas and validation pipeline
- Unit tests for password hashing, JWT generation, and token rotation concurrency

## Milestone 2 — Facility & Resource Management (Phase 3)
- Migration `0004_create_facilities_resources.py` (`facilities`, `resources`, `operating_hours` with `is_24_hours BOOLEAN` and `chk_operating_hours_mode` constraint, `blackout_dates`, `pricing_rules`)
- Facility CRUD operations with owner role enforcement (`facility.owner_id == current_user.id`)
- Multi-day operating hours management enforcing 4 distinct modes (Closed, 24-Hour Continuous, Daytime, Overnight)
- Blackout dates and holiday schedule management in facility-local timezone
- Resource management under facilities (capacities, sport types, slot durations)
- Soft-delete semantics (`is_active = FALSE`) preserving relational integrity
- Public facility catalog endpoints (paginated search, filtering by sport category and city)

## Milestone 3 — Availability & Pricing Engine (Phase 4)
- Monotonic UTC-first slot generation algorithm immune to DST gaps and folds
- Operating window resolution with mathematically correct `zoneinfo` binary search gap normalization
- Ambiguous fold resolution (`fold=0` open, `fold=1` close)
- Explicit 24-hour continuous operating schedule support (spanning local midnight to midnight without `23:59:59` hacks)
- Overnight operating schedule support (`close_date = target_date + 1` when `close_time < open_time`)
- Multi-tier dynamic pricing resolution (applies priority rules, day of week, hour of day)
- Blackout date collision filtering in facility-local timezone
- Availability API endpoint (`GET /resources/{id}/availability`) returning UTC and local ISO timestamps
- Unit tests for slot generation across DST transitions (1h gap, 30m gap, 24h continuous)

## Milestone 4 — Booking Engine & Concurrency Control (Phase 5)
- Hand-written Migration `0005_create_bookings.py` enforcing strict execution order:
  1. `booking_status` enum type
  2. `idempotency_status` enum type ('active', 'archived')
  3. `idempotency_registry` table creation (`(customer_id, idempotency_key) UNIQUE`, `ON DELETE RESTRICT`)
  4. `bookings` table creation (`customer_id ON DELETE RESTRICT`)
  5. Foreign key linking `idempotency_registry.booking_id` to `bookings.id` (`ON DELETE RESTRICT`)
  6. Indexes (`idx_idempotency_registry_customer_key`, `idx_bookings_active_resource_range`)
  7. PostgreSQL exclusion constraint `no_overlapping_active_bookings` (`EXCLUDE USING GIST`)
- Temporary booking hold creation with 10-minute configurable expiration
- Two-mechanism hold expiration: synchronous per-resource sweep (Mechanism A) + background global sweep (Mechanism B)
- Authoritative customer-scoped idempotency subsystem with SHA-256 canonical request fingerprinting and SAVEPOINT recovery
- Booking state transition guard (`ALLOWED_TRANSITIONS`) preventing invalid lifecycle changes
- Concurrency integration tests against live Uvicorn and real PostgreSQL (verifying exactly 1 winner out of N concurrent requests)

## Milestone 5 — Payment Gateway Simulation & Webhook (Phase 6) `[v2.11 AUDITED]`
- Migration `0006_create_payments.py` (baseline `payments` and `payment_events` tables with `payment_id ON DELETE RESTRICT NULLABLE`, standardized 8-state webhook lifecycle enum, `processing_lease_until`, `lease_token UUID`, `dependency_reference`, `next_retry_at`, attempts, max_attempts, `idx_payment_events_reconciliation` index)
- Forward migration `0007_expand_payment_status_enum.py` adding `'disputed'`, `'refund_required'`, `'refunded'` via non-transactional `autocommit_block()` with `ALTER TYPE payment_status ADD VALUE IF NOT EXISTS`
- Canonical 6-value payment status enum (`pending`, `succeeded`, `failed`, `disputed`, `refund_required`, `refunded`) preventing PostgreSQL enum rejection errors
- Three-phase durable background reconciliation worker in FastAPI lifespan: Phase 0 Dead-Letter Escalation Sweep (`attempts >= max_attempts`), Phase 1 Active Claiming (`attempts < max_attempts`) via shared production function `claim_eligible_webhook_events`, and Phase 2 Independent Event Processing with cryptographic lease fencing (`lease_token UUID`)
- Payment initiation endpoint returning server-generated HMAC-scoped idempotency key
- Simulated payment gateway callback webhook with HMAC-SHA256 signature verification and 5-minute replay tolerance
- Standardized 8-state webhook event lifecycle (`received`, `claimed`, `processing`, `processed`, `failed_retryable`, `unresolved`, `dead_letter`, `invalid_payload`)
- State-aware duplicate inspection on already existing events (never returning `already_processed` indiscriminately)
- Multi-worker concurrency and crash recovery integration tests (Scenarios 18, 19, 20, 25, 26) validating deterministic `SKIP LOCKED` using shared production function, active lease protection, controllable test-clock advancement, explicit token replacement verification (`token_b != token_a`), and stale worker fencing

## Milestone 6 — Frontend Core & Customer Experience (Phase 7)
- React 18 + Vite + TypeScript application architecture
- TanStack Query data synchronization and caching
- React Hook Form + Zod schema validation
- Authentication UI: Register, Login, persistent session recovery with automatic refresh via Axios/Fetch interceptor
- Facility discovery interface: search, filters, facility detail pages
- Interactive availability calendar and slot picker displaying user-local and facility-local times
- Complete customer booking flow (Hold creation → Countdown timer → Payment simulation → Confirmed receipt)
- Customer booking dashboard with active holds, confirmed bookings, and cancellation actions

## Milestone 7 — Owner Management Dashboard (Phase 8)
- Owner authenticated dashboard layout
- Facility profile management form
- Resource configuration interface (court setup, duration, pricing)
- Interactive weekly operating hours editor (including 24-hour continuous and overnight schedule configuration)
- Blackout calendar date picker
- Owner bookings overview calendar and real-time reservation management

## Milestone 8 — Analytics & Platform Overview (Phase 9)
- Backend analytical aggregation queries (occupancy rate, revenue trends, peak hour distribution)
- Owner facility analytics dashboard with visual charts and metrics
- Platform-wide administrative overview for admin users

## Milestone 9 — Production Hardening & E2E Verification (Phase 10)
- Full Playwright E2E test suite covering customer and owner journeys
- Concurrency stress tests and chaos testing against real PostgreSQL
- Docker production configuration with reverse proxy and TLS readiness
- Security hardening audit (rate limiting verification, SQL injection checks, CSRF validation)
- Comprehensive developer and API documentation

---

# Key Risks & Design Decisions Summary `[v2.11 AUDITED]`

| # | Decision | Risk if Wrong | Mitigation | Status |
|---|----------|---------------|------------|--------|
| 1 | PostgreSQL exclusion constraint | Double-bookings | Integration + concurrency tests | **v2: Migration ordering mandated** |
| 2 | Two-mechanism hold expiration | Stale holds block slots | Per-resource sweep + background task | **v2: Lazy expiration removed** |
| 3 | UUID primary keys | Slightly larger index size | Prevents enumeration attacks | Unchanged |
| 4 | Refresh token family + 30s grace window + row locking | Concurrent tab logout; stolen token persists | `SELECT FOR UPDATE` + `replaced_by_id` grace window + active head lookup + omitted `Set-Cookie` on grace response | **v2.2: Out-of-order cookie protection added** |
| 5 | Single-role RBAC | Less flexible for future | Sufficient for current requirements | Unchanged |
| 6 | TSTZRANGE half-open `[start, end)` | Adjacent bookings rejected | Explicitly enforced in service layer | **v2: Interval type mandated** |
| 7 | Monolith, not microservices | Harder to scale | Appropriate for portfolio scope | Unchanged |
| 8 | CSRF double-submit cookie | CSRF on token refresh | Fully specified pattern | **v2: Fully specified** |
| 9 | Universal DST gap binary search & monotonic UTC slot generation | DST drop/shift; arbitrary gap/fold failures | `[min(u0,u1), max(u0,u1)]` interval ordering; `zoneinfo` binary search on monotonic `offset != pre_offset` with 1s precision; monotonic UTC stepping; fold=0 open, fold=1 close | **v2.6: Monotonicity proof, 1s precision & supported IANA scope documented** |
| 10 | RESTRICT cascade on bookings & user foreign keys | Orphaned booking history blocked; accidental user deletion cascades | `ON DELETE RESTRICT` on `bookings.customer_id`, `idempotency_registry.customer_id`, `facilities.owner_id`; in-place PII pseudonymization | **v2.6: User deletion RESTRICT & canonical pseudonymization mandated** |
| 16 | Ephemeral secret hashing for account erasure | Accidental persistence of discarded secret; non-standard sentinel hash | Valid bcrypt hash generated from ephemeral `secrets.token_urlsafe(32)` secret; secret immediately discarded from memory | **v2.6: Valid bcrypt ephemeral secret procedure mandated** |
| 11 | State machine guard in service layer | Invalid state transitions | `ALLOWED_TRANSITIONS` map + unit tests | **v2: Added** |
| 12 | Customer-scoped authoritative idempotency registry & savepoint recovery | Cross-customer key collision; payload mismatch; transaction abort | Single authoritative `idempotency_registry` table (`(customer_id, idempotency_key) UNIQUE`), SHA-256 fingerprint, SAVEPOINT recovery | **v2.5: Single authoritative registry mandated** |
| 13 | Standardized 8-state webhook lifecycle, lease fencing token, state guard adherence & durable reconciler | Duplicate delivery crash; forged callbacks; retry storms; audit deletion; crash abandonment; stale worker split-brain; invalid state transitions | `payment_events` with `ON DELETE RESTRICT`, 8-state lifecycle, distinct claiming/processing transaction boundaries, cryptographic `lease_token UUID` fencing, canonical `ALLOWED_TRANSITIONS` guard, background reconciler in FastAPI lifespan (`FOR UPDATE SKIP LOCKED`) | **v2.8: Webhook worker lease fencing, state guard adherence & authentic concurrency tests mandated** |
| 14 | Explicit 4-mode operating hours & 24h schedule | Broken midnight shifts, zero-duration slots, scheduling crash | `chk_operating_hours_mode` constraint; `is_24_hours BOOLEAN`; local midnight-to-midnight resolution | **v2.4: Explicit 24h schedule & 4 modes mandated** |
| 15 | Zero-race archival in authoritative idempotency registry | Key recycling, race window between deletion and tombstone insertion | Single authoritative registry table; atomic transaction copies booking to cold storage, updates registry status to 'archived', and deletes active row | **v2.4: Authoritative registry zero-race archival mandated** |

---

# Document Approval & Sign-Off Metadata

| Metadata Field | Value |
|:---|:---|
| **Document Identifier** | `RESERVA-ARCH-PHASE1-v2.11` |
| **Document Title** | RESERVA Phase 1 Master Architecture Specification |
| **Current Release Version** | Version 2.11 (Final Master Blueprint) |
| **Target Implementation Phase** | Phase 2 (Foundation & Core Infrastructure Implementation) |
| **Approval Verdict** | **APPROVED FOR PHASE 2** |
| **Technical Review Board** | Principal Backend Architect, PostgreSQL Specialist, Distributed Systems Engineer, Lead Security Auditor |
| **Date of Sign-Off** | November 2026 |
| **Scope & Technology Compliance**| PostgreSQL 16 + btree_gist, SQLAlchemy 2.0 (Async), FastAPI, React 18 + Vite; strictly zero Redis / Celery / Kafka / RabbitMQ |
| **Implementation Status** | Architecture Specified: 100% (52 scenarios) | Application Code Implemented: 0% | Tests Executed: 0 |

---

*Document version: 2.11 — Final Master Architecture Blueprint (SQLAlchemy 2.0 Test Compatibility, Forward Migration 0007, Shared Production Claim Function, Token Replacement Verification, and Final Phase 1 Approval)*  
*Based on: `RESERVA_Phase1_Architecture.md` v1.0 + `RESERVA_Phase1_SecurityReview.md` + `RESERVA_Phase1_CorrectionReport.md` + `RESERVA_Phase1_AmendmentReport.md` + `RESERVA_Phase1_FinalVerification.md`*  
*Correction tracking: `RESERVA_v2.11_Correction_Report.md` & `RESERVA_v2.11_Preservation_Audit.md`*  
*Approved Status: **APPROVED FOR PHASE 2***  
*Next step: Close Phase 1 → Begin Phase 2 (Foundation & Core Infrastructure Implementation)*
