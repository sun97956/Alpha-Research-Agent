# OpenCode Runtime Adapter

## Scope

OpenCode is the first LLM runtime adapter for V2. It provides hypothesis and formula generation, review, and result attribution. It does **not** calculate factor values, Rank IC, ICIR, HAC statistics, coverage, redundancy, or model performance.

Those numerical operations remain in the deterministic Python evaluation layer.

## Runtime protocol

The adapter uses the documented headless CLI interface:

```bash
opencode run --format json --agent quant-researcher --archived
```

The prompt is sent through stdin rather than placed on the command line. This avoids shell interpolation and keeps long memory/context payloads out of the OS argument list. A model can be selected per run with --model provider/model; when omitted, OpenCode uses its configured project/session default.

OpenCode's --format json emits newline-delimited JSON events. The current adapter reads:
- text: assistant text in part.text; consecutive text events are concatenated;
- tool_use: tool name and final status, retained as runtime metadata;
- error: structured run error.

Other event types such as step boundaries are retained in the raw event tuple but do not become model output. Missing text, malformed JSONL, multiple session IDs, a non-zero exit code, or output above the configured maximum are treated as errors.

Official CLI docs: https://opencode.ai/docs/cli/commands/
OpenCode CLI event emitter implementation: https://github.com/anomalyco/opencode/blob/dev/packages/cli/src/run/noninteractive.ts

## Global model-invocation budget

`OpenCodeCLI` supports a hard cap through `max_calls`. The counter is shared
by every role adapter using that CLI instance, so a multi-agent round has one
global limit across all researchers, builders, reviewers, and analysts.
Attempts that time out or fail still consume one invocation. Calls beyond the
limit are rejected before starting another process.

Both round scripts expose `--llm-call-budget` (default: 64) and report actual
invocations in their JSON summary. Use the same value for single-agent and
multi-agent comparisons. If the cap is exhausted, the current round stops with
a budget error; inspect its append-only ledgers before deciding whether to
resume or rerun. This counts CLI invocations, not provider tokens or monetary
cost, which remain separate measurements.

## Role adapters

| Role ID | Python implementation | Output |
|---|---|---|
| quant-researcher | OpenCodeResearcher | HypothesisCard[] |
| factor-builder | OpenCodeFactorBuilder | FactorCandidate[] |
| factor-reviewer | OpenCodeReviewer | ReviewDecision |
| result-analyst | OpenCodeResultAnalyst | ResearchMemoryEntry or None |

The Python adapters parse JSON strictly and construct V2 dataclasses. IDs are assigned by the orchestrator/adapter rather than trusted to the model. The formula-builder's expected direction must match the hypothesis' predeclared direction.

## Least-privilege agent profiles

The repository includes four project agent profiles under .opencode/agents/. Each profile sets:
- a primary agent ID used explicitly by the Python adapter;
- a small maximum number of model steps;
- an ordered permission rule that denies all tools.

These agents therefore receive their work through the prompt and must return a text response. They do not need filesystem reads, shell execution, code edits, web search, or MCP access for this MVP. OpenCode permission rules are documented at https://opencode.ai/docs/agents/.

If a later researcher needs external references or data tools, grant a narrowly scoped permission to that specific agent and record exactly which context and tools were available in the experiment ledger. Never give a research agent access to the future evaluation labels or test-period outcomes.

## Credentials and model selection

Install OpenCode using its official installation instructions, then authenticate a provider in the local OpenCode environment. Do not commit provider keys, exported credentials, or auth files to this repository.

Useful local checks:

```bash
opencode --version
opencode auth list
opencode models
```

Choose an available model from opencode models. Provider configuration and credentials are project/environment-specific; a model ID that is not enabled or authenticated will fail at run time.

## Python quick start

```python
from alpha_research.agents import (
    OpenCodeCLI,
    OpenCodeFactorBuilder,
    OpenCodeResearcher,
    OpenCodeReviewer,
    OpenCodeResultAnalyst,
)
from alpha_research.core import ResearchLoop
from alpha_research.evaluation import (
    DeterministicFactorEvaluator,
    load_evaluation_context,
)
from alpha_research.factor.validation import FormulaConstraints
from alpha_research.memory import MemoryStore

cli = OpenCodeCLI(
    model="provider/model",  # choose an ID shown by opencode models
    cwd=".",                 # project root containing .opencode/agents/
)

context = load_evaluation_context(
    data_dir="./data",
    load_end="2015-12-31",
    horizon=20,
)

evaluator = DeterministicFactorEvaluator(
    context=context,
    start_date="2000-01-03",
    end_date="2015-11-30",
    constraints=FormulaConstraints(
        max_operators=15,
        max_rolling_window=252,
    ),
)

loop = ResearchLoop(artifact_root="experiments")
memory = MemoryStore("memory")

# Construct ResearchTask, then call loop.run_round(...) with:
# researcher=OpenCodeResearcher(cli),
# factor_builder=OpenCodeFactorBuilder(cli),
# reviewer=OpenCodeReviewer(cli),
# evaluator=evaluator,
# analyst=OpenCodeResultAnalyst(cli),
# memory_store=memory.
```

For the first model-backed run, start with one researcher and a small candidate/evaluation budget. Inspect the saved JSONL ledger and generated hypotheses/formulas before increasing the budget.

## Testing and limitations

The CLI event parser and role adapters have unit tests with a fake process runner. These tests validate command construction, JSONL parsing, schema mapping, error handling, and the direction/round-ID invariants without requiring a provider account.

The repository has **not** yet completed a live OpenCode model call in CI or a full fixed-budget single-agent experiment. A local smoke test with a configured provider is still required before treating model integration as operational.

The adapter currently uses one OpenCode CLI invocation per role call; session memory is passed explicitly from V2 MemoryStore rather than relying on an implicit persistent model session. It does not yet implement retry/revision turns, parallel model calls, token/cost budget accounting, or model-response cache.
