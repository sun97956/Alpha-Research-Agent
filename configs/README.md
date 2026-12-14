# Configurations

- Commit only non-secret, reproducible experiment settings.
- Keep provider credentials, API keys, and local paths in ignored `.env` files or environment variables.
- Copy `experiment.example.yaml` into a versioned experiment-specific config before a run.
- Never change time boundaries, candidate budgets, or selection thresholds after inspecting the final evaluation period without recording a protocol revision.
