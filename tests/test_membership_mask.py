import pandas as pd

from alpha_research.factor.formula_engine import build_membership_mask


def test_open_ended_membership_interval_remains_eligible():
    dates = pd.date_range("2020-01-01", periods=4, freq="B")
    close = pd.DataFrame({101: [10.0, 11.0, 12.0, 13.0]}, index=dates)
    intervals = pd.DataFrame(
        {
            "permno": [101],
            "start_date": [pd.Timestamp("2020-01-02")],
            "end_date": [pd.NaT],
        }
    )
    mask = build_membership_mask(close, intervals)
    assert mask[101].tolist() == [False, True, True, True]


def test_closed_membership_interval_excludes_dates_after_end():
    dates = pd.date_range("2020-01-01", periods=4, freq="B")
    close = pd.DataFrame({101: [10.0, 11.0, 12.0, 13.0]}, index=dates)
    intervals = pd.DataFrame(
        {
            "permno": [101],
            "start_date": [pd.Timestamp("2020-01-01")],
            "end_date": [pd.Timestamp("2020-01-02")],
        }
    )
    mask = build_membership_mask(close, intervals)
    assert mask[101].tolist() == [True, True, False, False]
