# LightGBM Downstream Evaluation

## Objective

Compare frozen factor pools through the same downstream model. The model is a common measurement layer, not another agent: it receives factor features and a fixed future-return target, then produces predictions that are evaluated using daily Rank IC and HAC statistics.

The model must not see 2020–2026 outcomes during tuning or factor selection.

## Feature construction

For each factor formula:

1. Evaluate it with the deterministic V1-compatible formula engine.
2. Mask formula values to the point-in-time index universe on the signal date.
3. Convert values to daily cross-sectional percentile ranks.
4. Keep missing individual factor values as NaN; LightGBM handles them natively.

The evaluator first identifies stock-date rows that belong to the signal-date universe and have a mature forward-return label. It allocates a two-dimensional feature matrix only for those rows, then removes rows for which every factor is missing. This avoids constructing a full date × asset × factor tensor and copying it again during flattening.

## Target

The signal is assumed to be formed after the close on date t. For a 20-trading-day horizon:

`forward_return(t) = close(t+21) / close(t+1) - 1`

The model target is the daily cross-sectional percentile rank of this forward return, calculated among point-in-time universe members with a non-missing outcome. The reported primary metric is the daily cross-sectional Spearman Rank IC between model predictions and the raw forward return.

Forward labels use unmasked raw close prices. This avoids making the existence of a past signal's outcome depend on whether the security remains in the index during the future holding period.

## Time split and purge

| Stage | Signal dates | Purpose |
|---|---|---|
| Model tuning train | 2000–2012 | Fit a temporary model |
| Model tuning validation | 2013–2016 | Choose boosting iteration count by L2 early stopping |
| Factor research | 2000–2015 | Generate and screen formulas |
| Factor validation | 2017–2019 | Validate the frozen candidate pool |
| Final model train | 2000–2019 | Refit LightGBM with the selected iteration count |
| Exploratory test | 2020–2026-08-31 | Report OOS metrics once under the frozen protocol |

The model tuning split and factor validation split serve different purposes. The 2013–2016 block selects the model's tree count; the 2017–2019 block checks the factor pool. The final LightGBM model is refit on all eligible 2000–2019 rows.

A 20-day forward return ends at t+21. At every split, the latest training signal must have a label endpoint strictly before the next period starts. The implementation uses a default purge of 21 trading days and also computes the last eligible training signal date from the actual trading calendar.

## Model

The default implementation uses LightGBM's `LGBMRegressor` with:
- objective: regression against daily percentile-rank returns;
- learning rate: 0.03;
- 31 leaves;
- 800 maximum boosting iterations;
- early stopping after 50 rounds without validation L2 improvement;
- column and row subsampling;
- L2 regularization;
- fixed random seed 42.

All experiment groups must use the same configuration. Change hyperparameters only through a frozen experiment configuration, never by looking at the exploratory test period.

## Reported outputs

The metrics JSON records:
- selected boosting iteration;
- feature count;
- train, tuning-validation, final-train, and test row counts;
- tuning-validation mean Rank IC, ICIR, HAC t-statistic, coverage, and positive-day rate;
- exploratory-test mean Rank IC, ICIR, HAC t-statistic, coverage, and positive-day rate;
- complete model configuration.

The predictions Parquet records date, permno, prediction, target rank, and raw forward return. Keep this file local or in versioned experiment artifacts; it is not committed to Git.

## Run the seed-pool baseline

After extracting the four Parquet data files from the V1 data release and placing them in a local data directory:

```bash
python scripts/run_lightgbm_evaluation.py \
  --data-dir ../Alpha-Mining-Harness/data \
  --factor-pool ../Alpha-Mining-Harness/population.json \
  --output-json results/seed_pool_metrics.json \
  --output-predictions results/seed_pool_predictions.parquet
```

To evaluate another frozen pool, save its factor IDs and formulas in a JSON object containing a `因子` or `factors` list. Each entry needs an ID and formula; active entries should have status `在池` or `ACTIVE`.

The resulting JSON and Parquet files are local artifacts. They should be archived with the exact pool file hash, data file hashes, git commit, and configuration before comparing method groups.

## Current limitations

- The real-data smoke workflow has loaded the released V1 Parquet dataset and run deterministic factor evaluation, a one-factor LightGBM fit on a short 2020 test window, and 2017–2019 lifecycle validation. It does not yet run the complete four-group, multi-factor experiment.
- The A/B/C/D runner now selects equal-count factor pools using only 2017–2019 validation metrics and writes both full-pool and matched-pool results. A complete comparison still requires actual frozen A/B/C/D input pools.
- The eligible-row feature matrix remains dense and in memory. Very large factor pools may still require chunked feature generation or a Parquet feature cache.
- Delisting returns and historical sector point-in-time classification are not inferred if they are absent from the source data.
- 2020–2026 has been viewed in earlier exploratory runs. It is exploratory OOS, not a pristine blind test.
