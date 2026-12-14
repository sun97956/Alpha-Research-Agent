# Deterministic Multi-Agent Scheduler

## Purpose

The scheduler turns one research task into independent researcher assignments.
It is deliberately deterministic: it does not ask an LLM to choose who studies
what, and it does not claim that researchers have already executed.

## Inputs

- One parent `ResearchTask`, whose `scope` lists the research directions.
- A set of `ResearcherProfile` records. Each profile declares a stable
  researcher ID, specialization, exact scope tags, a research brief, and
  optional context references.
- A total candidate budget and a total deterministic-evaluation budget.

## Assignment rules

1. Every requested scope must be assigned.
2. A scope must belong to exactly one researcher. Overlap is rejected rather
   than silently allowing two agents to duplicate the same assignment.
3. Profiles may only claim scopes present in the parent task.
4. Each assignment receives a child task with a unique task ID, a scope limited
   to that researcher, and the specialization/brief added to its research
   question. Profile context references are appended to the parent references.
5. The private-memory owner is the assigned researcher ID. The caller must use
   that owner when retrieving private memory; it must not pass one researcher's
   private memory to another researcher.

## Budget rules

Candidate and evaluation budgets are divided evenly across profiles. Any
remainder is assigned in profile order. The total allocated budget therefore
equals the requested total exactly. At least one candidate slot is required
per scheduled researcher; evaluation budget may be zero.

## Current limitation

This is the deterministic planning layer only. It does not yet invoke
`ResearchLoop`, freeze shared-memory snapshots, defer shared-memory writes
until all independent proposals are complete, or aggregate experiment results.
Those are the next integration steps. Until then, do not describe Group D as a
completed or experimentally validated multi-agent system.

## Run the model-backed entry point

The example profile configuration is `configs/multi_agent.example.yaml`.
After installing the project and configuring OpenCode, run:

```bash
python scripts/run_multi_agent_round.py \
  --data-dir ../Alpha-Mining-Harness/data \
  --seed-pool ../Alpha-Mining-Harness/population.json \
  --profiles configs/multi_agent.example.yaml \
  --question "Which market mechanisms explain short-horizon cross-sectional returns?" \
  --candidate-budget 12 \
  --evaluation-budget 12 \
  --model provider/model
```

This is a runnable entry point, but no live provider/model result is claimed
until it has been executed with the user's local data and OpenCode credentials.
