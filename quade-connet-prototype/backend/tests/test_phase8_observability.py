"""
Phase 8 Verification Tests:
- GET /health returns 200
- GET /health/detailed returns 200 with database, redis, and s3 health checks
- GET /metrics exposes Prometheus text format metrics
- Production CORS settings do not allow wildcard '*'
"""

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

client = TestClient(app)


def test_health_and_detailed_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "healthy"

    rd = client.get("/health/detailed")
    assert rd.status_code == 200
    body = rd.json()
    assert body["status"] in ("healthy", "degraded")
    assert "database" in body["checks"]
    assert body["checks"]["database"]["status"] == "healthy"
    assert "redis" in body["checks"]
    assert "s3" in body["checks"]


def test_prometheus_metrics_exposed():
    # Trigger one request so counters/histograms populate
    client.get("/health/detailed")
    rm = client.get("/metrics")
    assert rm.status_code == 200
    assert "http_request" in rm.text or "process_" in rm.text


def test_cors_no_wildcards():
    assert "*" not in settings.BACKEND_CORS_ORIGINS
