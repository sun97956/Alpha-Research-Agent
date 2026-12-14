import json

import pandas as pd

from alpha_research.evaluation.lightgbm import LightGBMEvaluationResult
from alpha_research.evaluation.metrics import EvaluationSummary
from scripts import run_abcd_experiment


def make_summary():
    return EvaluationSummary(
        start_date="2017-01-03",
        end_date="2019-11-29",
        n_valid_days=700,
        mean_rank_ic=0.012,
        rank_ic_std=0.02,
        icir=0.6,
        directional_icir=0.6,
        hac_tstat=4.2,
        hac_lags=20,
        positive_ic_day_rate=0.62,
        directional_mean_rank_ic=0.012,
        directional_positive_ic_day_rate=0.62,
        mean_cross_section_size=400.0,
        coverage=0.95,
        expected_direction=1,
    )


def write_pool(path, prefix):
    path.write_text(
        json.dumps(
            {
                "因子": [
                    {
                        "种群编号": f"{prefix}-01",
                        "公式": "rank(close)",
                        "预期符号": 1,
                        "状态": "ACTIVE",
                    },
                    {
                        "种群编号": f"{prefix}-02",
                        "公式": "rank(volume)",
                        "预期符号": 1,
                        "状态": "ACTIVE",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_abcd_runner_writes_full_and_matched_results_for_all_groups(
    tmp_path, monkeypatch
):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    for name in run_abcd_experiment.REQUIRED_DATA_FILES:
        (data_dir / name).write_bytes(b"synthetic-data")

    pools = {}
    for group in "ABCD":
        path = tmp_path / f"{group}.json"
        write_pool(path, group)
        pools[group] = path

    monkeypatch.setattr(
        run_abcd_experiment,
        "load_evaluation_context",
        lambda **kwargs: object(),
    )
    monkeypatch.setattr(
        run_abcd_experiment,
        "evaluate_formula_in_context",
        lambda **kwargs: make_summary(),
    )
    monkeypatch.setattr(
        run_abcd_experiment,
        "_git_commit",
        lambda project_root: "test-commit",
    )

    model_calls = []

    def fake_model_run(context, factor_formulas, config):
        model_calls.append(tuple(factor_formulas))
        summary = make_summary().to_dict()
        result = LightGBMEvaluationResult(
            best_iteration=17,
            feature_count=len(factor_formulas),
            train_rows_for_early_stopping=1000,
            validation_rows=200,
            final_train_rows=1800,
            test_rows=500,
            tuning_validation_metrics=summary,
            test_metrics=summary,
            config=config.__dict__,
        )
        predictions = pd.DataFrame(
            {
                "date": ["2020-01-02"],
                "permno": [10001],
                "prediction": [0.5],
                "target_rank": [0.6],
                "forward_return": [0.01],
            }
        )
        return result, predictions

    def fake_save(result, predictions, output_json, output_predictions):
        metrics_path = tmp_path / output_json
        predictions_path = tmp_path / output_predictions
        metrics_path.parent.mkdir(parents=True, exist_ok=True)
        predictions_path.parent.mkdir(parents=True, exist_ok=True)
        metrics_path.write_text(
            json.dumps(result.to_dict(), ensure_ascii=False),
            encoding="utf-8",
        )
        predictions_path.write_text(predictions.to_csv(index=False), encoding="utf-8")
        return metrics_path, predictions_path

    monkeypatch.setattr(
        run_abcd_experiment, "run_lightgbm_evaluation", fake_model_run
    )
    monkeypatch.setattr(run_abcd_experiment, "save_lightgbm_result", fake_save)

    experiment_id = "unit-abcd-001"
    output_root = tmp_path / "results"
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_abcd_experiment.py",
            "--data-dir",
            str(data_dir),
            "--pool-a",
            str(pools["A"]),
            "--pool-b",
            str(pools["B"]),
            "--pool-c",
            str(pools["C"]),
            "--pool-d",
            str(pools["D"]),
            "--experiment-id",
            experiment_id,
            "--output-root",
            str(output_root),
            "--evaluation-mode",
            "both",
        ],
    )

    assert run_abcd_experiment.main() == 0
    experiment_dir = output_root / experiment_id
    manifest = json.loads(
        (experiment_dir / "experiment_manifest.json").read_text(encoding="utf-8")
    )
    summary = json.loads(
        (experiment_dir / "comparison_summary.json").read_text(encoding="utf-8")
    )

    assert manifest["status"] == "completed"
    assert manifest["code_commit_sha"] == "test-commit"
    assert manifest["matched_factor_count"] == 2
    assert len(manifest["completed_model_runs"]) == 8
    assert len(model_calls) == 8
    assert len(summary["runs"]) == 8
    assert {row["group"] for row in summary["runs"]} == set("ABCD")
    assert {row["mode"] for row in summary["runs"]} == {"full", "matched"}
    assert (experiment_dir / "matched_factor_selection.json").is_file()
    assert (experiment_dir / "comparison_summary.csv").is_file()


def test_abcd_runner_records_empty_researcher_pools_as_skipped(
    tmp_path, monkeypatch
):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    for name in run_abcd_experiment.REQUIRED_DATA_FILES:
        (data_dir / name).write_bytes(b"synthetic-data")

    pools = {}
    for group in "AB":
        path = tmp_path / f"{group}.json"
        write_pool(path, group)
        pools[group] = path
    for group in "CD":
        path = tmp_path / f"{group}.json"
        path.write_text(json.dumps({"因子": []}), encoding="utf-8")
        pools[group] = path

    monkeypatch.setattr(
        run_abcd_experiment,
        "load_evaluation_context",
        lambda **kwargs: object(),
    )
    monkeypatch.setattr(
        run_abcd_experiment,
        "evaluate_formula_in_context",
        lambda **kwargs: make_summary(),
    )
    monkeypatch.setattr(run_abcd_experiment, "_git_commit", lambda root: "test-commit")

    model_calls = []

    def fake_model_run(context, factor_formulas, config):
        model_calls.append(tuple(factor_formulas))
        summary = make_summary().to_dict()
        result = LightGBMEvaluationResult(
            best_iteration=17,
            feature_count=len(factor_formulas),
            train_rows_for_early_stopping=1000,
            validation_rows=200,
            final_train_rows=1800,
            test_rows=500,
            tuning_validation_metrics=summary,
            test_metrics=summary,
            config=config.__dict__,
        )
        predictions = pd.DataFrame(
            {
                "date": ["2020-01-02"],
                "permno": [10001],
                "prediction": [0.5],
                "target_rank": [0.6],
                "forward_return": [0.01],
            }
        )
        return result, predictions

    def fake_save(result, predictions, output_json, output_predictions):
        metrics_path = tmp_path / output_json
        predictions_path = tmp_path / output_predictions
        metrics_path.parent.mkdir(parents=True, exist_ok=True)
        predictions_path.parent.mkdir(parents=True, exist_ok=True)
        metrics_path.write_text(json.dumps(result.to_dict()), encoding="utf-8")
        predictions_path.write_text(predictions.to_csv(index=False), encoding="utf-8")
        return metrics_path, predictions_path

    monkeypatch.setattr(
        run_abcd_experiment, "run_lightgbm_evaluation", fake_model_run
    )
    monkeypatch.setattr(run_abcd_experiment, "save_lightgbm_result", fake_save)

    experiment_id = "unit-abcd-empty-cd"
    output_root = tmp_path / "results"
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_abcd_experiment.py",
            "--data-dir",
            str(data_dir),
            "--pool-a",
            str(pools["A"]),
            "--pool-b",
            str(pools["B"]),
            "--pool-c",
            str(pools["C"]),
            "--pool-d",
            str(pools["D"]),
            "--experiment-id",
            experiment_id,
            "--output-root",
            str(output_root),
            "--evaluation-mode",
            "both",
        ],
    )

    assert run_abcd_experiment.main() == 0
    experiment_dir = output_root / experiment_id
    manifest = json.loads(
        (experiment_dir / "experiment_manifest.json").read_text(encoding="utf-8")
    )
    summary = json.loads(
        (experiment_dir / "comparison_summary.json").read_text(encoding="utf-8")
    )
    selection = json.loads(
        (experiment_dir / "matched_factor_selection.json").read_text(
            encoding="utf-8"
        )
    )

    assert manifest["status"] == "completed_with_skips"
    assert manifest["groups"]["C"]["availability"] == "no_active_factors"
    assert manifest["groups"]["D"]["availability"] == "no_active_factors"
    assert manifest["matched_comparison_status"] == "skipped"
    assert selection["matched_factor_count"] == 0
    assert selection["matched_comparison_status"] == "skipped"
    assert len(model_calls) == 2
    assert len(manifest["completed_model_runs"]) == 2
    assert len(manifest["skipped_model_runs"]) == 6
    assert len(summary["runs"]) == 8
    assert sum(row["status"] == "completed" for row in summary["runs"]) == 2
    assert sum(row["status"] == "skipped" for row in summary["runs"]) == 6


def test_abcd_runner_records_all_empty_groups_without_fabricating_metrics(
    tmp_path, monkeypatch
):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    for name in run_abcd_experiment.REQUIRED_DATA_FILES:
        (data_dir / name).write_bytes(b"synthetic-data")

    pools = {}
    for group in "ABCD":
        path = tmp_path / f"{group}.json"
        path.write_text(json.dumps({"因子": []}), encoding="utf-8")
        pools[group] = path

    monkeypatch.setattr(
        run_abcd_experiment,
        "load_evaluation_context",
        lambda **kwargs: object(),
    )
    monkeypatch.setattr(run_abcd_experiment, "_git_commit", lambda root: "test-commit")

    def unexpected_model_call(**kwargs):
        raise AssertionError("LightGBM must not run when every group has an empty pool")

    monkeypatch.setattr(
        run_abcd_experiment,
        "run_lightgbm_evaluation",
        unexpected_model_call,
    )

    experiment_id = "unit-abcd-all-empty"
    output_root = tmp_path / "results"
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_abcd_experiment.py",
            "--data-dir",
            str(data_dir),
            "--pool-a",
            str(pools["A"]),
            "--pool-b",
            str(pools["B"]),
            "--pool-c",
            str(pools["C"]),
            "--pool-d",
            str(pools["D"]),
            "--experiment-id",
            experiment_id,
            "--output-root",
            str(output_root),
            "--evaluation-mode",
            "both",
        ],
    )

    assert run_abcd_experiment.main() == 0
    experiment_dir = output_root / experiment_id
    manifest = json.loads(
        (experiment_dir / "experiment_manifest.json").read_text(encoding="utf-8")
    )
    summary = json.loads(
        (experiment_dir / "comparison_summary.json").read_text(encoding="utf-8")
    )

    assert manifest["status"] == "completed_with_skips"
    assert all(
        manifest["groups"][group]["availability"] == "no_active_factors"
        for group in "ABCD"
    )
    assert manifest["matched_comparison_status"] == "skipped"
    assert manifest["completed_model_runs"] == []
    assert len(manifest["skipped_model_runs"]) == 8
    assert len(summary["runs"]) == 8
    assert all(row["status"] == "skipped" for row in summary["runs"])
