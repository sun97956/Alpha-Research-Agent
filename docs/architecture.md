# V2 Architecture

## 1. Design objective

The system should reproduce the reasoning structure of quantitative research:

`Research question → Hypothesis → Factor construction → Test → Diagnosis → Memory → Next hypothesis`

The key research question is whether independently developed hypotheses and research contexts help agents explore a broader, less redundant factor space and learn from prior experiments.

This is not simply a system in which several LLMs generate formulas in parallel. Each role must have a defined input, output, and reason to exist.

## 2. Components and contracts

### Research Manager

**Input:** experiment specification, current research state, global budget, shared memory index.

**Responsibilities:**
- identify the current research question;
- allocate bounded tasks to researchers;
- ensure researchers receive distinct scopes or contexts;
- coordinate review and deterministic evaluation;
- stop or redirect work when budgets or research constraints are reached.

**Output:** a round plan and a traceable list of assigned tasks. It does not invent numerical factor performance.

### Researcher agents

Each researcher owns a research direction or specialized context. Researchers should not merely receive different labels while seeing identical prompts and materials.

**Input:** research task, role-specific context, relevant private memory, permitted data references, and budget.

**Output:** one or more structured hypothesis cards and candidate factor specifications.

The initial roles are suggestions, not fixed scientific truths. The role design itself must be evaluated through ablation.

### Reviewer

The reviewer evaluates the reasoning *before* expensive factor evaluation.

It checks:
- whether the economic mechanism is explicit and falsifiable;
- whether expected direction is stated before testing;
- whether the formula follows from the hypothesis;
- whether the candidate is syntactically valid and within the operator whitelist;
- whether the candidate is a trivial duplicate or near-duplicate of known work;
- whether the claimed novelty is supported by the available lineage and memory.

The reviewer can accept, request revision, or reject. Numerical performance is not a review input at this stage.

### Factor engine

A deterministic Python engine evaluates approved formulas against point-in-time data. It owns:
- formula parsing and operator whitelist;
- historical universe membership;
- feature calculation;
- forward-return labels;
- missing-value and coverage rules.

LLMs do not calculate IC, ICIR, correlation, or model metrics.

### Evaluator

The evaluator returns auditable metrics and diagnostics:
- daily Rank IC and ICIR;
- HAC-adjusted statistical evidence;
- coverage and effective cross-section sizes;
- stability across time blocks;
- correlation and incremental information against the existing pool;
- downstream model contribution under a frozen LightGBM protocol.

All comparisons must use the same label, data version, date boundaries, and preprocessing.

### Result Analyst

The analyst explains what happened after the deterministic evaluator has produced metrics. It should distinguish:
- supported observations;
- plausible mechanisms;
- unresolved causes;
- next experiments that can discriminate between explanations.

It must not convert weak or noisy results into confident causal stories.

### Memory and lineage

Memory has three related but distinct stores:

1. **Private researcher memory:** a researcher's own hypotheses, attempts, dead ends, and role-specific lessons.
2. **Shared research memory:** reusable findings, factor definitions, prior evidence, and known failure modes visible to the research team.
3. **Experiment and factor lineage:** immutable links from task → hypothesis → candidate → review → run → metrics → decision → follow-up.

Memory entries should be evidence-linked. A statement such as "long windows worked" is not reusable memory unless it points to the exact experiment, metric, period, and limitations.

## 3. Round execution

1. Manager selects a research question and writes a round plan.
2. Researchers independently create hypothesis cards.
3. Reviewer checks hypotheses and candidate formulas.
4. Formula and static safety checks run deterministically.
5. Approved candidates are evaluated on the research-training period.
6. Evaluator performs quality, stability, redundancy, and incremental-value tests.
7. Analyst attributes outcomes against the original hypothesis.
8. Memory and lineage are updated with successes, failures, and uncertainty.
9. Manager chooses whether to deepen, modify, combine, or abandon the research direction.

The sequence is deliberately staged. Expensive evaluation happens only after cheap validity and review checks.

## 4. Independent exploration vs collaboration

Independence is created by controlling information flow, not just by launching parallel processes:
- distinct research briefs and initial contexts;
- private memory that is not automatically shared;
- no live visibility into other researchers' candidate formulas before their independent submissions;
- a common evaluator and shared factual result registry after submission.

After independent submissions, researchers may receive selected shared findings for a second collaborative round. The experiment log must record exactly which information each agent saw and when.

## 5. Runtime boundary

OpenCode is an agent runtime and tool execution layer. It is not the research methodology itself.

This repository owns the role contracts, scheduling rules, schemas, state transitions, evaluator interfaces, budgets, and audit trail. A runtime can be swapped without changing the experiment protocol.

## 6. Non-goals for the first milestone

- no autonomous brokerage or live trading;
- no LLM-generated metric values;
- no self-modifying evaluator or time-split rules;
- no dynamic strategy selection based on a repeatedly inspected final test set;
- no claims of multi-agent superiority before matched-budget comparisons and ablations.


## 7. Current implementation boundary

The repository now contains:
- a V2-owned copy of the V1 deterministic formula engine;
- point-in-time membership masking and separate raw-price label construction;
- formula validation and deterministic Rank IC / ICIR / HAC metrics;
- a reusable evaluation context that loads the panel once per round;
- a bounded single-round ResearchLoop with injected role protocols;
- an append-only JSONL event journal.

The ResearchLoop currently runs sequentially. A single Python object can implement both Researcher and FactorBuilder during the MVP. Reviewer decisions are recorded as accept/revise/reject; only accepted candidates enter evaluation. Revision retries, LLM runtime integration, memory retrieval, and concurrent multi-agent scheduling remain future work.

The optional analyst interface can return evidence-linked memory entries, but there is not yet a reusable memory store or retrieval policy. Do not describe this as a completed memory architecture.


## 8. Memory implementation boundary

The first memory implementation stores private and shared entries in separate append-only JSONL files. A researcher receives only its own private entries plus shared entries. Retrieval uses deterministic BM25 lexical ranking over memory content and evidence references.

The optional ResultAnalyst protocol can return an evidence-linked ResearchMemoryEntry. The research loop checks private ownership and requires the current round ID in source_experiment_ids before persisting it.

This provides storage, isolation, and reproducible lexical retrieval. It is not yet semantic vector search, automatic summarization, memory consolidation, or learned memory ranking.


## 9. OpenCode runtime boundary

The OpenCode CLI is an optional model runtime, not the research orchestrator. The current adapter uses the documented headless JSONL interface and maps text/error/tool events into a bounded run result. Four project agents are configured under .opencode/agents with all tool permissions denied.

Python owns role inputs, strict JSON parsing, dataclass validation, candidate IDs, expected-direction invariants, and state transitions. The factor engine and deterministic evaluator remain separate. The model cannot edit source files, run shell commands, inspect raw market data, or compute empirical metrics through these role profiles.

A fake-process test suite verifies command construction, JSONL parsing, errors, and role output contracts. A live provider/model smoke test and cost/budget instrumentation are still pending.