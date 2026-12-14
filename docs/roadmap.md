# Development Roadmap

## Milestone 0 — Repository and protocol foundation

- [x] Create the V2 repository.
- [x] Define research objective and A/B/C/D experiment groups.
- [x] Record the exploratory LightGBM reference and its blind-test limitation.
- [x] Add typed research artifacts and validation tests.
- [x] Add a deterministic evaluator interface and core metric tests.

**Exit criterion:** a reproducible experiment can be described and validated without invoking an LLM.

## Milestone 1 — Deterministic quantitative core

- [x] Port the V1 formula engine into the V2 package with configurable data paths.
- [x] Preserve point-in-time membership masking for signal features.
- [x] Separate unmasked forward-return prices from masked signal features.
- [x] Implement formula whitelist, operator-count, and rolling-window validation.
- [x] Implement daily Rank IC, ICIR, coverage, and Newey-West HAC t-statistics.
- [x] Add an end-to-end formula evaluation runner and CLI.
- [ ] Add data manifest/checksum validation and an integration test against the full Parquet dataset.
- [ ] Verify point-in-time sector classification before enabling sector operators.

**Exit criterion:** the same config and data version produce the same factor values, labels, metrics, and experiment record.

## Milestone 2 — Single-agent research loop

- [ ] Define a round-level research state machine.
- [ ] Build a researcher that proposes hypotheses before formulas.
- [ ] Add reviewer checks and deterministic formula validation.
- [ ] Add result attribution and evidence-linked memory updates.
- [ ] Run a fixed-budget single-agent baseline.

**Exit criterion:** every candidate has a pre-test hypothesis, review outcome, deterministic result, and follow-up record.

## Milestone 3 — Multi-agent independence

- [ ] Implement role-specific research contexts.
- [ ] Isolate private memory during independent proposal generation.
- [ ] Add shared memory only at a defined stage.
- [ ] Add manager scheduling and budget enforcement.
- [ ] Record exact context visibility and agent lineage.

**Exit criterion:** independent agents demonstrably receive distinct information and produce separately traceable submissions.

## Milestone 4 — Controlled comparison and ablation

- [ ] Run A/B/C/D under matched candidate and compute budgets.
- [ ] Add no-memory, no-specialization, no-reviewer, and no-feedback ablations.
- [ ] Compare full pools and feature-count-matched pools.
- [ ] Evaluate stability across multiple time blocks.
- [ ] Report discovery quality per unit of agent and evaluator budget.

**Exit criterion:** results support a bounded statement about which mechanisms help and under what conditions.

## Milestone 5 — Confirmatory evaluation

- [ ] Freeze prompts, configs, code, data, and selection rules.
- [ ] Register an untouched future or historical holdout period.
- [ ] Run the confirmatory evaluation once.
- [ ] Publish all candidates and outcomes, not only winners.

**Exit criterion:** a confirmatory result that was not used to tune the system.
