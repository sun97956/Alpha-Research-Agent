import json

from alpha_research.factor.lifecycle import (
    FactorLifecycleRecord,
    lifecycle_record_path,
    save_lifecycle_record,
)
from scripts import export_frozen_factor_pool


def test_exporter_ignores_initializer_report_json(tmp_path, monkeypatch):
    records_dir = tmp_path / "lifecycles"
    records_dir.mkdir()
    record = FactorLifecycleRecord(
        factor_id="F-ACTIVE",
        formula="rank(close)",
        born_at="2015-12-31T00:00:00+00:00",
        birth_period_end="2015-12-31",
        status="ACTIVE",
    )
    save_lifecycle_record(
        record,
        lifecycle_record_path(records_dir, record.factor_id),
    )
    (records_dir / "initialization_report.json").write_text(
        json.dumps({"status": "completed", "factor_count": 1}),
        encoding="utf-8",
    )

    output = tmp_path / "frozen.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "export_frozen_factor_pool.py",
            "--records-dir",
            str(records_dir),
            "--output",
            str(output),
        ],
    )

    export_frozen_factor_pool.main()

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["候选数"] == 1
    assert payload["冻结因子数"] == 1
    assert [factor["种群编号"] for factor in payload["因子"]] == ["F-ACTIVE"]
