"""
Foundation Setup Verification Test Suite
Tests basic FastAPI responsiveness, database connectivity, and required extensions.
"""
import pytest
from sqlalchemy import text
from app.core.config import settings

@pytest.mark.anyio
async def test_root_endpoint(client):
    """Test the root metadata endpoint."""
    res = await client.get("/")
    assert res.status_code == 200
    data = res.json()
    assert data["name"] == settings.PROJECT_NAME
    assert data["version"] == settings.VERSION
    assert "health" in data
    assert "api_v1" in data

@pytest.mark.anyio
async def test_health_endpoint_schema(client):
    """Test the /health endpoint contract."""
    res = await client.get("/health")
    assert res.status_code in [200, 503]
    data = res.json()
    assert "status" in data
    assert "version" in data
    assert "environment" in data
    assert "timestamp" in data
    assert "database" in data
    assert "status" in data["database"]

@pytest.mark.anyio
async def test_api_v1_health_endpoint(client):
    """Test the /api/v1/health endpoint."""
    res = await client.get("/api/v1/health")
    assert res.status_code in [200, 503]
    data = res.json()
    assert data["version"] == "2.11.0"
    assert "database" in data

@pytest.mark.anyio
async def test_database_extensions_functional(db_session):
    """Verify that PostgreSQL 16 extensions (btree_gist, pgcrypto) exist and work."""
    # 1. Query installed extensions
    res = await db_session.execute(
        text("SELECT extname FROM pg_extension WHERE extname IN ('btree_gist', 'pgcrypto');")
    )
    exts = [r[0] for r in res.fetchall()]
    assert "btree_gist" in exts, "btree_gist extension not installed!"
    assert "pgcrypto" in exts, "pgcrypto extension not installed!"

    # 2. Verify pgcrypto works
    hash_res = await db_session.execute(text("SELECT crypt('test_password', gen_salt('bf'));"))
    assert hash_res.scalar() is not None

    # 3. Verify btree_gist exclusion syntax works
    await db_session.execute(text(
        "CREATE TEMPORARY TABLE test_exclude (id int, val int, EXCLUDE USING gist (val WITH =));"
    ))

