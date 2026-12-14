# Data Contract

## Source tables

The V1 market-data package currently contains:

| File | Expected role |
|---|---|
| `panel.parquet` | Daily security observations and market fields |
| `securities.parquet` | Security metadata and sector attributes |
| `membership_intervals.parquet` | Historical index membership intervals |
| `spy_benchmark.parquet` | Market benchmark return series |
| `precomp_fields.parquet` | Optional cached residual/volatility features |

Raw and derived datasets are local assets and must not be committed to this repository.

## Required invariants

1. Every signal row has a unique `date + permno` key.
2. Universe membership is point-in-time. A security is eligible on date `t` only if its membership interval includes `t`.
3. Feature values at date `t` may use data available at or before the signal timestamp only.
4. The forward label is `close(t+21) / close(t+1) - 1` for a signal after the close on `t`.
5. A training label must mature before the first validation/test signal date.
6. The final 20-trading-day signals without mature outcomes are excluded.
7. Feature missingness is retained and measured; it must not be silently replaced with zero.
8. Record source checksums, date coverage, universe definition, schema, and code revision in a manifest.

## Point-in-time caution

The current V1 engine reads sector labels from a security metadata table. Before using industry-neutralized or industry-ranked factors in a historical experiment, verify whether the sector field is historically point-in-time. If it is static/current, do not treat it as historical sector membership.

## Dataset manifest

Each model dataset should have a sidecar manifest containing:
- data version and file checksums;
- factor formula IDs and formula hashes;
- label definition and maturity rule;
- date boundaries and purge length;
- row counts, schema, missingness, and duplicate-key checks;
- feature preprocessing version.
