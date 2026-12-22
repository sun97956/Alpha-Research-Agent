#!/usr/bin/env python3
"""Run one bounded, model-backed quantitative research round."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from alpha_research.agents import (
    OpenCodeCLI,
    OpenCodeFactorBuilder,
    OpenCodeResearcher,
    OpenCodeResultAnalyst,
    OpenCodeReviewer,
)
from alpha_research.core import ResearchLoop, ResearchLoopLimits, ResearchTask
from alpha_research.evaluation import (
    DeterministicFactorEvaluator,
    load_evaluation_context,
)
from alpha_research.factor.catalog import load_seed_catalog
from alpha_research.factor.validation import FormulaConstraints
from alpha_research.memory import MemoryStore


SINGLE_AGENT_PROFILE = "single-researcher"


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    temporary.replace(path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run one single-agent hypothesis-to-factor research round."
    )
    parser.add_argument("--data-dir", required=True, help="Directory containing market-data Parquet files")
    parser.add_argument(
        "--seed-pool",
        required=True,
        help=(
            "Seed factor-pool JSON; "
            "its active formulas, IDs, families, and meanings seed the research."
        ),
    )
    parser.add_argument("--question", required=True, help="Research question for this round")
    parser.add_argument(
        "--scope",
        action="append",
        required=True,
        help="Research direction; repeat this option for multiple directions",
    )
    parser.add_argument("--researcher-id", default="researcher-01")
    parser.add_argument("--budget-id", default="single-agent")
    parser.add_argument("--round-id", default=None)
    parser.add_argument(
        "--model",
        default=None,
        help="Optional OpenCode model ID: provider/model",
    )
    parser.add_argument("--opencode-bin", default="opencode")
    parser.add_argument(
        "--project-dir",
        default=".",
        help="Project root containing .opencode/agents",
    )
    parser.add_argument(
        "--load-end",
        default="2015-12-31",
        help="Last market-data date visible to this research round",
    )
    parser.add_argument("--data-as-of", default=None)
    parser.add_argument("--start-date", default="2000-01-03")
    parser.add_argument(
        "--end-date",
        default="2015-11-30",
        help="Last signal date used for candidate selection (keep 2017-2019 for common validation)",
    )
    parser.add_argument("--horizon", type=int, default=20)
    parser.add_argument("--max-hypotheses", type=int, default=4)
    parser.add_argument("--max-candidates", type=int, default=8)
    parser.add_argument("--max-evaluations", type=int, default=8)
    parser.add_argument("--candidates-per-hypothesis", type=int, default=2)
    parser.add_argument("--max-operators", type=int, default=15)
    parser.add_argument("--max-rolling-window", type=int, default=252)
    parser.add_argument("--min-cross-section", type=int, default=30)
    parser.add_argument("--hac-lags", type=int, default=20)
    parser.add_argument("--timeout-seconds", type=int, default=300)
    parser.add_argument("--llm-call-budget", type=int, default=64)
    parser.add_argument("--artifact-root", default="experiments")
    parser.add_argument(
        "--summary-output",
        default=None,
        help="Optional summary JSON path; defaults to summary.json beside the round ledger",
    )
    parser.add_argument("--memory-root", default="memory")
    parser.add_argument("--lifecycle-root", default="lifecycles")
    parser.add_argument("--memory-limit", type=int, default=8)
    parser.add_argument(
        "--share-analyst-memory",
        action="store_true",
        help="Allow ResultAnalyst to write lessons to shared memory by default",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.horizon < 1:
        raise ValueError("--horizon must be positive")

    project_dir = Path(args.project_dir).resolve()
    chosen_round_id = args.round_id or (
        "single-agent-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    )
    data_as_of = args.data_as_of or args.load_end
    if datetime.fromisoformat(data_as_of).date() > datetime.fromisoformat(
        args.load_end
    ).date():
        raise ValueError("--data-as-of cannot be later than --load-end")
    target_definition = (
        f"close(t+{args.horizon + 1}) / close(t+1) - 1 "
        f"({args.horizon}-trading-day forward return)"
    )
    task = ResearchTask(
        task_id=f"{chosen_round_id}-task",
        research_question=args.question,
        scope=tuple(args.scope),
        data_as_of=data_as_of,
        budget_id=args.budget_id,
        target_definition=target_definition,
        context_refs=("point-in-time-market-panel",),
    )

    # Market data are loaded exactly once for all candidate evaluations in this round.
    context = load_evaluation_context(
        data_dir=args.data_dir,
        load_end=args.load_end,
        horizon=args.horizon,
        allow_static_sector=False,
    )
    constraints = FormulaConstraints(
        max_operators=args.max_operators,
        max_rolling_window=args.max_rolling_window,
    )
    evaluator = DeterministicFactorEvaluator(
        context=context,
        start_date=args.start_date,
        end_date=args.end_date,
        min_cross_section=args.min_cross_section,
        hac_lags=args.hac_lags,
        constraints=constraints,
        allow_static_sector=False,
    )

    cli = OpenCodeCLI(
        executable=args.opencode_bin,
        model=args.model,
        cwd=project_dir,
        timeout_seconds=args.timeout_seconds,
        archived=True,
        max_calls=args.llm_call_budget,
    )
    loop = ResearchLoop(
        artifact_root=args.artifact_root,
        limits=ResearchLoopLimits(
            max_hypotheses=args.max_hypotheses,
            max_candidates=args.max_candidates,
            max_evaluations=args.max_evaluations,
        ),
        formula_constraints=constraints,
        lifecycle_root=args.lifecycle_root,
    )
    memory_store = MemoryStore(args.memory_root)
    seed_factors = load_seed_catalog(args.seed_pool, active_only=True)
    if not seed_factors:
        raise ValueError("seed pool contains no active factors; refusing an unanchored run")

    result = loop.run_round(
        task=task,
        researcher_id=args.researcher_id,
        researcher=OpenCodeResearcher(
            cli=cli,
            max_hypotheses=args.max_hypotheses,
            agent=SINGLE_AGENT_PROFILE,
            seed_factors=seed_factors,
        ),
        factor_builder=OpenCodeFactorBuilder(
            cli=cli,
            agent=SINGLE_AGENT_PROFILE,
            max_candidates_per_hypothesis=args.candidates_per_hypothesis,
            seed_factors=seed_factors,
        ),
        reviewer=OpenCodeReviewer(cli, agent=SINGLE_AGENT_PROFILE),
        evaluator=evaluator,
        analyst=OpenCodeResultAnalyst(
            cli,
            agent=SINGLE_AGENT_PROFILE,
            default_visibility="shared" if args.share_analyst_memory else "private",
        ),
        memory_store=memory_store,
        memory_limit=args.memory_limit,
        round_id=chosen_round_id,
        existing_formulas=[factor.formula for factor in seed_factors],
    )
    summary = asdict(result)
    summary["llm_invocation_count"] = cli.call_count
    summary["llm_invocation_budget"] = cli.max_calls
    summary_path = (
        Path(args.summary_output).resolve()
        if args.summary_output
        else Path(result.ledger_path).with_name("summary.json")
    )
    summary["summary_path"] = str(summary_path)
    _write_json_atomic(summary_path, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"LLM invocations: {cli.call_count}/{cli.max_calls}")
    print(f"Seed factors loaded: {len(seed_factors)} from {Path(args.seed_pool).resolve()}")
    print(f"Round ledger: {result.ledger_path}")
    print(f"Lifecycle records: {Path(args.lifecycle_root).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
