from datetime import date

from fastapi.testclient import TestClient

from dashboard.backend.main import app
from dashboard.backend.services import analytics_service
from dashboard.backend.services.analytics_service import AnalyticsServiceError

client = TestClient(app)


def test_sales_endpoint_rejects_reversed_date_range() -> None:
    response = client.get(
        "/api/sales/summary",
        params={"start_date": "2025-04-02", "end_date": "2025-04-01"},
    )

    assert response.status_code == 422
    assert "start_date" in response.json()["detail"]


def test_masked_customer_endpoint_uses_only_masked_view_fields(monkeypatch) -> None:
    monkeypatch.setattr(
        analytics_service,
        "get_masked_customers",
        lambda limit: [
            {
                "customer_key": 42,
                "customer_label": "Customer-42",
                "email_masked": "a***@example.test",
                "phone_masked": "***1234",
                "city": "Toronto",
                "region": "ON",
                "country": "CA",
            }
        ][:limit],
    )

    response = client.get("/api/analytics/customers?limit=1")

    assert response.status_code == 200
    customer = response.json()["items"][0]
    assert customer["email_masked"] == "a***@example.test"
    assert customer["phone_masked"] == "***1234"
    assert "email" not in customer
    assert "phone" not in customer
    assert "street_address" not in customer


def test_customer_history_endpoint_returns_only_scd2_metadata(monkeypatch) -> None:
    monkeypatch.setattr(
        analytics_service,
        "get_customer_history",
        lambda customer_key: [
            {
                "customer_key": customer_key,
                "effective_from": "2024-01-01T00:00:00Z",
                "effective_to": "2025-01-01T00:00:00Z",
                "is_current": False,
            }
        ],
    )

    response = client.get("/api/analytics/customers/42/history")

    assert response.status_code == 200
    history = response.json()["items"][0]
    assert history["effective_from"] == "2024-01-01T00:00:00Z"
    assert history["is_current"] is False
    assert "email" not in history
    assert "phone" not in history
    assert "street_address" not in history


def test_customer_history_service_uses_metadata_only_function(monkeypatch) -> None:
    captured = {}

    def capture_fetch(sql: str, params: tuple) -> list[dict]:
        captured["sql"] = sql
        captured["params"] = params
        return []

    monkeypatch.setattr(analytics_service, "_fetch_all", capture_fetch)

    analytics_service.get_customer_history(42)

    assert "ccs.get_customer_history" in captured["sql"]
    assert "effective_to::text" in captured["sql"]
    assert "dim_customer" not in captured["sql"]
    assert "email" not in captured["sql"]
    assert "phone" not in captured["sql"]
    assert captured["params"] == (42,)


def test_customer_history_service_normalizes_infinite_end(monkeypatch) -> None:
    monkeypatch.setattr(
        analytics_service,
        "_fetch_all",
        lambda sql, params: [
            {
                "customer_key": 42,
                "effective_from": "2024-01-01T00:00:00Z",
                "effective_to": "9999-12-31T23:59:59.999999Z",
                "is_current": True,
            }
        ],
    )

    history = analytics_service.get_customer_history(42)

    assert history[0]["effective_to"] == "infinity"


def test_metrics_include_comparable_previous_period(monkeypatch) -> None:
    calls = []

    def capture_rows(start: date, end: date) -> dict:
        calls.append((start, end))
        return {"sales": [], "deliveries": []}

    monkeypatch.setattr(analytics_service, "_metric_rows", capture_rows)

    metrics = analytics_service.get_metrics(
        date(2026, 1, 10),
        date(2026, 1, 20),
    )

    assert calls == [
        (date(2026, 1, 10), date(2026, 1, 20)),
        (date(2025, 12, 30), date(2026, 1, 9)),
    ]
    assert metrics["previous"]["start_date"] == "2025-12-30"
    assert metrics["previous"]["end_date"] == "2026-01-09"


def test_service_errors_return_contract_code_and_request_id(monkeypatch) -> None:
    def raise_unavailable(limit: int) -> list[dict]:
        if limit != 10:
            return []
        raise AnalyticsServiceError(503, "C8-006", "Database unavailable")

    monkeypatch.setattr(analytics_service, "get_masked_customers", raise_unavailable)

    response = client.get("/api/analytics/customers")

    assert response.status_code == 503
    assert response.headers["x-request-id"] == response.json()["error"]["request_id"]
    assert response.json()["contract"] == "C8"
    assert response.json()["error"]["code"] == "C8-006"


def test_demo_login_me_and_logout(monkeypatch) -> None:
    monkeypatch.setenv("DASHBOARD_AUTH_ENABLED", "true")
    monkeypatch.setenv("DASHBOARD_AUTH_SECRET", "test-only-local-secret")
    monkeypatch.setenv("DASHBOARD_DEMO_USERNAME", "demo")
    monkeypatch.setenv("DASHBOARD_DEMO_PASSWORD", "demo-password")
    monkeypatch.setenv("DASHBOARD_DEMO_ROLE", "Executive")
    monkeypatch.setenv("DASHBOARD_AUTH_COOKIE_SECURE", "false")

    login = client.post(
        "/api/auth/login",
        json={"username": "demo", "password": "demo-password"},
    )
    assert login.status_code == 200
    assert login.json()["authenticated"] is True
    assert login.json()["role"] == "Executive"
    assert login.json()["token"]

    session = client.get("/api/auth/me")
    assert session.status_code == 200
    assert session.json()["authenticated"] is True
    assert session.json()["user"] == "demo"

    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert logout.json()["authenticated"] is False
    assert client.get("/api/auth/me").json()["authenticated"] is False


def test_bearer_token_is_supported(monkeypatch) -> None:
    monkeypatch.setenv("DASHBOARD_AUTH_ENABLED", "true")
    monkeypatch.setenv("DASHBOARD_AUTH_SECRET", "test-only-bearer-secret")
    monkeypatch.setenv("DASHBOARD_DEMO_USERNAME", "demo")
    monkeypatch.setenv("DASHBOARD_DEMO_PASSWORD", "demo-password")
    monkeypatch.setenv("DASHBOARD_DEMO_ROLE", "Analyst")

    login = client.post(
        "/api/auth/login",
        json={"username": "demo", "password": "demo-password"},
    )
    token = login.json()["token"]
    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["role"] == "Analyst"


def test_pipeline_runs_endpoint_returns_safe_run_metadata(monkeypatch) -> None:
    monkeypatch.setattr(
        analytics_service,
        "get_pipeline_runs",
        lambda limit: [
            {
                "run_id": "00000000-0000-4000-8000-000000000001",
                "pipeline_name": "group4_ccs",
                "source_system": "oms",
                "status": "succeeded",
                "rows_extracted": 10,
                "rows_loaded": 10,
                "quality_error_count": 0,
                "quarantined_row_count": 0,
            }
        ][:limit],
    )

    response = client.get("/api/health/runs?limit=1")

    assert response.status_code == 200
    assert response.json()["items"][0]["pipeline_name"] == "group4_ccs"
    assert "watermark_value" not in response.json()["items"][0]
