from alpha_research.evaluation.lifecycle_validation import (
    append_validation_observations,
    observation_from_summary,
)
from alpha_research.evaluation.metrics import EvaluationSummary
from alpha_research.factor.lifecycle import FactorLifecycleRecord


def summary(
    *,
    mean_rank_ic=-0.01,
    directional_mean_rank_ic=0.01,
    hac_tstat=-2.5,
    positive_ratio=0.75,
    coverage=0.95,
    n_valid_days=230,
):
    return EvaluationSummary(
        start_date="2017-01-03",
        end_date="2017-12-29",
        n_valid_days=n_valid_days,
        mean_rank_ic=mean_rank_ic,
        rank_ic_std=0.02,
        icir=-0.5,
        directional_icir=0.5,
        hac_tstat=hac_tstat,
        hac_lags=20,
        positive_ic_day_rate=1.0 - positive_ratio,
        directional_mean_rank_ic=directional_mean_rank_ic,
        directional_positive_ic_day_rate=positive_ratio,
        mean_cross_section_size=450.0,
        coverage=coverage,
        expected_direction=-1,
    )


def born(expected_direction=-1):
    return FactorLifecycleRecord(
        factor_id="F-01",
        formula="rank(close / delay(close, 5) - 1)",
        born_at="2016-12-31T00:00:00+00:00",
        birth_period_end="2016-12-31",
        expected_direction=expected_direction,
    )


def test_observation_converts_metrics_to_predeclared_direction():
    item = observation_from_summary(
        "2017", "2017-01-01", "2017-12-31", summary(), expected_direction=-1
    )
    assert item is not None
    assert item.mean_rank_ic == 0.01
    assert item.hac_t_stat == 2.5
    assert item.positive_day_ratio == 0.75
    assert item.coverage == 0.95
    assert item.trading_days == 230


def test_three_annual_validation_blocks_activate_factor():
    periods = [
        (year, f"{year}-01-01", f"{year}-12-31", summary())
        for year in ("2017", "2018", "2019")
    ]
    updated, skipped = append_validation_observations(born(), periods)
    assert not skipped
    assert updated.status == "ACTIVE"
    assert [item.period_id for item in updated.observations] == [
        "2017", "2018", "2019"
    ]


def test_validation_replay_is_idempotent_and_changed_replay_is_rejected():
    original_periods = [
        ("2017", "2017-01-01", "2017-12-31", summary())
    ]
    updated, _ = append_validation_observations(born(), original_periods)
    replayed, skipped = append_validation_observations(updated, original_periods)
    assert replayed == updated
    assert skipped == ("2017",)

    changed = [
        ("2017", "2017-01-01", "2017-12-31", summary(directional_mean_rank_ic=0.02))
    ]
    try:
        append_validation_observations(updated, changed)
    except ValueError as exc:
        assert "different OOS metrics" in str(exc)
    else:
        raise AssertionError("changed evidence for an existing period must be rejected")


def test_empty_period_is_skipped():
    item = observation_from_summary(
        "2017", "2017-01-01", "2017-12-31", summary(n_valid_days=0), -1
    )
    assert item is None
