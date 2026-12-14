# V2 Experiment Protocol

## 1. Main research question

Under the same data, search space, compute budget, and deterministic evaluator, does a multi-agent research process discover a factor pool with stronger and more robust incremental predictive information than a seed pool, conventional search, or a single agent?

A high in-sample IC by itself is not evidence of success.

## 2. Comparison groups

| Group | Method | Purpose |
|---|---|---|
| A | Frozen seed factor pool | Measures the value of the original factor library |
| B | Traditional Agent evolutionary search (V1 Alpha-Mining-Harness) | Controls for the previous agent-based factor-evolution workflow |
| C | Single-agent researcher | Tests whether one agent can improve the pool |
| D | Multi-agent researchers | Tests the contribution of independent research contexts and collaboration |

The groups must start from the same seed pool and use the same formula whitelist, maximum complexity, data, labels, and deterministic evaluator.

Candidate budgets and downstream model budgets must be matched. If exact matching is impossible, report actual usage and compare performance per unit of budget. Match the global OpenCode invocation cap as well as candidate and evaluator budgets; report actual invocation counts. The invocation cap is not a token or dollar-cost cap.

## 3. Data chronology

The frozen chronology is split into distinct roles:

- **2000–2015:** factor research and candidate selection for all A/B/C/D groups. Candidate signals end at 2015-11-30, with market context available through 2015-12-31 so 20-trading-day labels are mature. The V1 traditional-search third window also uses 2006–2015 as its search sample; its post-search population must be snapshotted before the 2016–2019 validation script runs.
- **2017–2019:** common factor-pool validation for A/B/C/D. Initialize baseline A/B lifecycle records at the common cohort freeze date (2015-12-31), and use the same deterministic lifecycle policy for all groups. These years must not be exposed to hypothesis generation or formula modification. The 2016 calendar year is not used for factor generation or factor-pool selection; it remains within the downstream LightGBM tuning validation span.
- **2020 onward:** exploratory out-of-sample evaluation using the frozen factor pool and downstream model protocol.

For LightGBM tree-count tuning, use a separate inner split inside the pre-2020 model-development history: train on 2000–2012 and choose the iteration count on 2013–2016, with a 21-trading-day purge. Then refit the final downstream model on all eligible 2000–2019 observations before evaluating 2020 onward. This keeps model tuning separate from the common 2017–2019 factor-validation period.

Important limitation: the 2020–2026 LightGBM results were already inspected in earlier project work. They are therefore not a pristine blind test and must not be used repeatedly for method selection. The current result is an exploratory reference. For confirmatory claims, freeze the full protocol and use genuinely unseen future data or another untouched period.

## 4. Label and timing

The existing project label is:

`forward_return_t = close(t+21) / close(t+1) - 1`

This assumes the signal is formed after the close on day `t`; the holding return starts at the next close. The signal's label is mature only after the close at `t+21`.

For a split boundary, the training sample must exclude signals whose label endpoint enters the next evaluation period. Apply at least a 21-trading-day purge for the current label definition. The final 20-day labels without an available endpoint must be excluded.

Feature calculations may use signal-day and historical information only. Historical rolling warm-up may use prior data, including 2019 history for early 2020 signals, but must not use future values.

## 5. Candidate-level evaluation

### 5.1 Hard validity checks

- formula parses and uses only approved fields/operators;
- operator count and rolling windows respect frozen limits;
- no future references or non-point-in-time inputs;
- sufficient coverage and cross-sectional count;
- exact duplicate and semantic/empirical redundancy checks;
- stable, reproducible formula fingerprint and lineage.

### 5.2 Predictive evidence

Record daily Rank IC, mean Rank IC, ICIR, HAC t-statistics, coverage, and cross-sectional counts. For candidate comparisons, compare on matched dates and the same stock universe.

Because many candidates are tested, report the number of attempted candidates and apply a predeclared multiple-testing policy. Do not report only the best candidate.

### 5.3 Incremental information

A candidate can have positive IC while adding little to an existing pool. Evaluate:
- residual or conditional predictive power after controlling for the existing pool;
- correlation and redundancy relative to existing factors;
- change in downstream model performance when adding the candidate or candidate group.

## 6. Factor lifecycle

A factor should not be retired solely because one validation window has a negative estimate. Record lifecycle state and accumulated post-birth OOS evidence.

Suggested states:
- `PROVISIONAL`: created, insufficient OOS evidence;
- `ACTIVE`: evidence supports continued use;
- `WATCH`: recent evidence weakens or conflicts;
- `QUARANTINE`: temporarily excluded pending diagnosis;
- `RETIRED`: accumulated evidence supports removal.

For this retrospective experiment, `birth_period_end` is the frozen information cutoff (2015-12-31), while `born_at` records when the lifecycle record was actually initialized. The 2017–2019 blocks are historical holdout evidence after that cutoff; this emulates a point-in-time research protocol, but it is not a contemporaneous live factor birth. Do not backfill evidence from before the common cutoff.

## 7. Downstream LightGBM protocol

The current V2 implementation uses:
- one frozen factor pool as the feature set;
- each factor transformed to a daily cross-sectional percentile rank;
- forward 20-trading-day return transformed to a daily cross-sectional percentile-rank regression target;
- LightGBM tree-count tuning on 2000–2012 training rows and 2013–2016 validation rows;
- a 21-trading-day purge at the tuning boundary;
- final refitting on all eligible 2000–2019 rows, with the final label-maturity purge before 2020;
- one exploratory evaluation on 2020–2026;
- daily Rank IC, ICIR, positive-day rate, coverage, cross-sectional counts, and HAC t-statistics.

The evaluator uses the point-in-time membership mask for features and target ranking at the signal date. Forward-return labels are calculated from unmasked raw close prices so a stock leaving the index during the holding period does not lose its outcome merely because of future membership.

For a fair A/B/C/D comparison, every group must use the same:
- feature preprocessing and label;
- time split and purge;
- model class and hyperparameter-selection rule;
- random seeds and evaluation metric;
- feature-count control where pool sizes differ.

Report both the full discovered pool and a feature-count-matched comparison. Otherwise, gains may be caused only by feeding more features into the model.

## 8. Agent-system metrics

Predictive metrics alone cannot establish that a multi-agent system is better at research. Record:
- hypothesis acceptance rate;
- candidate formula validity rate;
- candidate-to-OOS-confirmation rate;
- duplicate/redundant research rate;
- proportion of candidates with explicit falsification criteria;
- repeated failed directions;
- improvement after feedback;
- useful discoveries per LLM call, tool call, wall-clock time, and evaluator run.

## 9. Ablations

At minimum compare the full system with:
- no private memory;
- no shared memory;
- no researcher specialization/independent contexts;
- no reviewer;
- no result attribution feedback;
- static round allocation instead of dynamic scheduling.

Change one mechanism at a time where practical, keeping the same overall budget.

## 10. Reproducibility record

Every experiment must store:
- experiment ID and parent experiment ID;
- code commit SHA;
- data version and checksums;
- seed pool version;
- full configuration and random seeds;
- model/runtime/provider versions;
- agent prompts and tool permissions;
- agent-visible context and memory references;
- complete candidate ledger, including rejected candidates;
- evaluator version and full metrics;
- budget consumption and termination reason.

Freeze this protocol before any confirmatory test. Deviations must be recorded as protocol changes, not silently applied.
