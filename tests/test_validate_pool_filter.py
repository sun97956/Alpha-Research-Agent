from pathlib import Path

from scripts import validate_factor_lifecycle


def test_validation_pool_defaults_to_active_rows(monkeypatch, tmp_path):
    calls = []

    def fake_load(path, active_only):
        calls.append((path, active_only))
        return ["active"]

    monkeypatch.setattr(validate_factor_lifecycle, "load_seed_catalog", fake_load)

    result = validate_factor_lifecycle.load_validation_pool(
        tmp_path / "pool.json"
    )

    assert result == ["active"]
    assert calls == [(tmp_path / "pool.json", True)]


def test_validation_pool_can_include_pending_research_candidates(
    monkeypatch, tmp_path
):
    calls = []

    def fake_load(path, active_only):
        calls.append((path, active_only))
        return ["pending"]

    monkeypatch.setattr(validate_factor_lifecycle, "load_seed_catalog", fake_load)

    result = validate_factor_lifecycle.load_validation_pool(
        Path(tmp_path / "pool.json"),
        include_nonactive=True,
    )

    assert result == ["pending"]
    assert calls == [(tmp_path / "pool.json", False)]
