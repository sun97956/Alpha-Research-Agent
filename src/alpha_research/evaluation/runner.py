"""Run a formula through the deterministic factor engine and evaluator."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from alpha_research.evaluation.labels import make_forward_returns
from alpha_research.evaluation.metrics import evaluate_factor
from alpha_research.factor import formula_engine as engine


def evaluate_formula(
    formula: str,
    data_dir: str | Path,
    load_end: str,
    start_date: str,
    end_date: str,
    horizon: int = 20,
    min_cross_section: int = 30,
    hac_lags: int = 20,
    expected_direction: int = 1,
    allow_static_sector: bool = False,
) -> dict[str, Any]:
    """Evaluate one approved formula on a historical date range.

    Formula features are calculated using membership-masked point-in-time
    fields. Labels use unmasked raw close prices from the same source panel.
    Static sector operators are disabled unless explicitly opted into.
    """
    engine.configure(
        data_dir=data_dir,
        load_end=load_end,
        allow_static_sector=allow_static_sector,
    )
    approved, reasons = engine.check_whitelist(formula)
    if not approved:
        raise ValueError("formula rejected: " + "; ".join(reasons))

    wide = engine.load_wide(include_raw_close=True)
    raw_close = wide.pop("raw_close")
    factor = engine.eval_formula(formula, wide)
    forward_returns = make_forward_returns(raw_close, horizon=horizon)

    summary = evaluate_factor(
        factor=factor,
        forward_returns=forward_returns,
        universe_close=wide["close"],
        start_date=start_date,
        end_date=end_date,
        min_cross_section=min_cross_section,
        hac_lags=hac_lags,
        expected_direction=expected_direction,
    )
    return {
        "formula": formula,
        "formula_sha256": hashlib.sha256(formula.encode("utf-8")).hexdigest(),
        "data_dir": str(Path(data_dir).resolve()),
        "load_end": load_end,
        "evaluation_start": start_date,
        "evaluation_end": end_date,
        "label": f"close(t+{horizon + 1}) / close(t+1) - 1",
        "label_horizon_trading_days": horizon,
        "metrics": summary.to_dict(),
    }


def save_evaluation(result: dict[str, Any], output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return path



def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate one factor formula with the deterministic engine."
    )
    parser.add_argument("--formula", required=True, help="Factor expression")
    parser.add_argument(
        "--data-dir",
        required=True,
        help="Directory containing panel Parquet files",
    )
    parser.add_argument(
        "--load-end",
        required=True,
        help="Inclusive data loading cutoff, YYYY-MM-DD",
    )
    parser.add_argument("--start-date", required=True, help="First signal date to evaluate")
    parser.add_argument("--end-date", required=True, help="Last signal date to evaluate")
    parser.add_argument("--horizon", type=int, default=20)
    parser.add_argument("--min-cross-section", type=int, default=30)
    parser.add_argument("--hac-lags", type=int, default=20)
    parser.add_argument("--expected-direction", type=int, choices=(-1, 1), default=1)
    parser.add_argument("--allow-static-sector", action="store_true")
    parser.add_argument("--output", default="results/factor_evaluation.json")
    args = parser.parse_args()

    result = evaluate_formula(
        formula=args.formula,
        data_dir=args.data_dir,
        load_end=args.load_end,
        start_date=args.start_date,
        end_date=args.end_date,
        horizon=args.horizon,
        min_cross_section=args.min_cross_section,
        hac_lags=args.hac_lags,
        expected_direction=args.expected_direction,
        allow_static_sector=args.allow_static_sector,
    )
    output = save_evaluation(result, args.output)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"Saved evaluation: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
