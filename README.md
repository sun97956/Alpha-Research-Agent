# Alpha Research Agent

**A reproducible framework for hypothesis-driven quantitative factor research.**

This is the V2 repository. It separates LLM research decisions from deterministic factor computation, statistical evaluation, experiment records, and downstream LightGBM assessment.

**Current stage:** single-agent MVP.

The single-agent path is implemented and tested with stubs, including a bounded reviewer revision cycle. OpenCode adapters are available, but a live provider/model run and a full run against the V1 Parquet release are still pending. Multi-agent scheduling and controlled A/B/C/D experiments are not yet implemented.

## Research loop

`Research question → Hypothesis Card → Factor candidates → Static checks → Reviewer ↔ bounded revision → Deterministic evaluation → Result attribution → Memory`

The LLM proposes and explains research artifacts. Python owns formula validation, factor computation, forward-return labels, Rank IC, ICIR, HAC statistics, budgets, and experiment state.

## Experimental groups

The planned comparison is:

- **A — Seed baseline:** the frozen V1 factor pool.
- **B — Traditional search:** non-LLM or rule-based search with matched budgets.
- **C — Single agent:** one researcher with reviewer and result analyst.
- **D — Multi-agent:** independent researchers with distinct contexts and controlled collaboration.

The current runnable work is Group C's sequential single-agent MVP plus the deterministic evaluation layer. The Group D execution MVP exists with deterministic scheduling and isolated memory-context tests, but live multi-model runs and independent-context experiments remain outstanding. Groups B, controlled D experiments, ablations, and the final comparison runner remain future work. Evidence-based factor lifecycle management is implemented as a separate deterministic module.

## Frozen data chronology

| Period | Use |
|---|---|
| 2000–2012 | LightGBM iteration-count tuning train |
| 2013–2016 | LightGBM tuning validation; factor research/screening history |
| 2000–2016 | Agent factor research and candidate screening |
| 2017–2019 | Factor-pool validation, then pool freeze |
| 2000–2019 | Final downstream LightGBM training |
| 2020–2026-08-31 | Exploratory out-of-sample evaluation |

All split boundaries use a 21-trading-day purge for the 20-day forward-return label. The 2020–2026 results were inspected during earlier project work, so this is exploratory OOS, not a pristine blind test.

See [experiment protocol](docs/experiment_protocol.md) and [LightGBM protocol](docs/lightgbm_protocol.md).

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

By default, the Researcher can only see data through 2016-12-31, and candidate signal dates end at 2016-11-30. The active V1 seed factors are supplied to the model. Formula whitelist, maximum 15 operator calls, maximum 252-day rolling windows, duplicate checks, and expected-direction consistency are enforced in Python before Reviewer calls.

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

GitHub Actions runs unit tests and Ruff on Python 3.11 and 3.13. The LightGBM pipeline is covered by a small synthetic panel test. Full-data Parquet integration, a live OpenCode provider/model smoke test, model cost accounting, wiring real OOS evaluation blocks into lifecycle updates, factor-count-matched model comparisons, and all multi-agent/ablation experiments remain outstanding.

The previous V1 exploratory LightGBM result is only a reference point, not evidence that the new agent method improves factor discovery.
