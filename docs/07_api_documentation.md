# API documentation

The FastAPI application serves the dashboard and read-only API on the same
origin. OpenAPI documentation is available at `/docs` and `/openapi.json`.

## Authentication and authorization

The API does not implement application-level authentication. It relies on a
database reporting login assigned to an appropriate role. Deployments must
place network authentication/authorization in front of the service when
exposed outside a trusted network.

## Common query rules

- `start_date`/`end_date`: ISO dates.
- Reversed ranges return `422`.
- Default date window is the previous 30 days ending today.
- `currency_code` must be three uppercase letters.
- Summary limits are bounded to 500; customer limit is 1-100.

## Endpoints

| Method/path | Purpose |
|---|---|
| `GET /` | Static dashboard |
| `GET /api/health/live` | Process liveness |
| `GET /api/health` | Database readiness and pipeline health |
| `GET /api/health/pipelines?stale_after_minutes=15` | Pipeline freshness |
| `GET /api/analytics/overview` | Metrics plus pipeline health |
| `GET /api/analytics/customers?limit=10` | Masked customer records |
| `GET /api/sales/summary` | Daily sales aggregates |
| `GET /api/deliveries/summary` | Daily delivery aggregates |
| `GET /api/metrics` | KPI totals by currency |

## Response shapes

Sales and delivery summaries return `start_date`, `end_date`, and `items`.
Metrics returns `start_date`, `end_date`, `sales`, and `deliveries`.
Overview returns `generated_at`, `metrics`, and `pipelines`.
Masked customers return `items`.

The masked customer item fields are:

```json
{
  "customer_key": 42,
  "customer_label": "Customer-42",
  "email_masked": "a***@example.test",
  "phone_masked": "***1234",
  "city": "Toronto",
  "region": "ON",
  "country": "CA"
}
```

## Error contract

Analytics service errors are JSON:

```json
{
  "contract": "C8",
  "version": "1.0.0",
  "error": {
    "code": "C8-006",
    "message": "Database unavailable",
    "retryable": true,
    "request_id": "<uuid>"
  }
}
```

Every HTTP response receives `X-Request-ID`.

## Local run

```powershell
$env:PGHOST = "127.0.0.1"
$env:PGPORT = "55432"
$env:PGDATABASE = "ccs"
$env:DASHBOARD_DB_USER = "<reporting login>"
$env:DASHBOARD_DB_PASSWORD = "<reporting password>"
python -m uvicorn dashboard.backend.main:app --host 127.0.0.1 --port 8000
```

Do not use the bootstrap account for the dashboard.