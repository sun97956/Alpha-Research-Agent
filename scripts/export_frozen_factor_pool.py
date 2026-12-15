from __future__ import annotations

import argparse
from pathlib import Path

from alpha_research.factor.lifecycle import (
    export_frozen_pool,
    load_lifecycle_record,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export ACTIVE factor lifecycle records as a frozen JSON pool."
    )
    parser.add_argument(
        "--records-dir",
        required=True,
        help="Directory containing factor lifecycle JSON records",
    )
    parser.add_argument("--output", required=True, help="Output frozen factor-pool JSON")
    args = parser.parse_args()

    record_paths = sorted(
        path
        for path in Path(args.records_dir).glob("*.json")
        if path.name != "initialization_report.json"
    )
    if not record_paths:
        raise SystemExit(f"No lifecycle JSON records found in {args.records_dir}")
    records = [load_lifecycle_record(path) for path in record_paths]
    destination = export_frozen_pool(records, args.output)
    print(f"Exported ACTIVE factors from {len(records)} records to {destination}")


if __name__ == "__main__":
    main()
