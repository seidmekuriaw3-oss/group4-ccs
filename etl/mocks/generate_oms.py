"""Generate a skewed OMS order-line feed."""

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
) -> int:
    if count <= 0:
        raise ValueError("count must be positive")
    validate_rates(duplicate_rate, invalid_rate, late_rate)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    rows = []
    for index in range(count):
        order_time = now - timedelta(days=index % 365, minutes=index % 1440)
        rows.append(
            {
                "entity": "sales",
                "order_id": "order-{0:08d}".format(index + 1),
                "order_line_id": "1",
                "customer_id": "customer-{0:06d}".format(index % 1000 + 1),
                "product_id": "product-{0:04d}".format(
                    (0 if index % 5 == 0 else index % 500) + 1
                ),
                "warehouse_id": "wh-{0:03d}".format(index % 20),
                "order_ts": stamp(order_time),
                "quantity": 1 + index % 8,
                "unit_price": "{0:.2f}".format(9.99 + index % 30),
                "discount_amount": "0.00",
                "currency_code": "USD",
                "saga_id": "saga-{0:08d}".format(index + 1),
            }
        )
    return emit(output, "oms", rows, seed, duplicate_rate, invalid_rate, late_rate)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("data/mock/oms.jsonl"))
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=41)
    parser.add_argument("--duplicate-rate", type=float, default=0.01)
    parser.add_argument("--invalid-rate", type=float, default=0.01)
    parser.add_argument("--late-rate", type=float, default=0.05)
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
            )
        )
    )


if __name__ == "__main__":
    main()
