# RESERVA — Webhook Event Lifecycle & State Transition Matrix v2.9

> **Document Type:** Distributed State Machine Specification, Transaction Boundary Guide & Cross-Entity State Matrix  
> **Target Document:** `RESERVA_Phase1_Architecture_v2.md`  
> **Release Version:** Phase 1 Master Architecture v2.9  
> **Date:** November 2026  
> **Status:** APPROVED FOR INDEPENDENT REVIEW  
> **Auditors:** Senior Distributed Systems Engineer, PostgreSQL Specialist, Payment Integration Architect  

---

## 1. Executive Overview

The RESERVA webhook ingestion, reconciliation, and payment processing architecture guarantees **at-least-once delivery tolerance, exactly-once business execution, zero false confirmations, and crash-resilient background recovery** without external message brokers (strictly zero Redis / Celery / Kafka / RabbitMQ).

This document specifies:
1. The **closed 8-state finite state machine** governing `payment_events`.
2. The **Three-Phase Reconciliation Worker Model** (Phase 0 Dead-Letter Sweep, Phase 1 Active Claiming, Phase 2 Independent Processing).
3. The **Cryptographic Lease Fencing Mechanism** (`lease_token UUID`) protecting against stale-worker split-brain conditions.
4. The **Cross-Entity State Matrix** mapping booking statuses and gateway callbacks to canonical `payment_status` enum values.

---

## 2. Authoritative 8-State Webhook Lifecycle Finite State Machine

Every webhook event delivered by the payment gateway is mapped to exactly one of eight mutually exclusive lifecycle states:

```
[Gateway Delivery]
       │
       ▼
 ┌───────────┐       Syntax/JSON Invalid
 │ received  ├────────────────────────────► ┌─────────────────┐
 └─────┬─────┘                             │ invalid_payload │ (Terminal, HTTP 400)
       │ HMAC OK, Syntax OK                 └─────────────────┘
       ▼
 ┌───────────┐
 │  claimed  │ (120s Lease, Unique lease_token UUID)
 └─────┬─────┘
       │ Worker locks row & verifies lease_token == worker_token
       ▼
 ┌───────────┐       Business Exception (attempts < max_attempts)
 │processing ├────────────────────────────► ┌──────────────────┐
 └─────┬─────┘                             │ failed_retryable │
       │                                   └────────┬─────────┘
       │                                            │
       │ Missing Booking/Payment Dependency         │ Backoff timer elapses
       ├──────────────────► ┌────────────┐          │ (next_retry_at <= NOW)
       │                    │ unresolved │◄─────────┘
       │                    └─────┬──────┘
       │                          │
       │ Business Transition OK   │ attempts >= max_attempts (Phase 0 Sweep)
       │ + Canonical Guard Pass   ├────────────────────────────► ┌─────────────┐
       ▼                          │                              │ dead_letter │ (Terminal, Operator Alert)
 ┌───────────┐                    │                              └─────────────┘
 │ processed │ (Terminal, HTTP 200)◄─────────────────────────────┘
 └───────────┘
```

---

## 3. Webhook Event State Transition Matrix & Invariants

| Source State | Target State | Triggering Condition | Transaction Boundary & Concurrency Control | Lease Duration | Lease Token | Operator Alert? |
|---|---|---|---|---|---|:---:|
| `received` | `claimed` | Webhook HTTP POST arrives; HMAC verified; fast-path ingestion. | **Transaction A (Claiming):** `INSERT ... ON CONFLICT DO NOTHING RETURNING id`. | 120s | Generated `uuid4()` | No |
| `received` | `invalid_payload` | Webhook payload malformed JSON or unparseable non-UUID ID. | Fast-path error exit; returns HTTP 400 Bad Request. | None | `NULL` | Warning |
| `claimed` | `processing` | Reconciler worker locks row and verifies lease ownership. | **Transaction B (Processing):** Opens session, `SELECT ... FOR UPDATE`, checks `event.lease_token == worker_token`. | 120s | Preserved | No |
| `claimed` | `claimed` | Worker crashed or stalled; lease expired (`processing_lease_until < NOW()`). | Subsequent worker executes **Phase 1 Claiming**; assigns new `lease_token`, commits. | 120s | Fresh `uuid4()` | No |
| `processing` | `processed` | Booking and payment validated; state transition committed. | **Transaction B (Processing):** Commits business mutations and marks event `processed` in same commit. | None | Cleared (`NULL`) | No |
| `processing` | `unresolved` | Target booking or payment row not found in database; `attempts < max_attempts`. | Transaction B rolls back; **Transaction C (Recovery):** Sets `unresolved`, exponential backoff `next_retry_at`, commits. | None | Cleared (`NULL`) | No |
| `processing` | `failed_retryable` | Transient database error or runtime exception; `attempts < max_attempts`. | Transaction B rolls back; **Transaction C (Recovery):** Sets `failed_retryable`, exponential backoff `next_retry_at`, commits. | None | Cleared (`NULL`) | Warning |
| `processing` | `dead_letter` | Worker exceeded max attempts during processing. | Captured by **Phase 0 Sweep**; commits `dead_letter`, clears lease. | None | Cleared (`NULL`) | **CRITICAL** |
| `unresolved` | `processing` | Backoff elapsed (`next_retry_at <= NOW()`); dependency found; `attempts < max_attempts`. | Phase 1 claims event with new lease token; Phase 2 processes business logic. | 120s | Fresh `uuid4()` | No |
| `unresolved` | `dead_letter` | Retry attempts exhausted (`attempts >= max_attempts`). | **Phase 0 Sweep:** `SELECT ... FOR UPDATE SKIP LOCKED`, sets `dead_letter`, commits. | None | Cleared (`NULL`) | **CRITICAL** |
| `failed_retryable` | `processing` | Backoff elapsed (`next_retry_at <= NOW()`); `attempts < max_attempts`. | Phase 1 claims event with new lease token; Phase 2 processes business logic. | 120s | Fresh `uuid4()` | No |
| `failed_retryable` | `dead_letter` | Retry attempts exhausted (`attempts >= max_attempts`). | **Phase 0 Sweep:** `SELECT ... FOR UPDATE SKIP LOCKED`, sets `dead_letter`, commits. | None | Cleared (`NULL`) | **CRITICAL** |
| `processed` | *None* | Event complete. Duplicate webhooks inspect state under lock and return HTTP 200 `already_processed`. | Idempotent read under row lock; zero state mutation. | None | `NULL` | No |
| `dead_letter` | *None* | Permanent failure. Duplicate webhooks return HTTP 200 `dead_letter`. | Terminal state; manual admin resolution only. | None | `NULL` | Recorded |
| `invalid_payload`| *None* | Unparseable payload. Duplicate webhooks return HTTP 200 `invalid_payload`. | Terminal state; no retries permitted. | None | `NULL` | No |

---

## 4. The Three-Phase Background Reconciliation Engine Architecture

The reconciliation worker runs periodically within the FastAPI lifespan context. To guarantee that exhausted events are never orphaned and that stale workers cannot corrupt state, the worker executes three deterministic transactional phases:

### Phase 0: Dedicated Dead-Letter Escalation Sweep
- **Objective:** Deterministically identify events that have exhausted their retry budget (`attempts >= max_attempts`) and transition them to `dead_letter`.
- **Query:**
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
- **Action:** Atomically updates `status = 'dead_letter'`, `processing_lease_until = NULL`, `lease_token = NULL`, `next_retry_at = NULL`, records detailed diagnostics, emits a high-priority `CRITICAL` alert for operator review, and commits immediately.

### Phase 1: Active Event Claiming Transaction (Batch Leased Claim)
- **Objective:** Select a batch of retryable, non-exhausted events and persist committed leases.
- **Query:**
  ```sql
  SELECT id, provider_event_id, event_type, status, attempts, max_attempts
  FROM payment_events
  WHERE (
      (status = 'unresolved' AND (next_retry_at IS NULL OR next_retry_at <= NOW()))
      OR
      (status IN ('claimed', 'processing') AND processing_lease_until < NOW())
      OR
      (status = 'failed_retryable' AND (next_retry_at IS NULL OR next_retry_at <= NOW()))
  )
  AND attempts < max_attempts
  ORDER BY created_at ASC
  LIMIT 50
  FOR UPDATE SKIP LOCKED;
  ```
- **Action:** Generates a cryptographically random UUID `lease_token = uuid4()`, updates `status = 'processing'`, `lease_token = :token`, `processing_lease_until = NOW() + INTERVAL '120 seconds'`, `attempts = attempts + 1`, and **commits immediately**.
- **Guarantee:** Committing releases row-level database locks, but rows remain durably protected in PostgreSQL by `processing_lease_until` and `lease_token`. Concurrent workers skip these rows via the `WHERE` predicate.

### Phase 2: Independent Business Processing with Cryptographic Fencing
- **Objective:** Execute business state transitions for each claimed event under an independent database session.
- **Workflow:**
  1. Invokes standalone function: `process_claimed_event(session_factory, event_id, worker_token, attempts)`.
  2. Opens independent session, locks event row: `SELECT * FROM payment_events WHERE id = :event_id FOR UPDATE`.
  3. **Cryptographic Fencing Check:**
     ```python
     if event.lease_token != worker_token:
         logger.warning(f"Fenced out stale worker for event {event_id}. Lease claimed by another worker.")
         await proc_db.rollback()
         return False
     ```
  4. Locks target `bookings` and `payments` rows `FOR UPDATE`.
  5. Validates current booking status against the canonical `ALLOWED_TRANSITIONS` guard.
  6. Executes business transitions, updates `payment.status`, marks `payment_events.status = 'processed'`, and commits atomically.
  7. If dependencies are missing or processing fails, rolls back cleanly and updates event state in an isolated recovery transaction.

---

## 5. Cross-Entity State Matrix: Booking Status vs Gateway Event vs Payment Status

The table below defines the closed, authoritative mapping across all booking lifecycle states, incoming webhook callbacks, resulting booking transitions, and database `payment_status` enum values:

| # | Booking Status at Callback | Gateway Callback Event | Booking State Machine Transition Sequence | Canonical Payment Record Status | Financial & Operational Outcome |
|:---:|---|---|---|---|---|
| **1a** | `PENDING_HOLD` (`expires_at > NOW()`) | `payment.succeeded` | `PENDING_HOLD` $ightarrow$ `PENDING_PAYMENT` $ightarrow$ `CONFIRMED` | `succeeded` | **Happy Path:** Payment captured before hold expiration. Slot finalized, booking confirmed, hold timer cleared. |
| **1b** | `PENDING_HOLD` (`expires_at > NOW()`) | `payment.failed` | `PENDING_HOLD` $ightarrow$ `PENDING_PAYMENT` $ightarrow$ `PAYMENT_FAILED` | `failed` | Payment declined during checkout. Booking marks terminal failure; slot released immediately. |
| **1c** | `PENDING_HOLD` (`expires_at <= NOW()`) | `payment.succeeded` | `PENDING_HOLD` $ightarrow$ `EXPIRED` | `disputed` (or `refund_required`) | **SAFETY INVARIANT:** Payment arrived after hold expired. Slot may have been rebooked. Booking remains `EXPIRED` (cannot confirm); payment marked `disputed`; automated refund queued. |
| **1d** | `PENDING_HOLD` (`expires_at <= NOW()`) | `payment.failed` | `PENDING_HOLD` $ightarrow$ `EXPIRED` | `failed` | Hold expired and payment failed. Booking marks `EXPIRED`; payment marked `failed`. |
| **2a** | `PENDING_PAYMENT` | `payment.succeeded` | `PENDING_PAYMENT` $ightarrow$ `CONFIRMED` | `succeeded` | Direct payment completion. Booking confirmed; slot locked. |
| **2b** | `PENDING_PAYMENT` | `payment.failed` | `PENDING_PAYMENT` $ightarrow$ `PAYMENT_FAILED` | `failed` | Checkout failed. Booking transitions to terminal `PAYMENT_FAILED`; slot freed. |
| **3a** | `CONFIRMED` | `payment.succeeded` | *No transition* (Idempotent No-Op) | `succeeded` | Duplicate delivery of success webhook. Inspects state under lock; returns HTTP 200 `already_processed` with zero mutation. |
| **3b** | `CONFIRMED` | `payment.failed` | *No transition* (Booking remains `CONFIRMED`) | `disputed` | Out-of-order failure or chargeback/reversal. State machine prohibits un-confirming active booking; payment flagged `disputed`; alert logged. |
| **4a** | `EXPIRED` | `payment.succeeded` | *No transition* (Booking remains `EXPIRED`) | `disputed` (or `refund_required`) | Payment captured for already-expired booking. Terminal state preserved; payment marked `disputed`; refund initiated. |
| **4b** | `EXPIRED` | `payment.failed` | *No transition* (Booking remains `EXPIRED`) | `failed` | Terminal state preserved; payment recorded as `failed`. |
| **5a** | `PAYMENT_FAILED` | `payment.succeeded` | *No transition* (Booking remains `PAYMENT_FAILED`) | `disputed` (or `refund_required`) | Out-of-order success for previously failed booking. State machine prohibits resurrection; payment flagged `disputed` for refund. |
| **5b** | `PAYMENT_FAILED` | `payment.failed` | *No transition* (Booking remains `PAYMENT_FAILED`) | `failed` | Duplicate failure callback; idempotent no-op. |
| **6a** | `CANCELLED` | `payment.succeeded` | *No transition* (Booking remains `CANCELLED`) | `disputed` (or `refund_required`) | Booking cancelled before callback processed. Cancellation preserved; payment flagged `disputed` for customer refund. |
| **6b** | `CANCELLED` | `payment.failed` | *No transition* (Booking remains `CANCELLED`) | `failed` | Duplicate failure callback on cancelled booking; no-op. |

---

## 6. Verification & Mathematical Guarantees

1. **State Machine Closure:** The 8 webhook states and 6 booking states form a closed set. Every transition is explicitly guarded by canonical validation rules.
2. **PostgreSQL Enum Consistency:** Every payment status referenced (`pending`, `succeeded`, `failed`, `disputed`, `refund_required`, `refunded`) is defined in the database enum, eliminating SQLSTATE `22P02` rejections.
3. **Deadlock & Race Freedom:**
   - Multi-worker claiming uses `FOR UPDATE SKIP LOCKED`.
   - Stale workers are fenced out by unique cryptographic `lease_token UUID` checks.
   - Phase 0 sweeps prevent exhausted events from looping infinitely.
4. **Zero External Infrastructure:** 100% orchestrated using PostgreSQL 16 row locking and native FastAPI async lifespan coroutines.
