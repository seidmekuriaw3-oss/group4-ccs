"""Generate a skewed WMS warehouse feed."""

import argparse
from pathlib import Path

from etl.mocks.generate_common import emit, validate_rates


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
    warehouse_count = min(max(count, 4), 20)
    regions = ("NE", "NE", "NE", "SE", "MW", "W")
    rows = [
        {
            "entity": "warehouses",
            "warehouse_id": "wh-{0:03d}".format(index),
            "warehouse_name": "Warehouse {0}".format(index),
            "city": "Region {0}".format(regions[index % len(regions)]),
            "region": regions[index % len(regions)],
            "country": "US",
            "street_address": "{0} Main St".format(100 + index),
            "postal_code": "{0:05d}".format(10000 + index),
            "source_updated_at": "2018-01-01T00:00:00Z",
        }
        for index in range(warehouse_count)
    ]
    return emit(output, "wms", rows, seed, duplicate_rate, invalid_rate, late_rate)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("data/mock/wms.jsonl"))
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=40)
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
