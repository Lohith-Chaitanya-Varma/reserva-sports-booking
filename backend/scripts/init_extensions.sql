-- ==============================================================================
-- RESERVA PostgreSQL Extension Initialization Script
-- Executed on fresh PostgreSQL container startup (/docker-entrypoint-initdb.d)
-- ==============================================================================

-- 1. Enable btree_gist extension for PostgreSQL exclusion constraints (GiST index)
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- 2. Enable pgcrypto extension for cryptographic operations and UUID generation
CREATE EXTENSION IF NOT EXISTS pgcrypto;

