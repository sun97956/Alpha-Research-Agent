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
- [x] Add tests for formula evaluation, label timing, Rank IC, HAC, and membership intervals.
- [x] Add frozen-pool LightGBM feature/target construction with point-in-time universe ranks.
- [x] Add purged model tuning, final 2000-2019 refit, and 2020-2026 exploratory predictions.
- [x] Add synthetic LightGBM pipeline tests and prediction/metrics export.
- [x] Add a real-data smoke workflow against the released V1 Parquet data, including schema checks, deterministic factor evaluation, a short LightGBM fit, and lifecycle validation.
- [ ] Run the complete multi-factor LightGBM experiment on all four frozen pools and record the full data/pool hashes.
- [ ] Verify point-in-time sector classification before enabling sector operators.

**Exit criterion:** the same config and data version produce the same factor values, labels, metrics, and experiment record.

## Milestone 2 — Single-agent research loop

- [x] Define structured hypothesis, candidate, review, and metric contracts.
- [x] Add a bounded single-round ResearchLoop with injected role interfaces.
- [x] Add candidate/review/evaluation budget enforcement.
- [x] Add append-only per-round JSONL event journal.
- [x] Add unit tests for accept/reject flow, budget behavior, and event records.
- [x] Add OpenCode CLI runtime with JSONL event parsing and bounded process execution.
- [x] Add OpenCode-backed researcher, factor-builder, reviewer, and result-analyst adapters.
- [x] Add least-privilege OpenCode agent profiles with all tools denied.
- [ ] Run a live OpenCode provider/model smoke test and verify the local authentication/configuration path.
- [x] Add bounded reviewer-guided revise-and-resubmit flow with formula revalidation, identity/direction invariants, duplicate checks, and append-only revision events.
- [x] Add reusable private/shared memory storage and BM25 lexical retrieval.
- [x] Integrate memory retrieval and evidence-linked writes into the research loop.
- [x] Add an OpenCode ResultAnalyst adapter and tests for evidence-linked memory output.
- [x] Add deterministic factor lifecycle states with post-birth OOS evidence, persistence, and ACTIVE-only frozen-pool export.
- [x] Initialize accepted, evaluated candidates as PROVISIONAL in the research ledger.
- [x] Add a 2017–2019 validation CLI that computes real Rank IC/HAC evidence and updates persisted lifecycle records; exercise it in the real-data smoke workflow.
- [ ] Run the lifecycle validator on the full live single-agent and multi-agent candidate outputs.
- [ ] Run a live fixed-budget single-agent baseline with actual model calls and full-data evaluation.

**Exit criterion:** every candidate has a pre-test hypothesis, review outcome, deterministic result, and follow-up record.

## Milestone 3 — Multi-agent independence

- [x] Implement role-specific research scopes and briefs through researcher profiles.
- [x] Isolate private memory during independent proposal generation.
- [x] Freeze one shared-memory snapshot before proposal generation and defer new memory writes until all researchers finish.
- [x] Add deterministic manager scheduling with non-overlapping scope assignment and balanced candidate/evaluation budgets.
- [x] Execute scheduled researchers through independent ResearchLoop runs (sequential orchestration; stub-tested).
- [x] Record each researcher's loaded memory context and lineage in its append-only ledger.
- [ ] Compare independent submissions before and after collaboration.
- [ ] Run live multi-model fixed-budget experiments and account for model-call costs.

**Exit criterion:** independent agents demonstrably receive distinct information and produce separately traceable submissions.

## Milestone 4 — Controlled comparison and ablation

- [ ] Run A/B/C/D under matched candidate, model-call, and evaluator budgets.
- [ ] Add no-memory, no-specialization, no-reviewer, and no-feedback ablations.
- [x] Implement validation-only feature-count matching and a unified full-pool/matched-pool LightGBM comparison runner.
- [ ] Evaluate stability across multiple time blocks.
- [ ] Report discovery quality per unit of agent and evaluator budget.

**Exit criterion:** results support a bounded statement about which mechanisms help and under what conditions.

## Milestone 5 — Confirmatory evaluation

- [ ] Freeze prompts, configs, code, data, and selection rules.
- [ ] Register an untouched future or historical holdout period.
- [ ] Run the confirmatory evaluation once.
- [ ] Publish all candidates and outcomes, not only winners.

**Exit criterion:** a confirmatory result that was not used to tune the system.
