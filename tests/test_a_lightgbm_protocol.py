from __future__ import annotations

import unittest
from pathlib import Path

import pandas as pd

from alpha_research.evaluation.labels import make_forward_returns
from alpha_research.evaluation.lightgbm import LightGBMConfig, _purged_signal_end
from alpha_research.factor.catalog import load_seed_catalog
from alpha_research.factor.validation import FormulaConstraints, validate_formula


ROOT = Path(__file__).resolve().parents[1]


class AExperimentProtocolTests(unittest.TestCase):
    def test_seed_pool_contains_exactly_50_active_factors(self) -> None:
        factors = load_seed_catalog(
            ROOT / "experiment_inputs" / "A_seed_pool.json",
            active_only=True,
        )
        self.assertEqual(len(factors), 50)
        self.assertEqual(len({factor.factor_id for factor in factors}), 50)

    def test_all_50_formulas_pass_a_specific_window_limit(self) -> None:
        factors = load_seed_catalog(
            ROOT / "experiment_inputs" / "A_seed_pool.json",
            active_only=True,
        )
        a_constraints = FormulaConstraints(
            max_operators=15,
            max_rolling_window=1260,
        )
        rejected = {
            factor.factor_id: validate_formula(
                factor.formula,
                constraints=a_constraints,
                allow_static_sector=False,
            ).reasons
            for factor in factors
            if not validate_formula(
                factor.formula,
                constraints=a_constraints,
                allow_static_sector=False,
            ).accepted
        }
        self.assertEqual(rejected, {})

    def test_general_252_window_default_is_not_changed(self) -> None:
        self.assertEqual(FormulaConstraints().max_rolling_window, 252)

    def test_protocol_has_internal_tuning_oos_and_holdout_periods(self) -> None:
        config = LightGBMConfig()
        self.assertEqual(config.tuning_validation_start, "2013-01-02")
        self.assertEqual(config.tuning_validation_end, "2016-11-30")
        self.assertEqual(config.oos_start, "2017-01-03")
        self.assertEqual(config.oos_end, "2019-11-29")
        self.assertEqual(config.test_start, "2020-01-02")
        self.assertEqual(config.test_end, "2026-08-31")
        self.assertEqual(config.label_horizon, 20)
        self.assertEqual(config.purge_trading_days, 21)

    def test_purge_excludes_overlapping_forward_labels(self) -> None:
        dates = pd.bdate_range("2016-01-01", periods=80)
        next_start = str(dates[50].date())
        allowed_end = _purged_signal_end(dates, next_start, purge_trading_days=21)
        self.assertEqual(allowed_end, dates[28])

    def test_forward_return_uses_next_close_through_horizon_close(self) -> None:
        close = pd.DataFrame(
            {"A": [100.0 + i for i in range(25)]},
            index=pd.bdate_range("2020-01-01", periods=25),
        )
        forward = make_forward_returns(close, horizon=20)
        expected = close.iloc[21, 0] / close.iloc[1, 0] - 1.0
        self.assertAlmostEqual(forward.iloc[0, 0], expected)


if __name__ == "__main__":
    unittest.main()
