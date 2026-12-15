# First live smoke test

## Purpose

Verify that the V1 Parquet release, V1 seed catalog, OpenCode runtime, role
adapters, sequential multi-agent manager, deterministic evaluator, memory, and
experiment ledgers work together once. This is an integration check, not an
experiment measuring predictive performance.

## 1. Prepare local files

Clone both repositories side by side:

```text
workspace/
  Alpha-Research-Agent/
  Alpha-Mining-Harness/
    population.json
    data/
      panel.parquet
      securities.parquet
      membership_intervals.parquet
      spy_benchmark.parquet
```

Download the `data.zip` asset from the Alpha-Mining-Harness GitHub Release
named `data`, extract the four required Parquet files into
`Alpha-Mining-Harness/data/`, and keep all data files out of Git.

From the Alpha-Research-Agent root, install dependencies:

```bash
pip install -e ".[dev]"
```

## 2. Run preflight

```bash
python scripts/preflight_smoke_test.py \
  --data-dir ../Alpha-Mining-Harness/data \
  --seed-pool ../Alpha-Mining-Harness/population.json \
  --require-opencode
```

The preflight reads Parquet metadata (not the full panel into memory), verifies
the required files and columns, and confirms that the seed pool has at least
one active factor. It also checks that the OpenCode executable is on PATH.
Then verify provider credentials and model availability manually:

```bash
opencode auth list
opencode models
```

Do not paste credentials or auth output containing secrets into experiment
artifacts or GitHub.

## 3. Run the bounded round

Use `configs/multi_agent.smoke.yaml`, which assigns one researcher to reversal
and one to liquidity. Start with 4 candidate slots, 4 evaluation slots, and a
global cap of 20 OpenCode invocations. Select an actual model ID from
`opencode models`:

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

The evaluator currently loads the complete panel through `--load-end`.
Therefore the small budgets reduce model/evaluation work, but do not reduce the
Parquet data loaded into memory. Run on a machine with enough RAM for the
existing full-history wide-panel evaluation. No researcher should receive
2017–2019 validation outcomes or 2020–2026 exploratory OOS outcomes.

## 4. Acceptance checklist

A successful run should satisfy all of the following:

- preflight reports all four required Parquet tables and a nonzero active seed
  factor count;
- OpenCode starts successfully and the global invocation count does not exceed
  20;
- both researcher ledgers exist and contain their own task/hypothesis/candidate
  events;
- formulas pass deterministic static validation before evaluation;
- every attempted evaluation is recorded with deterministic metrics or an
  explicit failure/rejection event;
- the round summary reports scope coverage, formula duplicates, candidate and
  evaluation budget utilization, and model invocation usage;
- private memories remain researcher-specific and shared context is frozen
  before either researcher runs.

A run can stop early because a model response is malformed, a formula is
invalid, an evaluator rejects a candidate, or the invocation budget is
exhausted. Preserve the ledgers and error output; do not silently increase
budgets or change dates to make a failed run appear successful.

## 5. What this test does not prove

It does not establish that multi-agent research is better than single-agent
research, that a discovered factor is robust, or that 2020–2026 is a blind
test. After the smoke test, follow [the A/B/C/D execution manual](abcd_experiment.md): snapshot B before V1 window-3 validation, run C/D with the same 2015-12-31 information cutoff, initialize the A/B baseline lifecycle records (C/D lifecycle records are already created by accepted candidate evaluations) and validate all four pools on 2017–2019, then run the full-pool and feature-count-matched comparison with one shared LightGBM protocol.
