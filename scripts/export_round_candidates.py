#!/usr/bin/env python3
"""Export accepted and evaluated candidates for a manual factor-pool freeze."""
from __future__ import annotations

import argparse

from alpha_research.factor.pool_export import export_candidate_pool_report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export a research-round ledger as a reviewable candidate pool."
    )
    parser.add_argument("--ledger", required=True, help="Round ledger.jsonl path")
    parser.add_argument(
        "--output",
        required=True,
        help="Output JSON path for manual pool review/freeze",
    )
    args = parser.parse_args()

    output = export_candidate_pool_report(args.ledger, args.output)
    print(f"Candidate report written to: {output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
