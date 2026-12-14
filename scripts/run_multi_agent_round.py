#!/usr/bin/env python3
"""Run a bounded multi-researcher quantitative factor discovery round."""
from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import yaml

from alpha_research.agents import (
    OpenCodeCLI,
    OpenCodeFactorBuilder,
    OpenCodeResearcher,
    OpenCodeResultAnalyst,
    OpenCodeReviewer,
)
from alpha_research.core import (
    MultiAgentResearchManager,
    ResearcherProfile,
    ResearchTask,
)
from alpha_research.evaluation import (
    DeterministicFactorEvaluator,
    load_evaluation_context,
)
from alpha_research.factor.catalog import load_seed_catalog
from alpha_research.factor.validation import FormulaConstraints
from alpha_research.memory import MemoryStore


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
        description="Run independent, budget-matched researcher loops for one task."
    )
    parser.add_argument("--data-dir", required=True, help="Directory containing V1 Parquet data")
    parser.add_argument("--seed-pool", required=True, help="V1 population JSON seed pool")
    parser.add_argument("--profiles", required=True, help="YAML file defining researcher profiles")
    parser.add_argument("--question", required=True, help="Parent research question")
    parser.add_argument("--budget-id", default="multi-agent-v1")
    parser.add_argument("--round-id", default=None)
    parser.add_argument(
        "--model", default=None, help="Optional OpenCode model ID: provider/model"
    )
    parser.add_argument("--opencode-bin", default="opencode")
    parser.add_argument(
        "--project-dir", default=".", help="Project root containing .opencode/agents"
    )
    parser.add_argument("--load-end", default="2016-12-31")
    parser.add_argument("--data-as-of", default=None)
    parser.add_argument("--start-date", default="2000-01-03")
    parser.add_argument("--end-date", default="2016-11-30")
    parser.add_argument("--horizon", type=int, default=20)
    parser.add_argument("--candidate-budget", type=int, default=12)
    parser.add_argument("--evaluation-budget", type=int, default=12)
    parser.add_argument("--max-hypotheses-per-researcher", type=int, default=4)
    parser.add_argument("--candidates-per-hypothesis", type=int, default=2)
    parser.add_argument("--max-revisions-per-candidate", type=int, default=1)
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
        help="Optional summary JSON path; defaults to a summary in the artifact root",
    )
    parser.add_argument("--memory-root", default="memory")
    parser.add_argument("--lifecycle-root", default="lifecycles")
    parser.add_argument("--memory-limit", type=int, default=8)
    parser.add_argument(
        "--share-analyst-memory",
        action="store_true",
        help="Write analyst lessons to shared memory after all researchers finish",
    )
    return parser.parse_args()


def load_profiles(path: str | Path) -> tuple[ResearcherProfile, ...]:
    payload = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("researchers"), list):
        raise ValueError("profiles YAML must contain a 'researchers' array")
    profiles = []
    for item in payload["researchers"]:
        if not isinstance(item, dict):
            raise ValueError("each researcher profile must be a mapping")
        profiles.append(
            ResearcherProfile(
                researcher_id=item["researcher_id"],
                specialization=item["specialization"],
                scope_tags=tuple(item["scope_tags"]),
                research_brief=item["research_brief"],
                context_refs=tuple(item.get("context_refs", ())),
            )
        )
    if not profiles:
        raise ValueError("profiles YAML must define at least one researcher")
    return tuple(profiles)


def main() -> int:
    args = parse_args()
    if args.horizon < 1:
        raise ValueError("--horizon must be positive")

    profiles = load_profiles(args.profiles)
    project_dir = Path(args.project_dir).resolve()
    chosen_round_id = args.round_id or (
        "multi-agent-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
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
        scope=tuple(
            scope
            for profile in profiles
            for scope in profile.scope_tags
        ),
        data_as_of=data_as_of,
        budget_id=args.budget_id,
        target_definition=target_definition,
        context_refs=("v1-point-in-time-market-panel",),
    )

    # One immutable data context and evaluator are shared by all researchers.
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
    seed_factors = load_seed_catalog(args.seed_pool, active_only=True)
    if not seed_factors:
        raise ValueError("seed pool contains no active factors; refusing an unanchored run")

    researchers = {
        profile.researcher_id: OpenCodeResearcher(
            cli=cli,
            agent="quant-researcher",
            max_hypotheses=args.max_hypotheses_per_researcher,
            seed_factors=seed_factors,
        )
        for profile in profiles
    }
    manager = MultiAgentResearchManager(
        artifact_root=args.artifact_root,
        formula_constraints=constraints,
        lifecycle_root=args.lifecycle_root,
    )
    result = manager.run_round(
        task=task,
        profiles=profiles,
        researchers=researchers,
        factor_builder=OpenCodeFactorBuilder(
            cli=cli,
            max_candidates_per_hypothesis=args.candidates_per_hypothesis,
            seed_factors=seed_factors,
        ),
        reviewer=OpenCodeReviewer(cli),
        evaluator=evaluator,
        total_candidate_budget=args.candidate_budget,
        total_evaluation_budget=args.evaluation_budget,
        max_hypotheses_per_researcher=args.max_hypotheses_per_researcher,
        max_revisions_per_candidate=args.max_revisions_per_candidate,
        memory_store=MemoryStore(args.memory_root),
        analyst=OpenCodeResultAnalyst(
            cli,
            default_visibility="shared" if args.share_analyst_memory else "private",
        ),
        memory_limit=args.memory_limit,
        round_id=chosen_round_id,
        existing_formulas=tuple(factor.formula for factor in seed_factors),
    )
    summary = asdict(result)
    summary.update(
        {
            "candidate_count": result.candidate_count,
            "evaluated_count": result.evaluated_count,
            "accepted_count": result.accepted_count,
            "memory_update_count": result.memory_update_count,
            "llm_invocation_count": cli.call_count,
            "llm_invocation_budget": cli.max_calls,
        }
    )
    safe_round_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", chosen_round_id)
    if safe_round_id in {"", ".", ".."}:
        raise ValueError("round ID does not produce a safe summary filename")
    summary_path = (
        Path(args.summary_output).resolve()
        if args.summary_output
        else Path(args.artifact_root).resolve() / f"{safe_round_id}_summary.json"
    )
    summary["summary_path"] = str(summary_path)
    _write_json_atomic(summary_path, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Researchers: {len(profiles)}")
    print(f"LLM invocations: {cli.call_count}/{cli.max_calls}")
    print(f"Seed factors loaded: {len(seed_factors)} from {Path(args.seed_pool).resolve()}")
    print(f"Experiment artifacts: {Path(args.artifact_root).resolve()}")
    print(f"Lifecycle records: {Path(args.lifecycle_root).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
