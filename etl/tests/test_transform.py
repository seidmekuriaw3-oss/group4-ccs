from datetime import datetime, timezone
from decimal import Decimal

from etl.transform import scd2_change, staged_natural_key_count, transform


def _sale(**changes):
    row = {
        "entity": "sales",
        "source_system": "oms",
        "source_record_id": "oms-1",
        "ingested_at": "2025-01-01T00:00:00Z",
        "source_updated_at": "2025-01-01T00:00:00Z",
        "order_id": "order-1",
        "order_line_id": "1",
        "customer_id": "customer-1",
        "product_id": "product-1",
        "warehouse_id": "wh-1",
        "order_ts": "2025-01-01T00:00:00Z",
        "quantity": 2,
        "unit_price": "10.105",
        "discount_amount": "1.00",
        "currency_code": "USD",
    }
    row.update(changes)
    return row


def test_transform_normalizes_exact_money_and_timezone():
    result = transform([_sale()])
    assert not result.rejected
    assert result.accepted[0]["unit_price"] == Decimal("10.11")
    assert result.accepted[0]["order_ts"].tzinfo == timezone.utc


def test_transform_rejects_bad_currency_and_duplicate_natural_key():
    result = transform(
        [
            _sale(),
            _sale(source_record_id="oms-2"),
            _sale(source_record_id="oms-3", currency_code="usd"),
        ]
    )
    assert len(result.accepted) == 1
    assert len(result.rejected) == 2
    assert "duplicate natural key" in result.rejected[0]["reason"]


def test_transform_rejects_fractional_quantity_and_non_ascii_currency():
    result = transform(
        [
            _sale(quantity=1.5),
            _sale(source_record_id="oms-2", currency_code="€UR"),
        ]
    )
    assert not result.accepted
    assert len(result.rejected) == 2


def test_scd2_change_classifies_stale_and_new_versions():
    current = {
        "name": "old",
        "effective_from": datetime(2025, 1, 2, tzinfo=timezone.utc),
    }
    assert (
        scd2_change(
            current,
            {"name": "new", "source_updated_at": "2025-01-01T00:00:00Z"},
            ("name",),
        )
        == "stale"
    )
    assert (
        scd2_change(
            current,
            {"name": "new", "source_updated_at": "2025-01-03T00:00:00Z"},
            ("name",),
        )
        == "new_version"
    )


def test_transform_accepts_non_monetary_dimensions():
    common = {
        "source_record_id": "dms-1",
        "ingested_at": "2025-01-01T00:00:00Z",
        "source_updated_at": "2025-01-01T00:00:00Z",
    }
    customer = {
        **common,
        "entity": "customers",
        "source_system": "dms",
        "customer_id": "customer-1",
        "email": "c@example.test",
    }
    warehouse = {
        **common,
        "entity": "warehouses",
        "source_system": "wms",
        "warehouse_id": "wh-1",
        "warehouse_name": "Warehouse 1",
    }
    result = transform([customer, warehouse])
    assert len(result.accepted) == 2
    assert not result.rejected


def test_transform_accepts_delivery_attempt_number_as_integer():
    delivery = {
        "entity": "deliveries",
        "source_system": "dms",
        "source_record_id": "dms-delivery-1",
        "ingested_at": "2025-01-01T00:00:00Z",
        "delivery_id": "delivery-1",
        "order_id": "order-1",
        "order_line_id": "1",
        "attempt_no": 1,
        "delivery_status": "delivered",
        "delivery_fee": "5.00",
        "currency_code": "USD",
    }
    result = transform([delivery])
    assert len(result.accepted) == 1
    assert not result.rejected


def test_transform_preserves_ordered_dimension_history_but_rejects_replays():
    base = {
        "entity": "customers",
        "source_system": "dms",
        "source_record_id": "dms-1",
        "ingested_at": "2025-01-01T00:00:00Z",
        "source_updated_at": "2018-01-01T00:00:00Z",
        "customer_id": "customer-1",
        "last_name": "Original",
    }
    update = {
        **base,
        "source_record_id": "dms-2",
        "ingested_at": "2025-01-02T00:00:00Z",
        "source_updated_at": "2024-12-01T00:00:00Z",
        "last_name": "Updated",
    }
    result = transform([base, update, update])
    assert len(result.accepted) == 2
    assert len(result.rejected) == 1
    assert staged_natural_key_count(result.accepted) == 1
