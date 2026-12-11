"""Generate DMS customer/product and delivery feeds."""

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from etl.mocks.generate_common import emit, stamp, validate_rates


def generate(
    output: Path,
    count: int,
    seed: int,
    duplicate_rate: float,
    invalid_rate: float,
    late_rate: float,
    history_rate: float = 0.05,
) -> int:
    if count <= 0:
        raise ValueError("count must be positive")
    validate_rates(duplicate_rate, invalid_rate, late_rate, history_rate)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    customers = [
        {
            "entity": "customers",
            "customer_id": "customer-{0:06d}".format(index + 1),
            "first_name": "Customer",
            "last_name": "Person {0}".format(index + 1),
            "email": "customer{0}@example.test".format(index + 1),
            "phone": "+1-555-{0:04d}".format(index % 10000),
            "street_address": "{0} Market St".format(index + 1),
            "city": "Toronto" if index % 4 else "Vancouver",
            "region": "ON" if index % 4 else "BC",
            "country": "CA",
            "source_updated_at": "2018-01-01T00:00:00Z",
        }
        for index in range(count)
    ]
    products = [
        {
            "entity": "products",
            "product_id": "product-{0:04d}".format(index + 1),
            "sku": "SKU-{0:04d}".format(index + 1),
            "product_name": "Hot Product"
            if index == 0
            else "Product {0}".format(index + 1),
            "category": "Popular" if index == 0 else "General",
            "unit_price": "{0:.2f}".format(9.99 + index % 100),
            "source_updated_at": "2018-01-01T00:00:00Z",
        }
        for index in range(max(500, min(count, 5000)))
    ]
    deliveries = []
    for index in range(count):
        shipped = now - timedelta(days=index % 365)
        deliveries.append(
            {
                "entity": "deliveries",
                "delivery_id": "delivery-{0:08d}".format(index + 1),
                "order_id": "order-{0:08d}".format(index + 1),
                "order_line_id": "1",
                "attempt_no": 1,
                "carrier": "NorthStar" if index % 3 else "ParcelCo",
                "delivery_status": "delivered",
                "shipped_at": stamp(shipped),
                "delivered_at": stamp(shipped + timedelta(hours=12 + index % 72)),
                "delivery_fee": "5.00",
                "currency_code": "USD",
                "saga_id": "saga-{0:08d}".format(index + 1),
            }
        )
    customer_history = []
    for index, customer in enumerate(customers):
        if (index * 37 + seed) % 100 < history_rate * 100:
            update = dict(customer)
            update["last_name"] = "Updated Person {0}".format(index + 1)
            update["email"] = "updated{0}@example.test".format(index + 1)
            update["source_updated_at"] = stamp(now - timedelta(days=30))
            customer_history.append(update)
    return emit(
        output,
        "dms",
        customers + products + deliveries + customer_history,
        seed,
        duplicate_rate,
        invalid_rate,
        late_rate,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("data/mock/dms.jsonl"))
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--duplicate-rate", type=float, default=0.01)
    parser.add_argument("--invalid-rate", type=float, default=0.01)
    parser.add_argument("--late-rate", type=float, default=0.05)
    parser.add_argument("--history-rate", type=float, default=0.05)
    args = parser.parse_args()
    print(
        "generated_records={0}".format(
            generate(
                args.output,
                args.count,
                args.seed,
                args.duplicate_rate,
                args.invalid_rate,
                args.late_rate,
                args.history_rate,
            )
        )
    )


if __name__ == "__main__":
    main()
