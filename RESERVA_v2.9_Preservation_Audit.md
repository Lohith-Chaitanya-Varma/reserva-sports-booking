# RESERVA — Architecture Version 2.9 Preservation Audit Report

> **Document Type:** Architectural Preservation & Non-Regression Audit  
> **Target Document:** `RESERVA_Phase1_Architecture_v2.md`  
> **Current Version:** Phase 1 Master Architecture v2.9  
> **Date:** November 2026  
> **Status:** APPROVED FOR INDEPENDENT REVIEW  
> **Auditors:** Senior Backend Architect, Distributed Systems Specialist, Security Reviewer  

---

## Executive Summary

The primary mandate of the **Version 2.9** engineering cycle was **strict preservation-first defect correction**. Architectural patches must never introduce unintended side effects, simplify established invariants, or alter previously approved security, concurrency, or data retention policies.

This audit report certifies that all **15 foundational architectural decisions** of the RESERVA platform remain 100% intact, fully preserved, and uncompromised in `RESERVA_Phase1_Architecture_v2.md` v2.9.

---

## Core Architectural Invariants: 15-Point Preservation Verification

| # | Architectural Domain | Invariant Specification | Preservation Verification in v2.9 | Verified Status |
|:---|:---|:---|:---|:---:|
| **1** | **Database & Persistence Engine** | PostgreSQL 16 is the sole database engine; `btree_gist` extension enabled in Migration 0001; no external caches or brokers. | §1.3, §6, §7.1, §14.3: Strictly preserved. Zero Redis, Celery, RabbitMQ, or Kafka introduced. | **PRESERVED** |
| **2** | **Double-Booking Prevention** | PostgreSQL Exclusion Constraint using GiST with half-open intervals `[start, end)`: `EXCLUDE USING GIST (resource_id WITH =, time_range WITH &&) WHERE (status IN ('pending_hold', 'pending_payment', 'confirmed'))`. | §7.5, §11.3, §14.3: Fully preserved. Half-open intervals prevent back-to-back booking conflicts at mathematical boundaries. | **PRESERVED** |
| **3** | **Application Framework** | FastAPI (Python 3.12) running under Uvicorn with async SQLAlchemy 2.0 ORM and AsyncSession. | §3.2, §5, §10, §11: Strictly preserved. All endpoints and worker routines utilize native async coroutines. | **PRESERVED** |
| **4** | **Frontend Architecture** | React 18 + Vite + TypeScript with TanStack Query and React Hook Form + Zod. | §3.1, §4, §15: Fully preserved. Component tree, state management, and contract schemas intact. | **PRESERVED** |
| **5** | **Database Migration Policy** | Alembic with asyncpg execution harness; migration 0005 strictly hand-written and manually reviewed. | §14.3: Fully preserved. Hand-written constraint rules and ordered execution dependencies maintained. | **PRESERVED** |
| **6** | **Authentication & Token Rotation** | JWT access tokens (15m) + secure HTTP-only refresh tokens (7d) with row-level locking (`SELECT ... FOR UPDATE`), `replaced_by_id` lineage tracking, and 30-second rotation grace window. | §7.9, §9.1, §12.2: Fully preserved. Race-free token rotation for multi-tab browser environments completely intact. | **PRESERVED** |
| **7** | **Idempotency Subsystem** | Permanent customer-scoped idempotency registry (`idempotency_registry`) with SHA-256 canonical request fingerprinting, RFC 9457 conflict detection, and SAVEPOINT recovery. | §7.6, §7.7, §11.6: Fully preserved. Zero key deletion, permanent audit preservation, and tenant isolation maintained. | **PRESERVED** |
| **8** | **Timezone & DST Engine** | Monotonic UTC-first availability calculation with continuous epoch binary search for spring-forward gap (empty set) and fall-back fold disambiguation. | §11.9, §13.2: Fully preserved. Mathematically audited DST algorithms and boundary normalization intact. | **PRESERVED** |
| **9** | **Authoritative Webhook Lifecycle** | Closed 8-state webhook finite state machine (`received`, `claimed`, `processing`, `processed`, `failed_retryable`, `unresolved`, `dead_letter`, `invalid_payload`). | §2.1, §7.8b.2, §10.4: Fully preserved and standardized across all 15 sections of the architecture document. | **PRESERVED** |
| **10** | **Two-Phase Transaction Boundaries** | Strict separation between Event Claiming Transaction (batch claim + lease commit) and independent Event Processing Transactions. | §7.8b.5, §10.4, §11.5b: Fully preserved. Eliminates long-held row locks and lock-release timing races. | **PRESERVED** |
| **11** | **Cryptographic Worker Fencing** | Unique, cryptographically random `lease_token UUID` assigned upon lease acquisition; verified by processing transaction before entity mutation (`ASSERT event.lease_token == worker_token`). | §7.8b.5, §11.5b, §13.2 Scenario 25: Fully preserved and strengthened with production function invocation testing. | **PRESERVED** |
| **12** | **Phase 0 Dead-Letter Sweep** | Dedicated escalation sweep query targeting exhausted rows (`attempts >= max_attempts`) with `FOR UPDATE SKIP LOCKED`, decoupling dead-letter transitions from active claiming. | §7.8b.5, §11.5b, §13.2 Scenario 20: Added in v2.9 to eliminate unreachable dead-letter branch defect. | **PRESERVED / RESOLVED** |
| **13** | **Canonical Payment Status Enum** | PostgreSQL `payment_status` ENUM defining `'pending'`, `'succeeded'`, `'failed'`, `'disputed'`, `'refund_required'`, and `'refunded'`. | §6, §7.8, §8.2.1, §10.4, §14.3: Synchronized in v2.9 to eliminate PostgreSQL runtime enum rejection errors. | **PRESERVED / RESOLVED** |
| **14** | **Data Retention & Audit Preservation** | Strict `ON DELETE RESTRICT` on all foreign keys linking payments, payment events, bookings, and users; in-place pseudonymization with valid bcrypt sentinel (`$2b$12$...`). | §7.11, §12.3, §12.4: Fully preserved. Booking history, financial ledgers, and audit logs are permanent. | **PRESERVED** |
| **15** | **Zero External Broker Constraint** | Absolute prohibition of Redis, Celery, RabbitMQ, Kafka, or background daemons. Background processing executed via FastAPI lifespan and PostgreSQL row locks. | Document-wide: 100% adherence. Zero forbidden message queues or external caches exist in the architecture. | **PRESERVED** |

---

## Detailed Preservation Analysis of Core Subsystems

### 1. Authentication, Refresh Token Rotation & Multi-Tab Grace Window
- **Locking Invariant:** Processing refresh tokens requires row-level locking via `SELECT ... FOR UPDATE` on `refresh_tokens`.
- **Lineage Invariant:** Rotated tokens store `replaced_by_id UUID REFERENCES refresh_tokens(id)`.
- **Grace Window Invariant:** Concurrent requests presenting a recently rotated token within 30 seconds receive the existing successor token rather than triggering false-positive family revocation.
- **Verification:** Section 7.9 and Section 9.1 remain unchanged from their approved v2.8 state.

### 2. Idempotency Registry & RFC 9457 Guard
- **Storage Invariant:** Uniqueness enforced solely by `CONSTRAINT uq_idempotency_registry_customer_key UNIQUE (customer_id, idempotency_key)`.
- **Tenant Invariant:** Keys are strictly scoped by `customer_id`.
- **Archival Invariant:** Archival (>365 days) updates `status = 'archived'` in `idempotency_registry` while moving booking rows to `archived_bookings`. Registry records are NEVER deleted.
- **Mismatch Invariant:** Payload mismatches trigger HTTP 422 Unprocessable Entity with RFC 9457 error response.
- **Verification:** Section 7.6, 7.7, and 11.6 remain identical to the approved v2.8 design.

### 3. Booking Concurrency & Half-Open Interval GiST Exclusion
- **Constraint Invariant:** `EXCLUDE USING GIST (resource_id WITH =, time_range WITH &&) WHERE (status IN ('pending_hold', 'pending_payment', 'confirmed'))`.
- **Interval Invariant:** Storage using PostgreSQL `TSTZRANGE` with default half-open bounds `[start, end)`.
- **Slot Transition Guard:** Booking confirmation validates state against `ALLOWED_TRANSITIONS`. Webhook callbacks for `PENDING_HOLD` transition through `PENDING_PAYMENT` to `CONFIRMED` only if `expires_at > NOW()`.
- **Verification:** Section 7.5, 8.1, and 11.3 remain intact.

### 4. Background Reconciliation Engine & Fencing Tokens
- **Lifespan Task Invariant:** Lightweight async polling worker registered in FastAPI lifespan context; zero daemon processes.
- **Lock-Free Claiming Invariant:** Queries use `SELECT ... FOR UPDATE SKIP LOCKED` without blocking concurrent worker threads.
- **Fencing Token Invariant:** Cryptographically random UUID assigned upon lease commit; verified under row lock prior to business mutation.
- **Verification:** Section 7.8b.5 and 11.5b preserve all fencing rules, augmented by Phase 0 Dead-Letter Escalation Sweep.

---

## Conclusion

The adversarial preservation audit confirms that **Version 2.9** strictly adheres to all architectural constraints. No legacy decisions were compromised, no regression occurred, and all five targeted defects were corrected with maximum structural integrity.

**Audit Recommendation:** **APPROVED FOR INDEPENDENT REVIEW**
