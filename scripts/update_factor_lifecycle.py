from __future__ import annotations

import argparse
import json
from pathlib import Path

from alpha_research.factor.lifecycle import (
    OOSObservation,
    apply_oos_observation,
    load_lifecycle_record,
    save_lifecycle_record,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Append one post-birth OOS block to a factor lifecycle record."
    )
    parser.add_argument("--record", required=True, help="Existing lifecycle JSON record")
    parser.add_argument(
        "--observation",
        required=True,
        help="JSON file containing one OOSObservation",
    )
    parser.add_argument("--output", required=True, help="Updated lifecycle JSON path")
    args = parser.parse_args()

    observation_payload = json.loads(
        Path(args.observation).read_text(encoding="utf-8")
    )
    observation = OOSObservation(**observation_payload)
    record = load_lifecycle_record(args.record)
    updated = apply_oos_observation(record, observation)
    save_lifecycle_record(updated, args.output)
    print(
        json.dumps(
            {
                "factor_id": updated.factor_id,
                "previous_status": record.status,
                "new_status": updated.status,
                "observation_count": len(updated.observations),
                "output": args.output,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
