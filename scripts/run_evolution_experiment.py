"""Run the single Experiment B: genetic programming from the 50-factor seed pool."""
from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

import pandas as pd
import yaml

from alpha_research.evolution.genetic_programming import evolve
from alpha_research.evaluation.context import load_evaluation_context
from alpha_research.evaluation.metrics import evaluate_factor
from alpha_research.evaluation.lightgbm import (
    LightGBMConfig, run_lightgbm_evaluation, save_lightgbm_result,
)
from alpha_research.factor import formula_engine
from alpha_research.factor.validation import FormulaConstraints


def _load_seeds(path: Path) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    formulas = [item["公式"] for item in payload["因子"] if item.get("公式")]
    if len(formulas) != 50:
        raise ValueError(f"Expected 50 seed formulas, found {len(formulas)}")
    return formulas


def _top_quintile_turnover(factor: pd.DataFrame) -> float:
    ranks = factor.rank(axis=1, pct=True)
    eligible = factor.notna()
    selected = (ranks >= 0.80) & eligible
    previous = selected.shift(1)
    previous_eligible = eligible.shift(1)
    daily = []
    for date in selected.index[1:]:
        now = selected.loc[date]
        before = previous.loc[date]
        valid = eligible.loc[date] & previous_eligible.loc[date]
        n_now = int((now & valid).sum())
        n_before = int((before & valid).sum())
        if n_now and n_before:
            overlap = int((now & before & valid).sum())
            daily.append(1.0 - overlap / min(n_now, n_before))
    return float(sum(daily) / len(daily)) if daily else 1.0


def _fitness(formula: str, context, cfg: dict, cache: dict) -> float:
    if formula in cache:
        return cache[formula][0]
    factor = formula_engine.eval_formula(formula, context.wide)
    start, end = cfg["evaluation"]["fitness_start"], cfg["evaluation"]["fitness_end"]
    summary = evaluate_factor(
        factor, context.forward_returns, context.universe_close,
        start_date=start, end_date=end,
        min_cross_section=cfg["data"]["min_cross_section"],
        hac_lags=cfg["evaluation"]["hac_lags"],
    )
    if summary.mean_rank_ic is None or summary.icir is None or summary.hac_tstat is None:
        cache[formula] = (float("-inf"), factor, None)
        return float("-inf")
    turnover = _top_quintile_turnover(factor.loc[start:end])
    operator_count = sum(1 for node in __import__("ast").walk(__import__("ast").parse(formula, mode="eval"))
                         if isinstance(node, __import__("ast").Call))
    weights = cfg["selection"]["fitness"]
    score = (
        weights["rank_ic_weight"] * abs(summary.mean_rank_ic)
        + weights["icir_weight"] * min(abs(summary.icir), 1.0)
        + weights["hac_tstat_weight"] * min(abs(summary.hac_tstat) / 10.0, 1.0)
        - weights["turnover_penalty_weight"] * turnover
        - weights["complexity_penalty_weight"] * operator_count / cfg["evolution"]["max_operators"]
    )
    cache[formula] = (float(score), factor, summary)
    return float(score)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/experiment_b.yaml")
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--seed-pool", default=None)
    args = parser.parse_args()
    cfg_path = Path(args.config)
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    data_dir = Path(args.data_dir or cfg["data"]["directory"])
    seed_path = Path(args.seed_pool or cfg["data"]["seed_pool"])
    output = Path(cfg["outputs"]["directory"])
    output.mkdir(parents=True, exist_ok=True)

    seed_formulas = _load_seeds(seed_path)
    context = load_evaluation_context(
        data_dir=data_dir,
        load_end=cfg["data"]["load_end"],
        horizon=cfg["data"]["horizon"],
    )
    cache: dict = {}
    constraints = FormulaConstraints(
        max_operators=cfg["evolution"]["max_operators"],
        max_rolling_window=cfg["evolution"]["offspring_max_rolling_window"],
    )
    seed_constraints = FormulaConstraints(
        max_operators=cfg["evolution"]["max_operators"],
        max_rolling_window=cfg["evolution"]["seed_max_rolling_window"],
    )

    scored, history = evolve(
        seed_formulas=seed_formulas,
        evaluate=lambda formula: _fitness(formula, context, cfg, cache),
        population_size=cfg["evolution"]["population_size"],
        generations=cfg["evolution"]["generations"],
        seed=cfg["experiment"]["seed"],
        elite_count=cfg["evolution"]["elite_count"],
        crossover_probability=cfg["evolution"]["crossover_probability"],
        mutation_probability=cfg["evolution"]["mutation_probability"],
        constraints=constraints,
        seed_constraints=seed_constraints,
    )

    pd.DataFrame(history).to_csv(output / cfg["outputs"]["generation_history"], index=False)
    records = []
    for rank, item in enumerate(scored, start=1):
        records.append({
            "rank": rank,
            "formula": item.individual.formula,
            "fitness": item.fitness,
            "generation": item.individual.generation,
            "parent_a": item.individual.parents[0] if item.individual.parents else None,
            "parent_b": item.individual.parents[1] if item.individual.parents else None,
        })
    pd.DataFrame(records).to_csv(output / cfg["outputs"]["candidates"], index=False)

    selected = []
    correlations = []
    corr_threshold = cfg["selection"]["deduplicate_by_abs_correlation"]
    for item in scored:
        formula = item.individual.formula
        if not math.isfinite(item.fitness):
            continue
        # Correlation pruning uses only the fitness period; OOS/Holdout stay untouched.
        factor = cache[formula][1].loc[
            cfg["evaluation"]["fitness_start"]:cfg["evaluation"]["fitness_end"]
        ]
        duplicate = False
        for kept in selected:
            other = cache[kept["formula"]][1].loc[factor.index.intersection(cache[kept["formula"]][1].index),
                                                  factor.columns.intersection(cache[kept["formula"]][1].columns)]
            left = factor.reindex(index=other.index, columns=other.columns)
            daily_corr = left.corrwith(other, axis=1)
            corr = float(daily_corr.mean()) if daily_corr.notna().any() else 0.0
            correlations.append({"formula_a": formula, "formula_b": kept["formula"], "mean_daily_corr": corr})
            if abs(corr) >= corr_threshold:
                duplicate = True
                break
        if not duplicate:
            selected.append({"formula": formula, "fitness": item.fitness})
        if len(selected) >= cfg["selection"]["keep_candidates"]:
            break

    metrics_rows = []
    for item in selected:
        formula = item["formula"]
        factor = cache[formula][1]
        for period in ("oos", "holdout"):
            start, end = cfg["evaluation"][f"{period}_start"], cfg["evaluation"][f"{period}_end"]
            summary = evaluate_factor(
                factor, context.forward_returns, context.universe_close,
                start_date=start, end_date=end,
                min_cross_section=cfg["data"]["min_cross_section"],
                hac_lags=cfg["evaluation"]["hac_lags"],
            )
            metrics_rows.append({"formula": formula, "period": period, **summary.to_dict()})
    pd.DataFrame(selected).to_csv(output / cfg["outputs"]["selected"], index=False)
    pd.DataFrame(metrics_rows).to_csv(output / cfg["outputs"]["factor_metrics"], index=False)
    pd.DataFrame(correlations).to_csv(output / cfg["outputs"]["correlations"], index=False)
    # Fair downstream comparison: feed the evolved factor pool into the
    # exact same LightGBM evaluator used by Experiment A.
    factor_formulas = {
        f"B-{index:03d}": item["formula"]
        for index, item in enumerate(selected, start=1)
    }
    if factor_formulas:
        lgb_config = LightGBMConfig(
            label_horizon=cfg["data"]["horizon"],
            min_cross_section=cfg["data"]["min_cross_section"],
            hac_lags=cfg["evaluation"]["hac_lags"],
            purge_trading_days=cfg["evaluation"]["purge_trading_days"],
            oos_train_end=cfg["evaluation"]["fitness_end"],
            oos_start=cfg["evaluation"]["oos_start"],
            oos_end=cfg["evaluation"]["oos_end"],
            final_train_end=cfg["evaluation"]["oos_end"],
            test_start=cfg["evaluation"]["holdout_start"],
            test_end=cfg["evaluation"]["holdout_end"],
        )
        model_result, predictions = run_lightgbm_evaluation(
            context=context,
            factor_formulas=factor_formulas,
            config=lgb_config,
            constraints=constraints,
        )
        save_lightgbm_result(
            model_result,
            predictions,
            output / "lightgbm_metrics.json",
            output / "lightgbm_predictions.parquet",
        )
    else:
        model_result = None

    (output / cfg["outputs"]["report"]).write_text(
        "# Experiment B: Genetic Programming Factor Search\n\n"
        f"- Seed formulas: {len(seed_formulas)}\n"
        f"- Population: {cfg['evolution']['population_size']}\n"
        f"- Generations: {cfg['evolution']['generations']}\n"
        f"- Selected factors: {len(selected)}\n"
        f"- Downstream LightGBM OOS Rank IC: {model_result.oos_metrics.get('mean_rank_ic') if model_result else 'not run'}\n"
        f"- Downstream LightGBM Holdout Rank IC: {model_result.test_metrics.get('mean_rank_ic') if model_result else 'not run'}\n"
        "- Holdout is exploratory because it has already been inspected.\n",
        encoding="utf-8",
    )
    print(f"Experiment B complete. Results: {output.resolve()}")


if __name__ == "__main__":
    main()
