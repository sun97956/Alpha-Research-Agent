from alpha_research.factor.validation import (
    FormulaConstraints,
    validate_formula,
)


def test_valid_formula_passes():
    result = validate_formula("rank(close / delay(close, 5) - 1)")
    assert result.accepted
    assert result.operator_count == 2


def test_unknown_operator_is_rejected():
    result = validate_formula("mystery(close)")
    assert not result.accepted
    assert any("mystery" in reason for reason in result.reasons)


def test_operator_count_limit_is_enforced():
    result = validate_formula(
        "rank(abs(log(close)))",
        constraints=FormulaConstraints(max_operators=2),
    )
    assert not result.accepted
    assert any("operator count" in reason for reason in result.reasons)


def test_rolling_window_limit_is_enforced():
    result = validate_formula(
        "ts_mean(close, 253)",
        constraints=FormulaConstraints(max_rolling_window=252),
    )
    assert not result.accepted
    assert any("exceeds limit" in reason for reason in result.reasons)


def test_static_sector_formula_is_rejected_by_default():
    result = validate_formula("rank_sector(close)")
    assert not result.accepted
    assert any("point-in-time" in reason for reason in result.reasons)


def test_static_sector_formula_requires_explicit_opt_in():
    result = validate_formula("rank_sector(close)", allow_static_sector=True)
    assert result.accepted
