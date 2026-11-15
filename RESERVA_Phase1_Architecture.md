# RESERVA — Smart Sports Facility Booking & Management Platform
## Phase 1: Master Architecture & Product Blueprint

> **Status:** Architecture Review — Awaiting Approval Before Implementation  
> **Prepared by:** Senior Software Architect / Full-Stack Engineer / Database Architect  
> **Workspace:** `c:\Users\ASUS\Desktop\3rd_resume_project_Project Reserva`

---

# TABLE OF CONTENTS

1. [Product Requirements Document (PRD)](#1-product-requirements-document)
2. [Functional & Non-Functional Requirements](#2-functional--non-functional-requirements)
3. [System Architecture](#3-system-architecture)
4. [Frontend Folder Structure](#4-frontend-folder-structure)
5. [Backend Folder Structure](#5-backend-folder-structure)
6. [Database Entity Relationship Design](#6-database-entity-relationship-design)
7. [Database Tables, Columns, Relationships & Constraints](#7-database-tables-columns-relationships--constraints)
8. [Booking Lifecycle State Diagram](#8-booking-lifecycle-state-diagram)
9. [Authentication & Authorization Architecture](#9-authentication--authorization-architecture)
10. [API Endpoint Specification](#10-api-endpoint-specification)
11. [Booking Concurrency Protection Design](#11-booking-concurrency-protection-design)
12. [Security Architecture](#12-security-architecture)
13. [Testing Strategy](#13-testing-strategy)
14. [Deployment Architecture](#14-deployment-architecture)
15. [Development Milestones](#15-development-milestones)

---

# 1. Product Requirements Document

## 1.1 Executive Summary

**Reserva** is a multi-tenant, full-stack sports facility booking platform. It enables sports facility operators (gyms, tennis clubs, football pitches, swimming pools, etc.) to digitise their booking process, while giving customers a clean interface to discover, browse, and reserve time slots for specific resources.

This is a portfolio-grade project that demonstrates real-world engineering skills including: relational database design, concurrent booking protection, JWT-based auth with RBAC, multi-tenancy, payment simulation, analytics, and containerised deployment.

## 1.2 Problem Statement

Sports facility managers often rely on phone calls, WhatsApp messages, or paper logbooks to manage bookings. This creates:
- Double-bookings (two customers assigned the same slot)
- No visibility into utilisation
- Poor customer experience
- Revenue loss from no-shows and cancellations with no policy enforcement

Reserva solves all of these.

## 1.3 Target Users

| User Type | Primary Needs |
|-----------|--------------|
| **Customer** | Discover facilities, check availability, book slots, manage reservations |
| **Facility Owner** | Manage resources, set schedules and pricing, view bookings and analytics |
| **Platform Admin** | Oversee all tenants, users, and platform health |

## 1.4 Key Value Propositions

- **Zero double-bookings** — enforced at the database level, not just in application code
- **Real-time availability** — accurate slot generation based on hours, blackouts, and existing reservations
- **Multi-tenant isolation** — each facility owner sees and manages only their own data
- **Transparent cancellation policies** — owners set policies; customers know the rules upfront
- **Analytics** — owners can make data-driven decisions about their facilities

---

# 2. Functional & Non-Functional Requirements

## 2.1 Functional Requirements

### Authentication & User Management
- FR-AUTH-01: Users can register with email and password
- FR-AUTH-02: Passwords are hashed with bcrypt; plain-text passwords never stored
- FR-AUTH-03: Login returns a short-lived JWT access token and a long-lived refresh token
- FR-AUTH-04: Refresh tokens can renew access tokens without re-login
- FR-AUTH-05: Users can log out (refresh token revocation)
- FR-AUTH-06: Each user has exactly one role: `customer`, `owner`, or `admin`

### Customer Features
- FR-CUST-01: Browse and search facilities by name, sport category, and location
- FR-CUST-02: View facility details including resources, operating hours, and pricing
- FR-CUST-03: Search availability for a specific resource on a specific date
- FR-CUST-04: Place a temporary hold (reservation pending payment)
- FR-CUST-05: Confirm a booking by completing mock payment
- FR-CUST-06: Cancel a booking (subject to cancellation policy)
- FR-CUST-07: View full booking history with status

### Facility Owner Features
- FR-OWN-01: Create and manage facility profile (name, description, sport categories, address)
- FR-OWN-02: Upload images for the facility and individual resources
- FR-OWN-03: Create and manage bookable resources within a facility
- FR-OWN-04: Set operating hours per day of week
- FR-OWN-05: Create blackout dates (holidays, maintenance)
- FR-OWN-06: Configure pricing (base rate, peak/off-peak periods)
- FR-OWN-07: View, approve, or cancel reservations for their facility
- FR-OWN-08: View utilisation and revenue analytics

### Admin Features
- FR-ADM-01: List and manage all users (activate, deactivate)
- FR-ADM-02: List and manage all facilities
- FR-ADM-03: View platform-wide booking and revenue metrics
- FR-ADM-04: Manage platform settings

### Booking Engine
- FR-BOOK-01: Generate available time slots for a resource on a date
- FR-BOOK-02: Respect operating hours and blackout dates during slot generation
- FR-BOOK-03: Create a temporary booking hold that expires after N minutes (default: 10)
- FR-BOOK-04: Prevent two active bookings from occupying the same resource and time range
- FR-BOOK-05: Transition booking through states: `pending_hold → pending_payment → confirmed → cancelled / expired`
- FR-BOOK-06: Automatically expire holds after the hold window elapses
- FR-BOOK-07: Enforce cancellation policies defined by facility owner

### Payment Simulation
- FR-PAY-01: Mock payment endpoint accepts a booking ID and simulates success/failure
- FR-PAY-02: Simulate idempotent payment webhook (retrying the same payment does not double-charge)
- FR-PAY-03: Failed payment returns booking to available state

## 2.2 Non-Functional Requirements

| ID | Category | Requirement |
|----|----------|-------------|
| NFR-01 | Correctness | No two confirmed bookings can overlap for the same resource |
| NFR-02 | Correctness | Booking concurrency protection must work under simultaneous requests |
| NFR-03 | Security | No user can access another tenant's data |
| NFR-04 | Security | JWT secrets and DB credentials must never be hardcoded |
| NFR-05 | Security | All inputs validated with Pydantic (backend) and Zod (frontend) |
| NFR-06 | Reliability | All database writes use appropriate transactions |
| NFR-07 | Maintainability | Backend and frontend have clean, separated responsibilities |
| NFR-08 | Testability | Critical business logic has automated tests |
| NFR-09 | Portability | Full environment runs via Docker Compose |
| NFR-10 | Observability | Structured logs for all API requests and errors |
| NFR-11 | Usability | Frontend is responsive and functional on mobile and desktop |

---

# 3. System Architecture

## 3.1 High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        CLIENT BROWSER                           │
│              React + TypeScript + Vite (Port 5173)              │
└──────────────────────────┬──────────────────────────────────────┘
                           │ HTTP/JSON  (TanStack Query manages caching)
                           │
┌──────────────────────────▼──────────────────────────────────────┐
│                      FASTAPI BACKEND                            │
│                   Python 3.12  (Port 8000)                      │
│                                                                 │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌───────────────┐  │
│  │  Auth    │  │ Facility │  │ Booking  │  │  Analytics    │  │
│  │  Router  │  │  Router  │  │  Router  │  │   Router      │  │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └───────┬───────┘  │
│       │             │             │                  │          │
│  ┌────▼─────────────▼─────────────▼──────────────────▼──────┐  │
│  │                   Service Layer                           │  │
│  │    (Business logic, availability engine, state machine)  │  │
│  └────────────────────────┬──────────────────────────────────┘  │
│                           │ SQLAlchemy 2.0 (async)              │
└──────────────────────────┬▼──────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────────┐
│                     POSTGRESQL 16                               │
│              Bookings, Users, Facilities, Resources             │
│        PostgreSQL TSRANGE + Exclusion Constraints               │
└─────────────────────────────────────────────────────────────────┘
```

## 3.2 Why This Architecture?

**Decision: Monolith, not microservices**
- **What:** Single backend process serving all features
- **Why:** The scale of this project does not justify microservices. A clean monolith with well-separated modules is easier to develop, test, deploy, and understand
- **Alternative considered:** Separate auth service, booking service — rejected as premature complexity
- **How:** FastAPI routers keep the code organised internally while keeping the deployment simple

**Decision: FastAPI with async SQLAlchemy**
- **What:** FastAPI uses Python's async/await; SQLAlchemy 2.0 supports async database sessions
- **Why:** Allows the backend to handle multiple concurrent requests efficiently — especially important during simultaneous booking attempts
- **Alternative:** Flask + psycopg2 (synchronous) — simpler but would not handle concurrent booking scenarios as well

**Decision: PostgreSQL with range types and exclusion constraints**
- **What:** PostgreSQL's `tstzrange` type stores a time range (start → end) in a single column. An exclusion constraint prevents any two rows with the same `resource_id` from having overlapping ranges
- **Why:** This is the ONLY fully reliable way to prevent double-bookings. Application-level checks are vulnerable to race conditions
- **Alternative:** Advisory locks, optimistic locking — these still require application code and can still fail under high concurrency

## 3.3 Data Flow: Customer Makes a Booking

```
1. Customer searches for available slots
   → GET /api/v1/facilities/{id}/resources/{resource_id}/availability?date=2025-01-15
   → Availability engine queries DB, filters against hours + blackouts + existing bookings
   → Returns list of available time slots

2. Customer selects a slot → POST /api/v1/bookings
   → Backend creates booking in state: PENDING_HOLD
   → Booking has an expires_at = now() + 10 minutes
   → PostgreSQL exclusion constraint prevents overlap at INSERT time

3. Customer completes payment → POST /api/v1/payments/mock
   → Payment service transitions booking to CONFIRMED
   → Booking is now permanent

4. If customer abandons → background job or lazy evaluation marks booking EXPIRED
   → Slot becomes available again
```

---

# 4. Frontend Folder Structure

```
frontend/
├── public/
│   └── favicon.ico
├── src/
│   ├── api/                        # All API communication lives here
│   │   ├── client.ts               # Axios/fetch instance with auth headers
│   │   ├── auth.ts                 # Auth API calls (login, register, refresh)
│   │   ├── facilities.ts           # Facility & resource API calls
│   │   ├── bookings.ts             # Booking API calls
│   │   ├── payments.ts             # Mock payment API calls
│   │   └── admin.ts                # Admin-only API calls
│   │
│   ├── components/                 # Reusable UI components
│   │   ├── ui/                     # Generic design system components
│   │   │   ├── Button.tsx
│   │   │   ├── Input.tsx
│   │   │   ├── Modal.tsx
│   │   │   ├── Badge.tsx
│   │   │   ├── Card.tsx
│   │   │   ├── Spinner.tsx
│   │   │   └── Toast.tsx
│   │   ├── auth/
│   │   │   ├── LoginForm.tsx
│   │   │   └── RegisterForm.tsx
│   │   ├── facilities/
│   │   │   ├── FacilityCard.tsx
│   │   │   ├── FacilityList.tsx
│   │   │   ├── ResourceCard.tsx
│   │   │   └── AvailabilityGrid.tsx
│   │   ├── bookings/
│   │   │   ├── BookingCard.tsx
│   │   │   ├── BookingTimeline.tsx
│   │   │   └── BookingStatusBadge.tsx
│   │   └── layout/
│   │       ├── Navbar.tsx
│   │       ├── Sidebar.tsx
│   │       └── PageWrapper.tsx
│   │
│   ├── pages/                      # Route-level page components
│   │   ├── public/
│   │   │   ├── HomePage.tsx
│   │   │   ├── FacilitiesPage.tsx
│   │   │   ├── FacilityDetailPage.tsx
│   │   │   └── ResourceDetailPage.tsx
│   │   ├── auth/
│   │   │   ├── LoginPage.tsx
│   │   │   └── RegisterPage.tsx
│   │   ├── customer/
│   │   │   ├── BookingPage.tsx
│   │   │   ├── BookingHistoryPage.tsx
│   │   │   └── BookingConfirmPage.tsx
│   │   ├── owner/
│   │   │   ├── OwnerDashboardPage.tsx
│   │   │   ├── ManageFacilityPage.tsx
│   │   │   ├── ManageResourcesPage.tsx
│   │   │   ├── SchedulePage.tsx
│   │   │   └── AnalyticsPage.tsx
│   │   └── admin/
│   │       ├── AdminDashboardPage.tsx
│   │       ├── ManageUsersPage.tsx
│   │       └── ManageFacilitiesPage.tsx
│   │
│   ├── hooks/                      # Custom React hooks
│   │   ├── useAuth.ts              # Auth state, login, logout
│   │   ├── useFacilities.ts        # TanStack Query hooks for facilities
│   │   ├── useBookings.ts          # Booking operations
│   │   └── useAvailability.ts      # Slot availability queries
│   │
│   ├── stores/                     # Global client state
│   │   └── authStore.ts            # Zustand or Context: user, token, role
│   │
│   ├── schemas/                    # Zod validation schemas (mirror API shapes)
│   │   ├── auth.schema.ts
│   │   ├── facility.schema.ts
│   │   └── booking.schema.ts
│   │
│   ├── types/                      # TypeScript type definitions
│   │   ├── auth.types.ts
│   │   ├── facility.types.ts
│   │   ├── booking.types.ts
│   │   └── api.types.ts            # Generic API response shapes
│   │
│   ├── utils/                      # Pure utility functions
│   │   ├── dates.ts                # Date formatting helpers
│   │   ├── currency.ts             # Price formatting
│   │   └── errors.ts               # API error normalisation
│   │
│   ├── routes/                     # React Router configuration
│   │   ├── index.tsx               # Route tree
│   │   ├── ProtectedRoute.tsx      # Auth guard component
│   │   └── RoleRoute.tsx           # Role-based route guard
│   │
│   ├── App.tsx
│   ├── main.tsx
│   └── index.css
│
├── tests/
│   └── e2e/                        # Playwright end-to-end tests
│       ├── auth.spec.ts
│       ├── booking.spec.ts
│       └── owner-flow.spec.ts
│
├── .env.example
├── index.html
├── tailwind.config.ts
├── tsconfig.json
├── vite.config.ts
└── package.json
```

> [!NOTE]
> **Why separate `api/`, `hooks/`, and `pages/`?**  
> Pages are route-level containers. Hooks wrap TanStack Query calls so components never call the API directly. The `api/` folder contains the raw HTTP functions. This separation means you can change how data fetching works (e.g., switch from fetch to Axios) without touching any page component.

---

# 5. Backend Folder Structure

```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py                     # FastAPI app factory, middleware, router registration
│   │
│   ├── core/                       # Cross-cutting concerns
│   │   ├── config.py               # Settings from environment variables (Pydantic BaseSettings)
│   │   ├── security.py             # JWT creation/validation, password hashing
│   │   ├── dependencies.py         # FastAPI Depends: get_db, get_current_user, require_role
│   │   └── exceptions.py           # Custom exception classes and handlers
│   │
│   ├── db/                         # Database layer
│   │   ├── base.py                 # SQLAlchemy DeclarativeBase
│   │   ├── session.py              # Async engine and session factory
│   │   └── init_db.py              # Optional: seed data for development
│   │
│   ├── models/                     # SQLAlchemy ORM models (database tables)
│   │   ├── user.py
│   │   ├── facility.py
│   │   ├── resource.py
│   │   ├── operating_hours.py
│   │   ├── blackout_date.py
│   │   ├── pricing_rule.py
│   │   ├── booking.py              # Includes tstzrange column + exclusion constraint
│   │   ├── payment.py
│   │   └── refresh_token.py
│   │
│   ├── schemas/                    # Pydantic schemas (request/response shapes)
│   │   ├── auth.py
│   │   ├── user.py
│   │   ├── facility.py
│   │   ├── resource.py
│   │   ├── booking.py
│   │   ├── availability.py
│   │   └── payment.py
│   │
│   ├── api/                        # FastAPI routers
│   │   ├── v1/
│   │   │   ├── __init__.py
│   │   │   ├── router.py           # Aggregates all v1 routers
│   │   │   ├── auth.py
│   │   │   ├── users.py
│   │   │   ├── facilities.py
│   │   │   ├── resources.py
│   │   │   ├── availability.py
│   │   │   ├── bookings.py
│   │   │   ├── payments.py
│   │   │   └── admin.py
│   │   └── __init__.py
│   │
│   ├── services/                   # Business logic (no HTTP concerns here)
│   │   ├── auth_service.py         # Register, login, token refresh
│   │   ├── facility_service.py     # CRUD for facilities
│   │   ├── resource_service.py     # CRUD for resources
│   │   ├── availability_service.py # Slot generation engine
│   │   ├── booking_service.py      # Hold, confirm, cancel, expire bookings
│   │   └── payment_service.py      # Mock payment simulation
│   │
│   └── utils/
│       ├── pagination.py           # Reusable pagination helper
│       ├── time_utils.py           # Timezone-aware datetime helpers
│       └── logging.py              # Structured JSON logger setup
│
├── alembic/                        # Database migrations
│   ├── versions/                   # Auto-generated migration files
│   ├── env.py
│   └── alembic.ini
│
├── tests/
│   ├── conftest.py                 # Shared pytest fixtures: test DB, test client
│   ├── unit/
│   │   ├── test_availability_service.py
│   │   ├── test_booking_service.py
│   │   └── test_security.py
│   └── integration/
│       ├── test_auth_endpoints.py
│       ├── test_booking_endpoints.py  # Uses real PostgreSQL, tests exclusion constraints
│       ├── test_concurrency.py        # Simultaneous booking requests
│       └── test_payment_endpoints.py
│
├── .env.example
├── Dockerfile
├── requirements.txt
└── pyproject.toml
```

> [!NOTE]
> **Why separate `models/`, `schemas/`, `services/`, and `api/`?**  
> - **Models** = what the database stores (SQLAlchemy classes mapping to tables)  
> - **Schemas** = what the API accepts and returns (Pydantic models for validation and serialisation)  
> - **Services** = where business logic lives (no HTTP knowledge)  
> - **API routers** = thin HTTP layer: validate input, call service, return response  
>  
> This separation means your business logic can be tested without running an HTTP server, and you can change the API shape without touching the database model.

---

# 6. Database Entity Relationship Design

```
┌─────────────┐         ┌──────────────────┐         ┌──────────────┐
│    users    │         │    facilities    │         │  resources   │
│─────────────│         │──────────────────│         │──────────────│
│ id (PK)     │1       *│ id (PK)          │1       *│ id (PK)      │
│ email       ├─────────┤ owner_id (FK)    │─────────┤ facility_id  │
│ role        │         │ name             │         │ name         │
│ password    │         │ slug             │         │ sport        │
│ is_active   │         │ description      │         │ capacity     │
│ created_at  │         │ address          │         │ is_active    │
└─────────────┘         │ city             │         └──────┬───────┘
                        │ is_active        │                │
      ┌─────────────────┤ created_at       │                │
      │                 └──────────────────┘                │
      │                         │1                          │1
      │                         │                           │
      │               ┌─────────▼──────────┐    ┌──────────▼──────────┐
      │               │  operating_hours   │    │    pricing_rules    │
      │               │────────────────────│    │─────────────────────│
      │               │ id (PK)            │    │ id (PK)             │
      │               │ facility_id (FK)   │    │ resource_id (FK)    │
      │               │ day_of_week (0-6)  │    │ name                │
      │               │ open_time          │    │ price_per_hour      │
      │               │ close_time         │    │ valid_from          │
      │               │ is_closed          │    │ valid_until         │
      │               └────────────────────┘    │ day_type            │
      │                                         └─────────────────────┘
      │               ┌────────────────────┐
      │               │   blackout_dates   │
      │               │────────────────────│
      │               │ id (PK)            │
      │               │ facility_id (FK)   │
      │               │ date               │
      │               │ reason             │
      │               └────────────────────┘
      │
      │   ┌──────────────────────────────────────────────────────┐
      │   │                      bookings                        │
      │   │──────────────────────────────────────────────────────│
      │   │ id (PK UUID)                                         │
      └───┤ customer_id (FK → users)                             │
          │ resource_id (FK → resources)                         │◄──┐
          │ time_range (tstzrange) ◄── KEY COLUMN                │   │
          │ status (enum)                                        │   │
          │ total_price                                          │   │
          │ idempotency_key                                      │   │
          │ expires_at                                           │   │
          │ created_at                                           │   │
          │ cancelled_at                                         │   │
          │                                                      │   │
          │ EXCLUDE USING GIST                                   │   │
          │   (resource_id WITH =,                               │   │
          │    time_range WITH &&)                               │   │
          │   WHERE (status IN ('pending_hold',                  │   │
          │          'pending_payment','confirmed'))             │   │
          └──────────────────────────────────────────────────────┘   │
                                 │1                                   │
                      ┌──────────▼──────────┐                        │
                      │      payments       │                        │
                      │─────────────────────│                        │
                      │ id (PK UUID)        │                        │
                      │ booking_id (FK)     ├────────────────────────┘
                      │ amount              │
                      │ status (enum)       │
                      │ idempotency_key     │
                      │ processed_at        │
                      └─────────────────────┘

              ┌─────────────────────────────┐
              │       refresh_tokens        │
              │─────────────────────────────│
              │ id (PK)                     │
              │ user_id (FK → users)        │
              │ token_hash                  │
              │ expires_at                  │
              │ revoked_at                  │
              │ created_at                  │
              └─────────────────────────────┘
```

---

# 7. Database Tables, Columns, Relationships & Constraints

## 7.1 `users`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK, DEFAULT gen_random_uuid() | |
| `email` | VARCHAR(255) | UNIQUE, NOT NULL | |
| `hashed_password` | VARCHAR(255) | NOT NULL | bcrypt hash |
| `full_name` | VARCHAR(255) | NOT NULL | |
| `role` | ENUM('customer','owner','admin') | NOT NULL, DEFAULT 'customer' | |
| `is_active` | BOOLEAN | NOT NULL, DEFAULT TRUE | |
| `created_at` | TIMESTAMPTZ | NOT NULL, DEFAULT NOW() | |
| `updated_at` | TIMESTAMPTZ | NOT NULL, DEFAULT NOW() | |

## 7.2 `facilities`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `owner_id` | UUID | FK → users(id), NOT NULL | Tenant identifier |
| `name` | VARCHAR(255) | NOT NULL | |
| `slug` | VARCHAR(255) | UNIQUE, NOT NULL | URL-friendly name |
| `description` | TEXT | | |
| `sport_categories` | VARCHAR[] | NOT NULL | PostgreSQL array |
| `address_line` | VARCHAR(500) | | |
| `city` | VARCHAR(100) | | |
| `country` | VARCHAR(100) | | |
| `phone` | VARCHAR(30) | | |
| `email` | VARCHAR(255) | | |
| `is_active` | BOOLEAN | DEFAULT TRUE | |
| `created_at` | TIMESTAMPTZ | DEFAULT NOW() | |

## 7.3 `resources`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `facility_id` | UUID | FK → facilities(id) ON DELETE CASCADE | |
| `name` | VARCHAR(255) | NOT NULL | e.g. "Court 1", "Pool A" |
| `sport_type` | VARCHAR(100) | NOT NULL | |
| `description` | TEXT | | |
| `capacity` | INTEGER | CHECK (capacity > 0) | Max simultaneous users |
| `slot_duration_minutes` | INTEGER | NOT NULL, DEFAULT 60 | Min bookable unit |
| `is_active` | BOOLEAN | DEFAULT TRUE | |

## 7.4 `operating_hours`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `facility_id` | UUID | FK → facilities(id) | |
| `day_of_week` | SMALLINT | CHECK (0–6), NOT NULL | 0=Monday |
| `open_time` | TIME | NOT NULL | |
| `close_time` | TIME | NOT NULL, CHECK > open_time | |
| `is_closed` | BOOLEAN | DEFAULT FALSE | |
| UNIQUE | | (facility_id, day_of_week) | One rule per day |

## 7.5 `blackout_dates`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `facility_id` | UUID | FK → facilities(id) | |
| `date` | DATE | NOT NULL | |
| `reason` | VARCHAR(255) | | |
| UNIQUE | | (facility_id, date) | |

## 7.6 `pricing_rules`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `resource_id` | UUID | FK → resources(id) | |
| `name` | VARCHAR(100) | | e.g. "Weekend Peak" |
| `price_per_hour` | NUMERIC(10,2) | NOT NULL, CHECK > 0 | |
| `valid_from` | DATE | | NULL = always valid |
| `valid_until` | DATE | | NULL = always valid |
| `applies_to_days` | SMALLINT[] | | NULL = all days |
| `start_time` | TIME | | NULL = all hours |
| `end_time` | TIME | | |
| `priority` | INTEGER | DEFAULT 0 | Higher wins |

## 7.7 `bookings` ⭐ Most Critical Table

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `customer_id` | UUID | FK → users(id) | |
| `resource_id` | UUID | FK → resources(id) | |
| `time_range` | TSTZRANGE | NOT NULL | Timezone-aware range |
| `status` | ENUM | NOT NULL | See state diagram |
| `total_price` | NUMERIC(10,2) | NOT NULL | Calculated at booking |
| `idempotency_key` | VARCHAR(255) | UNIQUE | Client-provided dedup key |
| `notes` | TEXT | | Customer notes |
| `expires_at` | TIMESTAMPTZ | | NULL if confirmed |
| `created_at` | TIMESTAMPTZ | DEFAULT NOW() | |
| `confirmed_at` | TIMESTAMPTZ | | |
| `cancelled_at` | TIMESTAMPTZ | | |
| `cancellation_reason` | TEXT | | |

**Critical constraint (prevents ALL double-bookings):**
```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE bookings ADD CONSTRAINT no_overlapping_active_bookings
  EXCLUDE USING GIST (
    resource_id WITH =,
    time_range  WITH &&
  )
  WHERE (status IN ('pending_hold', 'pending_payment', 'confirmed'));
```

> [!IMPORTANT]
> **Why this exclusion constraint works:**  
> PostgreSQL's `&&` operator checks if two ranges overlap. The GIST index makes this check fast. The `WHERE` clause means only active bookings participate — so a cancelled or expired booking does NOT block a new booking for the same slot. This runs atomically inside the database, so even two simultaneous INSERT statements cannot both succeed.

## 7.8 `payments`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `booking_id` | UUID | FK → bookings(id) | |
| `amount` | NUMERIC(10,2) | NOT NULL | |
| `currency` | CHAR(3) | DEFAULT 'USD' | |
| `status` | ENUM('pending','succeeded','failed') | | |
| `idempotency_key` | VARCHAR(255) | UNIQUE | Prevents double-charge |
| `mock_provider_ref` | VARCHAR(255) | | Simulated gateway ref |
| `processed_at` | TIMESTAMPTZ | | |

## 7.9 `refresh_tokens`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → users(id) | |
| `token_hash` | VARCHAR(255) | UNIQUE, NOT NULL | SHA-256 of the actual token |
| `expires_at` | TIMESTAMPTZ | NOT NULL | |
| `revoked_at` | TIMESTAMPTZ | | NULL = still valid |
| `created_at` | TIMESTAMPTZ | DEFAULT NOW() | |

> [!NOTE]
> We store the **hash** of the refresh token, never the token itself. The actual token is a random string sent to the client. This way, even if the database is compromised, attackers cannot use the stored values as tokens.

---

# 8. Booking Lifecycle State Diagram

```
                      ┌──────────────────┐
                      │   (no booking)   │
                      └────────┬─────────┘
                               │ POST /bookings
                               │ (hold created, expires_at set)
                               ▼
                    ┌──────────────────────┐
                    │    PENDING_HOLD      │◄─── Exclusion constraint enforced HERE
                    │  (expires in 10 min) │     If overlap → 409 Conflict returned
                    └──────┬───────────────┘
                           │
              ┌────────────┴─────────────┐
              │                          │
              │ Timer elapses            │ POST /payments/mock
              │ (no payment)             │ (payment initiated)
              ▼                          ▼
    ┌──────────────────┐    ┌───────────────────────┐
    │     EXPIRED      │    │   PENDING_PAYMENT     │
    │  (slot freed)    │    │                       │
    └──────────────────┘    └────────┬──────────────┘
                                     │
                        ┌────────────┴─────────────┐
                        │                          │
                        │ Payment succeeds         │ Payment fails
                        ▼                          ▼
             ┌──────────────────┐      ┌──────────────────────┐
             │    CONFIRMED     │      │  PAYMENT_FAILED      │
             │  (booking live)  │      │  (slot freed again)  │
             └────────┬─────────┘      └──────────────────────┘
                      │
                      │ Customer or owner cancels
                      │ (within policy window)
                      ▼
             ┌──────────────────┐
             │    CANCELLED     │
             │  (slot freed)    │
             └──────────────────┘
```

**Booking Status Enum values:**
`pending_hold` | `pending_payment` | `confirmed` | `expired` | `payment_failed` | `cancelled`

> [!IMPORTANT]
> The exclusion constraint only applies to `pending_hold`, `pending_payment`, and `confirmed` statuses. This is intentional — `expired`, `payment_failed`, and `cancelled` bookings must NOT block future bookings for the same slot.

---

# 9. Authentication & Authorization Architecture

## 9.1 Token Strategy

**Access Token (JWT)**
- Short-lived: **15 minutes**
- Contains: `user_id`, `email`, `role`, `exp`
- Signed with HS256 using a secret from environment
- Sent in `Authorization: Bearer <token>` header
- Never stored in the database

**Refresh Token**
- Long-lived: **7 days**
- A cryptographically random 32-byte string (not a JWT)
- Stored as SHA-256 hash in `refresh_tokens` table
- Sent as `HttpOnly, Secure, SameSite=Lax` cookie
- Rotated on every use (old token revoked, new one issued)

> [!NOTE]
> **Why short-lived access tokens + long-lived refresh tokens?**  
> If an access token is stolen, it expires in 15 minutes on its own — no server-side invalidation needed. The refresh token is `HttpOnly`, so JavaScript cannot read it, protecting against XSS attacks. When the refresh token is used, we issue a new one (token rotation), so a stolen refresh token is quickly invalidated.

## 9.2 Token Rotation Flow

```
Client                          Server
  │                               │
  │── POST /auth/login ──────────►│ Validates credentials
  │                               │ Creates access_token (JWT, 15min)
  │                               │ Creates refresh_token (random, 7d)
  │                               │ Stores hash(refresh_token) in DB
  │◄── 200 { access_token } ─────│ Sets refresh_token in HttpOnly cookie
  │                               │
  │  ... 15 minutes later ...     │
  │                               │
  │── POST /auth/refresh ────────►│ Reads refresh_token from cookie
  │                               │ Looks up hash(token) in DB
  │                               │ Revokes old token
  │                               │ Issues new access + refresh tokens
  │◄── 200 { access_token } ─────│ Sets new refresh_token cookie
```

## 9.3 Role-Based Access Control (RBAC)

```python
# Conceptual FastAPI dependency chain

async def get_current_user(token: str = Depends(oauth2_scheme)) -> User:
    # Decode and validate JWT, return User object

async def require_customer(user = Depends(get_current_user)) -> User:
    if user.role != "customer": raise HTTPException(403)
    return user

async def require_owner(user = Depends(get_current_user)) -> User:
    if user.role not in ("owner", "admin"): raise HTTPException(403)
    return user

async def require_admin(user = Depends(get_current_user)) -> User:
    if user.role != "admin": raise HTTPException(403)
    return user
```

## 9.4 Multi-Tenant Isolation

Every query that touches facility or booking data must include a tenant filter:

```python
# Example: Owner can only see their OWN facility's bookings
async def get_facility_bookings(facility_id, current_user):
    facility = await db.get(Facility, facility_id)
    if facility.owner_id != current_user.id:
        raise HTTPException(403, "Not your facility")
    # Only then fetch bookings
```

> [!CAUTION]
> **Never query bookings by resource_id alone without verifying the resource belongs to the authenticated owner's facility.** A missing tenant check is the most common multi-tenant security vulnerability.

---

# 10. API Endpoint Specification

## Base URL: `/api/v1`

## Authentication Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/auth/register` | None | Register new user |
| POST | `/auth/login` | None | Login, receive tokens |
| POST | `/auth/refresh` | Cookie | Refresh access token |
| POST | `/auth/logout` | Bearer | Revoke refresh token |
| GET | `/auth/me` | Bearer | Get current user info |

## Facility Endpoints (Public + Owner)

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/facilities` | None | List active facilities (paginated, filterable) |
| GET | `/facilities/{id}` | None | Get facility details |
| POST | `/facilities` | Owner | Create a facility |
| PATCH | `/facilities/{id}` | Owner | Update facility |
| DELETE | `/facilities/{id}` | Owner/Admin | Deactivate facility |
| GET | `/facilities/{id}/resources` | None | List resources for a facility |
| POST | `/facilities/{id}/resources` | Owner | Create a resource |
| PATCH | `/facilities/{id}/resources/{rid}` | Owner | Update resource |
| GET | `/facilities/{id}/hours` | None | Get operating hours |
| PUT | `/facilities/{id}/hours` | Owner | Set operating hours (full replace) |
| GET | `/facilities/{id}/blackouts` | None | List blackout dates |
| POST | `/facilities/{id}/blackouts` | Owner | Add blackout date |
| DELETE | `/facilities/{id}/blackouts/{bid}` | Owner | Remove blackout date |

## Availability Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/resources/{id}/availability` | None | Get available slots for a date |

**Query parameters:** `date=YYYY-MM-DD`  
**Response:** List of `{start: datetime, end: datetime, price: decimal}` objects

## Booking Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/bookings` | Customer | Create a booking hold |
| GET | `/bookings` | Customer | List own bookings |
| GET | `/bookings/{id}` | Customer/Owner | Get booking details |
| POST | `/bookings/{id}/cancel` | Customer/Owner | Cancel a booking |
| GET | `/facilities/{id}/bookings` | Owner | List facility bookings |

**POST /bookings request body:**
```json
{
  "resource_id": "uuid",
  "start_time": "2025-01-15T10:00:00Z",
  "end_time": "2025-01-15T11:00:00Z",
  "idempotency_key": "client-generated-uuid",
  "notes": "optional"
}
```

## Payment Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/payments/initiate` | Customer | Initiate mock payment for a booking |
| POST | `/payments/webhook` | None (HMAC verified) | Simulated gateway callback |
| GET | `/payments/{booking_id}` | Customer | Get payment status |

## Analytics Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/analytics/facility/{id}/overview` | Owner | Bookings, revenue, utilisation summary |
| GET | `/analytics/facility/{id}/trends` | Owner | Bookings over time |
| GET | `/analytics/admin/overview` | Admin | Platform-wide metrics |

## Admin Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/admin/users` | Admin | List all users |
| PATCH | `/admin/users/{id}` | Admin | Update user (activate/deactivate) |
| GET | `/admin/facilities` | Admin | List all facilities |

---

# 11. Booking Concurrency Protection Design

This is the most critical engineering challenge in the entire system.

## 11.1 The Problem

Imagine two customers simultaneously try to book Court 1 from 10:00–11:00. Without protection:

```
Time →      T1          T2         T3
Customer A: Check availability → AVAILABLE
Customer B:             Check availability → AVAILABLE
Customer A:             Insert booking → SUCCESS
Customer B:                        Insert booking → SUCCESS (DOUBLE BOOKING!)
```

## 11.2 Why Application-Level Checks Fail

```python
# THIS IS BROKEN — race condition between check and insert
existing = await db.query(Booking).filter(
    Booking.resource_id == resource_id,
    Booking.time_range.overlaps(requested_range)  # check
).first()
if not existing:
    db.add(new_booking)  # insert — gap between check and insert!
    await db.commit()
```

Between the check and the insert, another request can slip through. This is called a **Time-of-Check to Time-of-Use (TOCTOU)** race condition.

## 11.3 The Solution: PostgreSQL Exclusion Constraint

```sql
-- Requires btree_gist extension
CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE bookings ADD CONSTRAINT no_overlapping_active_bookings
  EXCLUDE USING GIST (
    resource_id WITH =,
    time_range  WITH &&
  )
  WHERE (status IN ('pending_hold', 'pending_payment', 'confirmed'));
```

**How it works:**
1. When we `INSERT` a booking, PostgreSQL automatically checks this constraint
2. `&&` means "overlaps" — PostgreSQL checks the new row's `time_range` against all existing rows with the same `resource_id`
3. If an overlap is found with any active booking, the INSERT is **rejected with an error**
4. This check happens **inside the database, atomically** — no two transactions can both pass simultaneously

## 11.4 Application Layer Handling

```python
# In booking_service.py (conceptual)
async def create_booking_hold(data, customer_id, db):
    new_booking = Booking(
        resource_id=data.resource_id,
        time_range=f"[{data.start_time},{data.end_time})",
        status=BookingStatus.PENDING_HOLD,
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        ...
    )
    db.add(new_booking)
    try:
        await db.commit()         # Exclusion constraint fires here
    except IntegrityError as e:
        await db.rollback()
        if "no_overlapping_active_bookings" in str(e):
            raise BookingConflictError("This slot is no longer available")
        raise                     # Reraise unexpected errors
```

## 11.5 Hold Expiration Strategy

We use **lazy expiration**: expired bookings are not automatically deleted by a background timer — instead, they remain in the database but the exclusion constraint's `WHERE` clause excludes `expired` bookings. When generating available slots, the availability service also excludes expired bookings.

> [!NOTE]
> This avoids the need for a background worker (Celery/Redis). A simple cleanup job can run periodically to update expired holds via SQL: `UPDATE bookings SET status='expired' WHERE status='pending_hold' AND expires_at < NOW()`. This can be a startup task or a simple scheduled SQL job.

## 11.6 Idempotency

Each booking creation request includes a client-generated `idempotency_key` (UUID). If the same key is submitted twice (e.g., due to network retry), the second request returns the original booking instead of creating a duplicate.

```python
# Check idempotency_key first
existing = await db.query(Booking).filter_by(
    idempotency_key=data.idempotency_key
).first()
if existing:
    return existing  # Return same response as the original request
```

---

# 12. Security Architecture

## 12.1 Input Validation

- **Backend:** All inputs go through Pydantic models. FastAPI rejects malformed requests before they reach service code.
- **Frontend:** All form inputs validated with Zod before submission.
- **Database:** Additional CHECK constraints for critical fields (prices > 0, times are valid, etc.)

## 12.2 Authentication Security

| Threat | Mitigation |
|--------|------------|
| Password brute force | Bcrypt hashing (cost factor 12); rate limiting on login endpoint |
| XSS stealing tokens | Refresh token in `HttpOnly` cookie (JS-inaccessible) |
| CSRF attacks | `SameSite=Lax` cookie; custom request header required |
| Token theft | Access tokens expire in 15 minutes |
| Refresh token reuse | Token rotation: each use invalidates the old token |

## 12.3 Authorization Security

| Threat | Mitigation |
|--------|------------|
| Horizontal privilege escalation | Every resource query verifies ownership (tenant isolation) |
| Vertical privilege escalation | Role checked via FastAPI dependency on every protected route |
| Insecure direct object reference | UUIDs (non-sequential) for all primary keys |

## 12.4 Data Security

| Threat | Mitigation |
|--------|------------|
| SQL injection | SQLAlchemy ORM (parameterised queries) — never raw string SQL |
| Secret exposure | All secrets from environment variables; `.env` in `.gitignore` |
| Sensitive data in logs | Logger configured to never log passwords, tokens, or payment data |

## 12.5 API Security

| Threat | Mitigation |
|--------|------------|
| Rate limiting | FastAPI middleware (slowapi) on auth and booking endpoints |
| CORS | Explicit allow-list for frontend origin |
| Oversized payloads | FastAPI body size limits |
| SSRF | No external URL fetching; image uploads validated by type, not extension |

## 12.6 Secrets Management

```
# .env.example (committed to git — no real values)
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/reserva
JWT_SECRET_KEY=change-me-in-production
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7
CORS_ORIGINS=http://localhost:5173
```

```
# .env (never committed — in .gitignore)
DATABASE_URL=postgresql+asyncpg://reserva:actualpassword@db:5432/reserva
JWT_SECRET_KEY=a-long-random-secret-generated-with-openssl
...
```

---

# 13. Testing Strategy

## 13.1 Test Pyramid

```
        ┌─────────────────┐
        │   E2E Tests     │  Playwright: 5–10 critical user flows
        │   (Fewest)      │  (booking flow, owner setup, login)
        ├─────────────────┤
        │  Integration    │  HTTPX + Real PostgreSQL: API endpoints
        │    Tests        │  Concurrency tests, exclusion constraints
        ├─────────────────┤
        │   Unit Tests    │  Pytest: Availability engine, pricing logic,
        │   (Most)        │  security functions, state machine transitions
        └─────────────────┘
```

## 13.2 Backend Testing

**Unit Tests (no DB required):**
- `test_availability_service.py` — slot generation logic
- `test_booking_service.py` — state transitions, expiration logic
- `test_security.py` — token creation/validation, password hashing
- `test_pricing.py` — pricing rule resolution

**Integration Tests (real PostgreSQL required):**
- `test_auth_endpoints.py` — register, login, refresh, logout
- `test_booking_endpoints.py` — full booking lifecycle
- `test_concurrency.py` — **simultaneous booking requests → only one succeeds**
- `test_payment_endpoints.py` — payment flow and idempotency

**Key concurrency test:**
```python
# Conceptual: send 10 simultaneous booking requests for the same slot
import asyncio
async def test_no_double_booking(async_client, test_resource):
    tasks = [
        async_client.post("/api/v1/bookings", json=booking_data, headers=auth_headers)
        for auth_headers in ten_different_customer_headers
    ]
    responses = await asyncio.gather(*tasks)
    successes = [r for r in responses if r.status_code == 201]
    conflicts = [r for r in responses if r.status_code == 409]
    
    assert len(successes) == 1      # Exactly ONE booking created
    assert len(conflicts) == 9      # Everyone else gets a conflict
```

> [!IMPORTANT]
> **PostgreSQL is required for integration tests.** SQLite does not support range types or exclusion constraints. Substituting SQLite would make the most critical tests meaningless.

## 13.3 Frontend Testing

- **Playwright E2E:**
  - `auth.spec.ts` — register, login, logout
  - `booking.spec.ts` — search slots, hold, pay, confirm
  - `owner-flow.spec.ts` — create facility, resource, set hours, view bookings

## 13.4 Test Configuration

```python
# conftest.py uses a separate test database
# Each test function runs in a rolled-back transaction (fast + isolated)
# Or uses a fresh schema per test session
```

---

# 14. Deployment Architecture

## 14.1 Docker Compose (Local Development)

```yaml
# docker-compose.yml (conceptual)
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_DB: reserva
      POSTGRES_USER: reserva
      POSTGRES_PASSWORD: ${DB_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    ports:
      - "5432:5432"

  backend:
    build: ./backend
    depends_on:
      - db
    environment:
      DATABASE_URL: postgresql+asyncpg://reserva:${DB_PASSWORD}@db:5432/reserva
      JWT_SECRET_KEY: ${JWT_SECRET_KEY}
    ports:
      - "8000:8000"
    volumes:
      - ./backend:/app   # Hot reload in dev

  frontend:
    build: ./frontend
    ports:
      - "5173:5173"
    volumes:
      - ./frontend:/app  # Vite HMR
    environment:
      VITE_API_BASE_URL: http://localhost:8000

volumes:
  postgres_data:
```

## 14.2 Service Communication

```
Browser → localhost:5173 (Vite dev server)
                         → Vite proxy → localhost:8000/api/* (FastAPI)
FastAPI → db:5432 (PostgreSQL, internal Docker network)
```

> [!TIP]
> **Vite proxy:** In development, the frontend configures Vite to proxy `/api/*` requests to the backend. This avoids CORS issues during development and mirrors production where the same domain serves both.

## 14.3 Alembic Migration Workflow

```
1. Developer changes a SQLAlchemy model
2. Run: alembic revision --autogenerate -m "describe the change"
3. Review the generated migration file
4. Run: alembic upgrade head
5. Commit the migration file to git
```

> [!CAUTION]
> Never modify the database schema directly in production. Always use Alembic migrations so the schema is version-controlled and reproducible.

## 14.4 Project Root Structure

```
3rd_resume_project_Project Reserva/
├── frontend/           # React + Vite app
├── backend/            # FastAPI app
├── docker-compose.yml
├── docker-compose.test.yml   # Test environment
├── .env.example
├── .gitignore
└── README.md
```

---

# 15. Development Milestones

## Milestone 1 — Foundation (Phase 2)
- Project scaffolding (frontend + backend + Docker)
- Database setup and Alembic configured
- User model and registration/login endpoints
- JWT access + refresh token implementation
- Basic Pydantic schemas and config

## Milestone 2 — Facility Management (Phase 3)
- Facility CRUD (owner role)
- Resource CRUD
- Operating hours management
- Blackout dates
- Public facility browsing (customer)

## Milestone 3 — Availability Engine (Phase 4)
- Slot generation algorithm
- Operating hours + blackout + existing bookings integration
- Pricing rule resolution
- Availability API endpoint
- Unit tests for slot generation

## Milestone 4 — Booking Engine (Phase 5)
- Booking hold creation
- PostgreSQL exclusion constraint implementation
- Hold expiration logic
- Booking status state machine
- Idempotency implementation
- Booking cancellation
- Concurrency integration tests

## Milestone 5 — Payment Simulation (Phase 6)
- Mock payment initiation
- Webhook simulation with HMAC verification
- Idempotent payment processing
- Booking state transition on payment result

## Milestone 6 — Frontend Core (Phase 7)
- Authentication UI (login, register)
- Facility browsing pages
- Availability calendar component
- Booking flow (hold → pay → confirm)
- Customer booking history

## Milestone 7 — Owner Dashboard (Phase 8)
- Facility management UI
- Resource management UI
- Schedule and blackout management
- Bookings management view

## Milestone 8 — Analytics (Phase 9)
- Backend analytics queries
- Owner analytics dashboard (real data only)
- Admin overview

## Milestone 9 — Polish & Testing (Phase 10)
- Playwright E2E test suite
- Full test coverage review
- Security hardening pass
- README and documentation

---

# Key Risks & Design Decisions Summary

| # | Decision | Risk if Wrong | Mitigation |
|---|----------|---------------|------------|
| 1 | PostgreSQL exclusion constraint for bookings | Double-bookings in production | Covered by integration + concurrency tests |
| 2 | Lazy hold expiration (no background worker) | Stale holds briefly block slots | Slots freed within minutes; cleanup runs at startup |
| 3 | UUID primary keys | Slightly larger index size | Prevents enumeration attacks; worth the tradeoff |
| 4 | Refresh token in HttpOnly cookie | CSRF concerns | Mitigated by SameSite=Lax + custom header requirement |
| 5 | Single-role RBAC (not permissions-based) | Less flexible for future | Sufficient for current requirements; easy to evolve |
| 6 | TSTZRANGE for booking time | Complex queries | Natively supported by PostgreSQL; cleaner than two columns |
| 7 | Monolith, not microservices | Harder to scale horizontally | Appropriate for this scale; well-structured for future split |

---

*Document version: 1.0 — Phase 1 Architecture Review*  
*Next step: Await user approval → Begin Phase 2 (Foundation & Scaffolding)*
