from scripts.validate_factor_lifecycle import VALIDATION_PERIODS


def test_annual_lifecycle_validation_blocks_end_before_next_calendar_year():
    assert VALIDATION_PERIODS == (
        ("2017", "2017-01-01", "2017-11-29"),
        ("2018", "2018-01-01", "2018-11-29"),
        ("2019", "2019-01-01", "2019-11-29"),
    )

    for previous, following in zip(
        VALIDATION_PERIODS,
        VALIDATION_PERIODS[1:],
        strict=False,
    ):
        assert previous[2] < following[1]
