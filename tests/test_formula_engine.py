import numpy as np
import pandas as pd

from alpha_research.factor import formula_engine


def test_engine_evaluates_rank_formula_on_supplied_panel():
    index = pd.date_range("2020-01-01", periods=2, freq="B")
    columns = ["A", "B", "C", "D"]
    wide = {
        "close": pd.DataFrame(
            [[10.0, 20.0, 30.0, 40.0], [40.0, 30.0, 20.0, 10.0]],
            index=index,
            columns=columns,
        )
    }
    result = formula_engine.eval_formula("rank(close)", wide)
    assert np.allclose(result.iloc[0].to_numpy(), [0.0, 1 / 3, 2 / 3, 1.0])
    assert np.allclose(result.iloc[1].to_numpy(), [1.0, 2 / 3, 1 / 3, 0.0])


def test_static_sector_operators_are_blocked_by_default():
    accepted, reasons = formula_engine.check_whitelist("rank_sector(close)")
    assert not accepted
    assert any("point-in-time" in reason for reason in reasons)


def test_static_sector_operator_can_only_be_explicitly_enabled():
    accepted, reasons = formula_engine.check_whitelist(
        "rank_sector(close)", allow_static_sector=True
    )
    assert accepted
    assert not reasons
