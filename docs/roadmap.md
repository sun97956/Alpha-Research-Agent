# Development Roadmap

## Milestone 0 — Repository and protocol foundation

- [x] Create the V2 repository.
- [x] Define research objective and A/B/C/D experiment groups.
- [x] Record the exploratory LightGBM reference and its blind-test limitation.
- [ ] Add typed research artifacts and validation tests.
- [ ] Add a dataset manifest validator and deterministic evaluator interface.

**Exit criterion:** a reproducible experiment can be described and validated without invoking an LLM.

## Milestone 1 — Deterministic quantitative core

- [ ] Connect the existing point-in-time market data engine.
- [ ] Freeze label, universe, feature availability, and purge rules.
- [ ] Implement formula parser, whitelist, and factor calculation adapter.
- [ ] Implement daily IC/Rank IC, ICIR, HAC inference, coverage, stability, and redundancy.
- [ ] Implement factor-pool lifecycle and immutable candidate ledger.
- [ ] Reproduce the seed-pool baseline end to end.

**Exit criterion:** the same config and data version produce the same factor metrics and experiment record.

## Milestone 2 — Single-agent research loop

- [ ] Define a structured hypothesis card.
- [ ] Build a researcher that produces hypotheses before formulas.
- [ ] Add reviewer checks and deterministic formula validation.
- [ ] Add result attribution and memory updates.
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
