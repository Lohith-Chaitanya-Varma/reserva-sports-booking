# RESERVA — Sports Facility Booking & Management Platform

RESERVA is a full-stack web application for discovering, booking, and managing sports facilities with role-based dashboards for Customers, Facility Owners, and Admins.

## Key Features
- **Customer Portal:** Browse facilities, check real-time slot availability, hold and book time slots, complete checkout, and view booking history.
- **Owner Dashboard:** Create and manage facilities and resources, configure operating hours, blackout dates, dynamic pricing rules, and view revenue/utilization analytics.
- **Admin Panel:** Platform-wide overview, facility oversight, and user management.
- **Authentication & Role-Based Access:** Secure login, registration, and protected routes for Customer, Owner, and Admin roles.

## Tech Stack
- **Frontend:** React, Vite, Tailwind CSS
- **Backend:** Python, FastAPI
- **Database:** PostgreSQL

## Project Structure
- `frontend/` — React web application
- `backend/` — FastAPI server, services, and automated tests
- `docker-compose.yml` — Containerized local setup
- `.env.example` — Environment variable template

## Running Locally
1. **Clone the repository:**
   ```bash
   git clone [https://github.com/Lohith-Chaitanya-Varma/reserva-sports-booking.git](https://github.com/Lohith-Chaitanya-Varma/reserva-sports-booking.git)
   cd reserva-sports-booking
