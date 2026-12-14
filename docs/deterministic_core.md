# Deterministic Quantitative Core

## Scope

The first implementation milestone connects the V1 formula semantics to a V2-owned package and separates formula computation, label construction, and metric calculation.

The LLM/agent layer must never calculate Rank IC, ICIR, coverage, correlations, or HAC statistics. It can propose a formula and explain a result, but the code in this module owns the numbers.

## Modules

| Module | Responsibility |
|---|---|
| `factor/formula_engine.py` | Formula AST evaluation, operator whitelist, panel loading |
| `factor/validation.py` | Operator count, rolling-window limit, static formula validation |
| `evaluation/labels.py` | Forward-return label construction |
| `evaluation/metrics.py` | Daily Rank IC, ICIR, Newey-West HAC t-stat, coverage |
| `evaluation/runner.py` | End-to-end formula-to-metrics runner and CLI |

## V1 engine adaptation

The V1 formula engine has been ported into this repository so V2 is not required to import the old repository at runtime. Formula operators retain the V1 definitions.

Data paths are now configurable:
- call `formula_engine.configure(data_dir=..., load_end=...)`;
- or set `ALPHA_RESEARCH_DATA_DIR` before running Python;
- the expected Parquet filenames are listed in the data contract.

The engine only computes formula values and validates expression structure. It does not choose factors or assign research lifecycle states.

## Point-in-time signal universe vs forward label

This distinction is mandatory.

1. Formula inputs are masked by the S&P 500 membership interval at the signal date. A stock outside the point-in-time universe has missing signal features.
2. Forward-return labels are calculated from the unmasked raw close-price panel.
3. A stock that leaves the index during the forward holding period is not automatically stripped of its return label merely because it is no longer a member on the later date.

The engine's `load_wide(include_raw_close=True)` returns the regular formula fields plus `raw_close`. The evaluator removes `raw_close` from the formula namespace and uses it only to build labels.

This prevents future index membership from deciding whether a past signal has a valid outcome. It does not by itself solve delisting-return coverage or stale/missing price observations; those remain data-quality checks.

## Label

For a signal formed after the close on date t:

`forward_return(t) = close(t+21) / close(t+1) - 1`

for a 20-trading-day horizon. The final signals without a mature endpoint are naturally missing.

Training/validation/test splits must purge any training signal whose label endpoint crosses the next split boundary.

## Rank IC

For each signal date:
1. Intersect non-missing factor values and forward returns.
2. Require at least 30 observations by default.
3. Convert both vectors to average cross-sectional ranks.
4. Compute the Pearson correlation of those ranks.

This is the daily Spearman Rank IC definition used by V1.

The summary reports mean daily Rank IC, sample standard deviation, ICIR (mean divided by standard deviation), positive-IC day rate, mean cross-sectional size, and coverage.

## HAC statistic

The mean Rank IC is serially dependent, especially with overlapping 20-day forward returns. The evaluator therefore reports a Newey-West HAC t-statistic using a Bartlett kernel and a default maximum lag of 20.

The exact estimator is implemented in `newey_west_mean_tstat`. Comparisons must keep the HAC lag rule fixed across experiment groups.

## Formula validation

Default constraints:
- maximum 15 function/operator calls;
- maximum rolling window 252 trading days;
- only names and operators in the V1 engine whitelist;
- rolling windows must be positive integer constants;
- static `rank_sector` and `sector_mean` are rejected by default.

The two sector operators use `securities.parquet` static sector labels in V1. Until historical point-in-time sector classifications are verified, enabling these operators requires an explicit `allow_static_sector=True` opt-in. Do not use them in the main experiment by default.

Coverage is checked after formula evaluation, not by the static AST validator.

## CLI

From the repository root, after installing the package:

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

The output is a JSON record with formula hash, label definition, requested date interval, and deterministic metrics.

## Current limitations

- The V1 formula language is preserved; it is not yet a new factor DSL.
- Data loading is still wide-panel based and intended for the current dataset size.
- Sector labels are not treated as historically point-in-time.
- Newey-West lag count is fixed by config; no automatic lag selection is performed.
- HAC t-statistics are evidence summaries, not a multiple-testing correction.
- No candidate lifecycle decision is made by the evaluator; that policy belongs in a separate research-selection layer.
