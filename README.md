# Alpha Research Agent

**A reproducible framework for hypothesis-driven quantitative factor research.**

This is the V2 repository. It separates LLM research decisions from deterministic factor computation, statistical evaluation, experiment records, and downstream LightGBM assessment.

**Current stage:** the deterministic core, single-agent and sequential multi-agent research loops, real-data smoke workflow, lifecycle validation bridge, and a unified A/B/C/D downstream comparison entry point are implemented. A live OpenCode round and the complete four-group experiment still require local provider authentication and frozen A/B/C/D factor pools.

The deterministic scheduler, isolated researcher memory, reviewer revision loop, factor lifecycle, diversity diagnostics, and shared LLM invocation budget are implemented and covered by CI tests. The OpenCode adapters are available, but a live provider/model research round has not yet been completed. The A/B/C/D downstream comparison runner and local execution workflow are implemented; the full four-group experiment still requires local OpenCode runs and frozen factor pools. Formal ablation sweeps remain future work.

## Research loop

`Research question → Hypothesis Card → Factor candidates → Static checks → Reviewer ↔ bounded revision → Deterministic evaluation → Result attribution → Memory`

The LLM proposes and explains research artifacts. Python owns formula validation, factor computation, forward-return labels, Rank IC, ICIR, HAC statistics, budgets, and experiment state.

## Experimental groups

The planned comparison is:

- **A — Seed baseline:** the frozen V1 factor pool.
- **B — Traditional Agent search:** the evolutionary factor-search workflow in the V1 Alpha-Mining-Harness repository.
- **C — Single agent:** one researcher with reviewer and result analyst.
- **D — Multi-agent:** independent researchers with distinct contexts and controlled collaboration.

Groups C and D have bounded execution entry points. Group D currently runs researchers sequentially with distinct briefs, private memory, a frozen shared-memory snapshot, formula-duplication diagnostics, and budget reporting. The lifecycle validation script evaluates accepted candidates over 2017–2019 and exports ACTIVE-only pools. The A/B/C/D runner evaluates full pools and validation-selected equal-count pools with one shared LightGBM protocol. It consumes a pre-frozen B pool from the V1 workflow; it does not execute the legacy search itself. A live OpenCode round and complete four-group execution still require local provider authentication and frozen factor pools.

## Frozen data chronology

| Period | Use |
|---|---|
| 2000–2012 | LightGBM iteration-count tuning train |
| 2013–2016 | LightGBM tuning validation |
| 2000–2015 | Agent factor research and candidate screening |
| 2017–2019 | Factor-pool validation, then pool freeze |
| 2000–2019 | Final downstream LightGBM training |
| 2020–2026-08-31 | Exploratory out-of-sample evaluation |

All split boundaries use a 21-trading-day purge for the 20-day forward-return label. The 2020–2026 results were inspected during earlier project work, so this is exploratory OOS, not a pristine blind test.

See [experiment protocol](docs/experiment_protocol.md), [LightGBM protocol](docs/lightgbm_protocol.md), and the [A/B/C/D local execution manual](docs/abcd_experiment.md).

## Data

The V1 data release contains:
- `panel.parquet`
- `securities.parquet`
- `membership_intervals.parquet`
- `spy_benchmark.parquet`

Extract them into a local data directory (for example `../Alpha-Mining-Harness/data`). The V1 `population.json` is the default seed-pool source for the single-agent run. The data, memory, model predictions, caches, and experiment ledgers are ignored by Git and should remain local or in versioned experiment storage.

Important point-in-time rule: formula features use the membership mask on the signal date. Forward-return labels use unmasked raw close prices, so future index membership does not decide whether an earlier signal has an outcome. Static sector operators remain disabled until historical point-in-time sector classifications are verified.

## Install

Python 3.11 or 3.13 is supported.

```bash
pip install -e ".[dev]"
```

For model-backed research, install and authenticate OpenCode locally, then check the available model IDs:

```bash
opencode auth list
opencode models
```

No provider credentials belong in this repository.

## First real multi-agent smoke test

Before a full experiment, validate the local data release and seed pool:

```bash
python scripts/preflight_smoke_test.py \
  --data-dir ../Alpha-Mining-Harness/data \
  --seed-pool ../Alpha-Mining-Harness/population.json \
  --require-opencode
```

Then check provider authentication with `opencode auth list` and choose a model
shown by `opencode models`. The two-researcher smoke profile is
`configs/multi_agent.smoke.yaml`. Run a deliberately small round:

```bash
python scripts/run_multi_agent_round.py \
  --data-dir ../Alpha-Mining-Harness/data \
  --seed-pool ../Alpha-Mining-Harness/population.json \
  --profiles configs/multi_agent.smoke.yaml \
  --question "Which short-horizon reversal and liquidity mechanisms predict cross-sectional returns?" \
  --candidate-budget 4 \
  --evaluation-budget 4 \
  --max-hypotheses-per-researcher 1 \
  --candidates-per-hypothesis 2 \
  --llm-call-budget 20 \
  --load-end 2015-12-31 \
  --data-as-of 2015-12-31 \
  --start-date 2000-01-03 \
  --end-date 2015-11-30 \
  --artifact-root experiments/smoke \
  --memory-root memory/smoke \
  --lifecycle-root lifecycles/smoke \
  --round-id smoke-multi-agent-001 \
  --model provider/model
```

This is a pipeline check, not a performance experiment. It uses the historical
research window only; 2017–2019 validation and 2020–2026 exploratory OOS results
must not be exposed to the researchers. The evaluator currently loads the full
panel through `--load-end`, so this is a small-agent/small-budget run, not a
small-file or low-memory data sample. Inspect the JSON summary and both
researcher ledgers before increasing budgets. See
[smoke-test checklist](docs/smoke_test.md).

## Run one bounded single-agent research round

```bash
python scripts/run_single_agent_round.py \
  --data-dir ../Alpha-Mining-Harness/data \
  --seed-pool ../Alpha-Mining-Harness/population.json \
  --question "Does temporary selling pressure predict short-term reversal?" \
  --scope "reversal conditioned on abnormal selling" \
  --model provider/model \
  --round-id reversal-round-001
```

By default, the Researcher can only see data through 2015-12-31, and candidate signal dates end at 2015-11-30. The active V1 seed factors are supplied to the model. Formula whitelist, maximum 15 operator calls, maximum 252-day rolling windows, duplicate checks, and expected-direction consistency are enforced in Python before Reviewer calls.

The run writes an append-only JSONL ledger under `experiments/` and private/shared BM25 memory under `memory/`. The loop supports a bounded reviewer-guided revision cycle (one revision by default), revalidates revised formulas in Python, and records both the previous and revised candidate in the immutable ledger. A completed accepted evaluation initializes the candidate as PROVISIONAL. Subsequent non-overlapping post-birth OOS blocks update its lifecycle record; only ACTIVE records can enter the frozen discovered-pool export. See [factor lifecycle policy](docs/factor_lifecycle.md).

## Run a multi-agent research round

A sample profile file is provided at `configs/multi_agent.example.yaml`. Each
researcher receives a distinct scope and brief; the manager freezes shared
memory before the round and keeps private memory isolated.

```bash
python scripts/run_multi_agent_round.py \
  --data-dir ../Alpha-Mining-Harness/data \
  --seed-pool ../Alpha-Mining-Harness/population.json \
  --profiles configs/multi_agent.example.yaml \
  --question "Which market mechanisms explain short-horizon cross-sectional returns?" \
  --candidate-budget 12 \
  --evaluation-budget 12 \
  --model provider/model \
  --round-id multi-agent-demo-001
```

The CLI loads market data once and shares one deterministic evaluator across
researchers. Each researcher's run has its own ledger. The manager currently
executes researchers sequentially, not concurrently. A live OpenCode run and
full-data integration have not yet been verified.

See [single-agent loop](docs/single_agent_loop.md), [multi-agent scheduler](docs/multi_agent_scheduler.md), and [OpenCode runtime](docs/opencode_runtime.md).

## Run the complete A/B/C/D comparison

Follow [docs/abcd_experiment.md](docs/abcd_experiment.md) to freeze the A and B baseline pools, run C/D research, initialize the A/B baseline lifecycle records (C/D records are created automatically by accepted candidate evaluations), validate all four groups over 2017–2019, and execute one unified comparison:

~~~bash
python scripts/run_abcd_experiment.py --data-dir ../Alpha-Mining-Harness/data --pool-a experiment_inputs/A_frozen.json --pool-b experiment_inputs/B_frozen.json --pool-c experiment_inputs/C_frozen.json --pool-d experiment_inputs/D_frozen.json --experiment-id abcd-v1-001 --output-root results/abcd --evaluation-mode both
~~~

The script writes a manifest, validation metrics, matched factor IDs, LightGBM metrics and predictions for each eligible group, and a comparison summary. All four pool files must exist. If any group has no ACTIVE factors after common validation, that group is explicitly marked skipped; the report is not a complete four-group comparison.

## Run the frozen-pool LightGBM evaluation

The script accepts a V1-style JSON pool containing a `因子` or `factors` array:

```bash
python scripts/run_lightgbm_evaluation.py \
  --data-dir ../Alpha-Mining-Harness/data \
  --factor-pool ../Alpha-Mining-Harness/population.json \
  --output-json results/seed_pool_metrics.json \
  --output-predictions results/seed_pool_predictions.parquet
```

The model tunes its boosting iteration count on 2000–2012 / 2013–2016, refits on eligible 2000–2019 rows, and evaluates the frozen pool on 2020–2026-08-31. It reports daily Rank IC, ICIR, HAC t-statistic, coverage, positive-IC day rate, and the row counts for every split.

See [LightGBM protocol](docs/lightgbm_protocol.md) for feature construction, target definition, time purging, and limitations.

## Repository layout

```text
src/alpha_research/
  agents/       # OpenCode runtime and structured role adapters
  core/         # schemas, bounded research loop, and multi-agent manager/scheduler
  factor/       # V1 formula engine, validation, seed catalog
  evaluation/   # Rank IC/HAC and LightGBM
  memory/       # private/shared lexical memory
  storage/      # append-only experiment journal
.opencode/agents/ # least-privilege role profiles
scripts/        # single-agent and LightGBM entry points
configs/        # frozen example experiment configuration
docs/           # architecture, data, and evaluation protocols
tests/          # deterministic unit and synthetic integration tests
```

## Verification and limitations

GitHub Actions runs the unit suite and Ruff on Windows and Ubuntu with Python 3.11 and 3.13. The real-data smoke workflow downloads the V1 Parquet release, validates schemas and the seed catalog, evaluates a deterministic factor, runs a small real-data LightGBM model, and exercises 2017–2019 lifecycle validation. This does not test live OpenCode role calls or complete A/B/C/D results. Live model-backed research rounds and the full downstream experiments must still be run locally after OpenCode authentication and pool freezing. Model token/dollar cost accounting, formal ablations, transaction-cost simulation, and chunked large-panel inference remain limitations.

The previous V1 exploratory LightGBM result is only a reference point, not evidence that the new agent method improves factor discovery.
