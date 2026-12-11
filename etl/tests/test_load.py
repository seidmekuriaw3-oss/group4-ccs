import uuid
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from etl.load import _dim_key, load_staging


class FakeCursor:
    rowcount = 1

    def __init__(self):
        self.statements = []

    def execute(self, query, values):
        self.statements.append((query, values))


def test_load_staging_uses_business_key_upsert_and_run_id():
    cursor = FakeCursor()
    run_id = uuid.uuid4()
    row = {
        "entity": "sales",
        "source_system": "oms",
        "source_record_id": "oms-event-1",
        "order_id": "order-1",
        "order_line_id": "1",
        "customer_id": "customer-1",
        "product_id": "product-1",
        "warehouse_id": "wh-1",
        "order_ts": datetime(2025, 1, 1, tzinfo=timezone.utc),
        "quantity": 2,
        "unit_price": Decimal("12.34"),
        "discount_amount": Decimal("1.00"),
        "currency_code": "USD",
        "source_updated_at": datetime(2025, 1, 1, tzinfo=timezone.utc),
        "ingested_at": datetime(2025, 1, 2, tzinfo=timezone.utc),
        "source_payload": {"order_id": "order-1"},
    }
    assert load_staging(cursor, run_id, [row]) == 1
    query, values = cursor.statements[0]
    assert "ON CONFLICT (source_system, order_id, order_line_id)" in query
    assert values[values.index(run_id)] == run_id
    assert values[-1] == '{"order_id": "order-1"}'


class FakeDimensionCursor:
    def __init__(self):
        names = [
            "customer_key",
            "first_name",
            "last_name",
            "email",
            "phone",
            "street_address",
            "city",
            "region",
            "postal_code",
            "country",
            "effective_from",
        ]
        self.description = [SimpleNamespace(name=name) for name in names]
        self.row = (
            42,
            "A",
            "Customer",
            "a@example.test",
            None,
            None,
            "Toronto",
            "ON",
            None,
            "CA",
            datetime(2018, 1, 1, tzinfo=timezone.utc),
        )
        self.query = ""

    def execute(self, query, values):
        self.query = query

    def fetchone(self):
        return self.row


def test_scd_dimension_lookup_does_not_fetch_infinite_effective_to():
    cursor = FakeDimensionCursor()
    row = {
        "source_system": "dms",
        "customer_id": "customer-42",
        "first_name": "A",
        "last_name": "Customer",
        "email": "a@example.test",
        "phone": None,
        "street_address": None,
        "city": "Toronto",
        "region": "ON",
        "postal_code": None,
        "country": "CA",
    }

    assert (
        _dim_key(cursor, "customers", row, datetime(2026, 1, 1, tzinfo=timezone.utc))
        == 42
    )
    assert "SELECT *" not in cursor.query
    assert "effective_to" not in cursor.query
