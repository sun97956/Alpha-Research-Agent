# Experiments

Each experiment directory should be immutable after completion and contain:

- `config.yaml`: frozen experiment settings;
- `run_manifest.json`: code SHA, data version/checksums, timestamps, seeds, runtime versions;
- `tasks.jsonl`: agent tasks and context references;
- `hypotheses.jsonl`: hypothesis cards as written before evaluation;
- `candidates.jsonl`: all candidates, including rejected candidates;
- `reviews.jsonl`: reviewer decisions and required revisions;
- `metrics/`: deterministic candidate and pool metrics;
- `memory_updates.jsonl`: evidence-linked memory updates;
- `report.md`: summary, limitations, and next research decisions.

Do not store secrets, private provider responses that cannot be redistributed, raw datasets, or large model checkpoints in Git.
