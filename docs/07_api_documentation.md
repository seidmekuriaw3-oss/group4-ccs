# API documentation

The FastAPI application serves the dashboard and read-only API on the same
origin. OpenAPI documentation is available at `/docs` and `/openapi.json`.

## Authentication and authorization

The dashboard has optional signed local/demo authentication. It is not a
production identity provider. Set `DASHBOARD_AUTH_ENABLED=true` in an
untracked `.env`, configure a unique local secret and demo credentials, and
restart Uvicorn. The login endpoint issues an HMAC-signed bearer token and an
HttpOnly session cookie. `/api/auth/me` accepts either the cookie or
`Authorization: Bearer <token>`.

Database analytics remain read-only and use a separate reporting login assigned
to an appropriate role. Deployments exposed beyond a trusted network must use
an approved identity provider and network controls.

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
| `GET /api/health/runs?limit=20` | Safe ETL run and quality summary |
| `GET /api/analytics/overview` | Metrics plus pipeline health |
| `GET /api/analytics/customers?limit=10` | Masked customer records |
| `GET /api/sales/summary` | Daily sales aggregates |
| `GET /api/deliveries/summary` | Daily delivery aggregates |
| `GET /api/metrics` | KPI totals by currency |
| `POST /api/auth/login` | Local/demo login |
| `GET /api/auth/me` | Current signed session |
| `POST /api/auth/logout` | Clear session cookie |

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
$env:DASHBOARD_AUTH_ENABLED = "true"
$env:DASHBOARD_DEMO_USERNAME = "demo"
$env:DASHBOARD_DEMO_PASSWORD = "change-me-local-demo-only"
$env:DASHBOARD_AUTH_SECRET = "<unique random local secret>"
python -m uvicorn dashboard.backend.main:app --host 127.0.0.1 --port 8000
```

Do not use the bootstrap account for the dashboard.

The example `.env` uses `change-me-local-demo-only` only as a local demo
placeholder. Replace it with a unique local value and never reuse it for
production.