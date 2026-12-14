from alpha_research.factor.lifecycle import (
    FactorLifecycleRecord,
    LifecyclePolicy,
    OOSObservation,
    apply_oos_observation,
    export_frozen_pool,
    load_lifecycle_record,
    save_lifecycle_record,
)


def obs(period, start, end, ic, t=2.2, coverage=0.95, days=80):
    return OOSObservation(
        period_id=period,
        period_start=start,
        period_end=end,
        mean_rank_ic=ic,
        hac_t_stat=t,
        positive_day_ratio=0.55 if ic > 0 else 0.45,
        coverage=coverage,
        trading_days=days,
    )


def born():
    return FactorLifecycleRecord(
        factor_id="F-01",
        formula="rank(close / delay(close, 5) - 1)",
        born_at="2020-01-01T00:00:00+00:00",
        birth_period_end="2019-12-31",
    )


def test_activation_requires_multiple_post_birth_oos_blocks():
    policy = LifecyclePolicy()
    record = born()
    record = apply_oos_observation(record, obs("2020H1", "2020-01-01", "2020-06-30", 0.01), policy)
    assert record.status == "PROVISIONAL"
    record = apply_oos_observation(record, obs("2020H2", "2020-07-01", "2020-12-31", 0.008), policy)
    assert record.status == "PROVISIONAL"
    record = apply_oos_observation(record, obs("2021H1", "2021-01-01", "2021-06-30", 0.006), policy)
    assert record.status == "ACTIVE"
    assert record.transition_history[-1]["reason"] == "minimum_multi_period_oos_evidence_met"


def test_one_negative_period_moves_active_factor_to_watch():
    record = born()
    for item in [
        obs("2020H1", "2020-01-01", "2020-06-30", 0.01),
        obs("2020H2", "2020-07-01", "2020-12-31", 0.008),
        obs("2021H1", "2021-01-01", "2021-06-30", 0.006),
    ]:
        record = apply_oos_observation(record, item)
    record = apply_oos_observation(
        record, obs("2021H2", "2021-07-01", "2021-12-31", -0.01, t=-2.5)
    )
    assert record.status == "WATCH"


def test_repeated_negative_oos_blocks_quarantine_then_retire():
    record = born()
    for item in [
        obs("2020H1", "2020-01-01", "2020-06-30", 0.01),
        obs("2020H2", "2020-07-01", "2020-12-31", 0.008),
        obs("2021H1", "2021-01-01", "2021-06-30", 0.006),
    ]:
        record = apply_oos_observation(record, item)
    for period, start, end in [
        ("2021H2", "2021-07-01", "2021-12-31"),
        ("2022H1", "2022-01-01", "2022-06-30"),
    ]:
        record = apply_oos_observation(record, obs(period, start, end, -0.01, t=-2.5))
    assert record.status == "QUARANTINE"
    record = apply_oos_observation(
        record, obs("2022H2", "2022-07-01", "2022-12-31", -0.02, t=-3.0)
    )
    assert record.status == "RETIRED"


def test_birth_period_and_duplicate_period_are_rejected():
    record = born()
    try:
        apply_oos_observation(record, obs("pre", "2019-06-01", "2019-12-31", 0.1))
    except ValueError as exc:
        assert "pre-birth" in str(exc)
    else:
        raise AssertionError("pre-birth evidence must be rejected")

    valid = obs("2020H1", "2020-01-01", "2020-06-30", 0.01)
    record = apply_oos_observation(record, valid)
    try:
        apply_oos_observation(record, valid)
    except ValueError as exc:
        assert "duplicate" in str(exc)
    else:
        raise AssertionError("duplicate evidence must be rejected")


def test_lifecycle_persistence_and_active_only_frozen_pool(tmp_path):
    record = born()
    for item in [
        obs("2020H1", "2020-01-01", "2020-06-30", 0.01),
        obs("2020H2", "2020-07-01", "2020-12-31", 0.008),
        obs("2021H1", "2021-01-01", "2021-06-30", 0.006),
    ]:
        record = apply_oos_observation(record, item)
    path = save_lifecycle_record(record, tmp_path / "F-01.json")
    restored = load_lifecycle_record(path)
    assert restored == record

    provisional = born()
    output = export_frozen_pool([restored, provisional], tmp_path / "frozen.json")
    import json
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["候选数"] == 2
    assert payload["冻结因子数"] == 1
    assert [item["种群编号"] for item in payload["因子"]] == ["F-01"]
