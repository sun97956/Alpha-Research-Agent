"""Label construction with explicit signal timing and label maturity."""
from __future__ import annotations

import pandas as pd


def make_forward_returns(raw_close: pd.DataFrame, horizon: int = 20) -> pd.DataFrame:
    """Return close(t+horizon+1) / close(t+1) - 1.

    The factor signal is assumed to be formed after the close on date t.
    The return therefore starts at the next trading day's close and ends
    at the close horizon trading days after that starting point.

    raw_close must not be masked by future index membership. Point-in-time
    membership is applied to signal eligibility/features, not to future labels.
    """
    if horizon < 1:
        raise ValueError("horizon must be at least 1")
    if not isinstance(raw_close, pd.DataFrame):
        raise TypeError("raw_close must be a pandas DataFrame")
    if not raw_close.index.is_monotonic_increasing:
        raw_close = raw_close.sort_index()
    return raw_close.shift(-(horizon + 1)).div(raw_close.shift(-1)).sub(1.0)
