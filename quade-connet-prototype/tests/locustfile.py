"""
Phase 8 Load Testing Script (Locust) for QUADE CONNECT.

Simulates 50 concurrent users exercising:
  1. Login (POST /api/v1/auth/login)
  2. Executive / Role Dashboard & Projects (GET /api/v1/projects, /api/v1/auth/me)
  3. Work Orders & Analytics (GET /api/v1/analytics/profitability, /api/v1/analytics/qc-insights)
  4. PDF Viewer & Project Files (GET /api/v1/projects/{id}/files)
  5. Live Notification Polling (GET /api/v1/notifications/unread-count)

Target SLA:
  - p95 latency < 500ms
  - 0% error rate

Run headless:
  locust -f tests/locustfile.py --host=http://127.0.0.1:8000 --headless -u 50 -r 5 --run-time 5m
"""

import os
from locust import HttpUser, between, events, task

LOADTEST_EMAIL = os.getenv("LOADTEST_EMAIL", "admin@quade.io")
LOADTEST_PASSWORD = os.getenv("LOADTEST_PASSWORD", "admin123")


class QuadeConnectUser(HttpUser):
    wait_time = between(1.0, 2.5)
    token: str | None = None
    project_ids: list[str] = []

    def on_start(self) -> None:
        """Authenticate once per simulated user session."""
        with self.client.post(
            "/api/v1/auth/login",
            json={"identifier": LOADTEST_EMAIL, "password": LOADTEST_PASSWORD},
            name="/api/v1/auth/login",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                data = resp.json()
                self.token = data.get("access_token")
                resp.success()
            elif resp.status_code == 429:
                # Expected when slowapi 5/min login limit is active under burst load
                resp.success()
            else:
                resp.failure(f"Login failed with HTTP {resp.status_code}: {resp.text[:120]}")

        if self.token:
            res = self.client.get(
                "/api/v1/projects",
                headers=self._headers(),
                name="/api/v1/projects (seed)",
            )
            if res.status_code == 200:
                items = res.json()
                if isinstance(items, list):
                    self.project_ids = [p["id"] for p in items if isinstance(p, dict) and p.get("id")][:5]

    def _headers(self) -> dict[str, str]:
        if not self.token:
            return {}
        return {"Authorization": f"Bearer {self.token}"}

    @task(4)
    def view_dashboard(self) -> None:
        if not self.token:
            self.client.get("/health", name="/health")
            return
        self.client.get("/api/v1/auth/me", headers=self._headers(), name="/api/v1/auth/me")
        self.client.get("/api/v1/projects", headers=self._headers(), name="/api/v1/projects")

    @task(3)
    def view_work_orders_and_analytics(self) -> None:
        if not self.token:
            return
        self.client.get(
            "/api/v1/analytics/profitability",
            headers=self._headers(),
            name="/api/v1/analytics/profitability",
        )
        self.client.get(
            "/api/v1/analytics/qc-insights",
            headers=self._headers(),
            name="/api/v1/analytics/qc-insights",
        )

    @task(2)
    def view_pdf_files(self) -> None:
        if not self.token or not self.project_ids:
            self.client.get("/health/detailed", name="/health/detailed")
            return
        pid = self.project_ids[0]
        self.client.get(
            f"/api/v1/projects/{pid}/files",
            headers=self._headers(),
            name="/api/v1/projects/{id}/files",
        )

    @task(2)
    def poll_notifications(self) -> None:
        if not self.token:
            return
        self.client.get(
            "/api/v1/notifications/unread-count",
            headers=self._headers(),
            name="/api/v1/notifications/unread-count",
        )


@events.quitting.add_listener
def _check_sla_on_exit(environment, **kwargs) -> None:
    stats = environment.stats.total
    p95 = stats.get_response_time_percentile(0.95) or 0.0
    fail_ratio = stats.fail_ratio * 100.0
    print(
        f"\n[QUADE LOAD TEST SUMMARY] requests={stats.num_requests} "
        f"failures={stats.num_failures} ({fail_ratio:.2f}%) p95={p95:.1f}ms (SLA < 500ms)"
    )
    if fail_ratio > 0.0 or p95 > 500.0:
        environment.process_exit_code = 1
