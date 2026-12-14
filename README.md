# Alpha Research Agent

**A multi-agent research system for hypothesis-driven quantitative factor discovery.**

This repository is the V2 research framework. It separates agent-led research decisions from deterministic factor computation, statistical evaluation, experiment records, and downstream model assessment.

> Status: initial scaffold. The architecture and experiment contracts are being established before the full agent workflow is implemented.

## Research objective

Study whether independent research agents, working from different hypotheses and research contexts, can discover factor pools with better and more robust out-of-sample information than:
- the original seed factor pool;
- a conventional non-LLM search baseline;
- a single-agent researcher.

The objective is not to maximize one in-sample IC. It is to test whether an auditable research loop can generate, test, explain, and improve hypotheses over repeated experiments.

## Research loop

`Research question → Hypothesis cards → Review → Factor construction → Deterministic evaluation → Result attribution → Memory update → Next research question`

Agents propose and critique research. Python evaluation code computes factor values, labels, metrics, and experiment outcomes. The LLM does not calculate or decide numerical performance by itself.

## Planned architecture

| Layer | Responsibility |
|---|---|
| Research orchestration | Schedule research rounds, assign independent tasks, control budgets |
| Research agents | Produce hypotheses and candidate factor formulas |
| Reviewer | Check mechanism, novelty, formula validity, and falsification criteria |
| Factor engine | Evaluate formulas deterministically against point-in-time data |
| Evaluation | Compute IC, Rank IC, ICIR, statistical evidence, redundancy, and model increment |
| Memory and lineage | Record hypotheses, attempts, failures, ancestry, and reusable findings |
| Experiment registry | Make every run reproducible and traceable |

See [architecture](docs/architecture.md) and [experiment protocol](docs/experiment_protocol.md).

## Experimental comparison

The intended comparison is:

- **A — Seed baseline:** original frozen factor pool.
- **B — Traditional search:** non-LLM or rule-based factor search under a controlled budget.
- **C — Single agent:** one researcher agent.
- **D — Multi-agent:** multiple independent researchers with distinct contexts or research specializations.

All groups should use the same data version, factor evaluator, label, time boundaries, candidate budget, downstream model protocol, and evaluation metrics. Ablations will test the contribution of memory, reviewer, specialization, and result attribution.

## Data and reproducibility

Large raw data, derived Parquet datasets, caches, predictions, and model checkpoints are not committed to Git. Store data locally or in versioned releases, and record:
- source and data-version identifiers;
- file checksums;
- point-in-time universe definition;
- label and maturity rules;
- train/validation/test boundaries;
- configuration, code revision, random seed, and model parameters.

The earlier `Alpha-Mining-Harness` repository remains the V1 implementation and a source of baseline code. This repository does not silently assume that all V1 code is already portable.

## Current reference result

A prior exploratory LightGBM evaluation on a 50-factor seed pool reported a 2020–2026 mean daily Rank IC of **0.01393** (ICIR **0.1397**, HAC t-stat with 20 lags **1.92**). The validation-period mean Rank IC (2017–2019) was **0.00668**. Some 2020–2026 results had been viewed before the protocol was finalized, so this is **exploratory OOS, not a pristine blind test**. It is a reference point, not evidence that the multi-agent method works.

## Repository layout

```text
src/alpha_research/
  agents/       # researcher, reviewer, analyst roles
  core/         # orchestration and shared contracts
  factor/       # formula construction and factor-pool lifecycle
  evaluation/   # deterministic metrics and downstream models
  memory/       # private/shared research memory
  storage/      # experiment registry and artifact metadata
configs/        # versioned experiment configurations
docs/           # architecture, data, and protocol decisions
experiments/    # frozen experiment reports and comparisons
tests/          # unit and integration tests
```

## Development status

See [roadmap](docs/roadmap.md). The first milestone is to establish stable schemas, data contracts, and a reproducible seed-pool baseline before implementing multi-agent orchestration.


## Implemented deterministic core

The first quantitative-core modules are now implemented in V2:

- `factor/formula_engine.py`: V1 formula semantics with configurable local data paths.
- `factor/validation.py`: formula whitelist, operator-count, and rolling-window checks.
- `evaluation/labels.py`: forward-return labels with explicit signal timing.
- `evaluation/metrics.py`: daily Rank IC, ICIR, coverage, and Newey-West HAC t-statistics.
- `evaluation/runner.py`: formula-to-metrics runner and command-line interface.

Important point-in-time rule: formula inputs use the signal-date membership mask, while forward-return labels use unmasked raw close prices. Future index membership must not decide whether a historical signal's target is available. Static sector operators are disabled by default until historical sector classifications are verified.

See [deterministic core documentation](docs/deterministic_core.md) for implementation details, assumptions, and current limitations.

### Evaluate one formula locally

Install the project, place the V1 Parquet files in a local data directory, and run:

```bash
pip install -e ".[dev]"
python -m alpha_research.evaluation.runner \
  --formula "rank(close / delay(close, 5) - 1)" \
  --data-dir ./data \
  --load-end 2019-12-31 \
  --start-date 2000-01-03 \
  --end-date 2019-11-29 \
  --expected-direction 1 \
  --output results/example_factor.json
```

This is a deterministic single-factor evaluation tool. The multi-agent research loop and experiment registry are not yet implemented.


## Implemented minimal research loop

The first single-round orchestration layer is now present:
- Researcher proposes structured hypotheses.
- FactorBuilder constructs candidates tied to each hypothesis.
- Reviewer accepts, requests revision, or rejects before expensive evaluation.
- DeterministicFactorEvaluator evaluates accepted candidates against one preloaded data context.
- Optional ResultAnalyst produces evidence-linked memory entries.
- ResearchLoop enforces hypothesis/candidate/evaluation budgets and writes every event to a round-specific JSONL ledger.

The loop accepts role implementations through Python protocols and can be tested with stubs. It now includes an optional OpenCode CLI adapter for structured Researcher, FactorBuilder, Reviewer, and ResultAnalyst roles. The role profiles deny all tool permissions; deterministic evaluation remains Python-owned. Automatic revise/retry, concurrent multi-agent scheduling, and embedding-based memory retrieval are not implemented yet.

See [single-agent loop documentation](docs/single_agent_loop.md).


The loop now supports a first version of private/shared memory:
- private entries are isolated by researcher owner;
- shared entries are visible to all researchers;
- retrieval uses deterministic BM25 keyword ranking;
- analyst memory writes must cite the current round ID.

This is lexical retrieval, not vector semantic search. Automatic memory summarization and consolidation are not implemented yet.


## OpenCode runtime

The repository includes OpenCode CLI integration and four least-privilege agent profiles in .opencode/agents/. Configure OpenCode locally, authenticate a provider, and choose an available model:

```bash
opencode auth list
opencode models
```

See [OpenCode runtime setup and quick start](docs/opencode_runtime.md). Unit tests use a fake CLI process; a live provider/model smoke test is still pending.
