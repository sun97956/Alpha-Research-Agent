# Minimal Single-Agent Research Loop

## Purpose

The first runnable research workflow is a bounded single round. It is designed to validate the research process before adding concurrent researchers, private/shared memory retrieval, or a model runtime.

The orchestration code is deterministic. Concrete Researcher, FactorBuilder, Reviewer, Evaluator, and optional ResultAnalyst implementations are injected as Python objects.

## Round sequence

1. Record the ResearchTask and the memory context supplied to the researcher.
2. Researcher proposes HypothesisCards. Each card must declare its expected direction and falsification criteria.
3. FactorBuilder constructs one or more FactorCandidates from each hypothesis.
4. Candidate identity, parent hypothesis, and researcher identity are checked.
5. Reviewer returns accept, revise, or reject. A revise decision may invoke FactorBuilder.revise with the exact reviewer feedback.
6. Every revised formula must preserve candidate/hypothesis/researcher IDs and expected direction, then pass the same deterministic formula validation and duplicate checks before the Reviewer sees it again.
7. The revision loop is bounded by max_revisions_per_candidate. If revision is unavailable, invalid, duplicated, or over budget, the candidate is not evaluated.
8. Only the final accept decision proceeds to numerical evaluation. DeterministicFactorEvaluator runs the final candidate formula against a single preloaded EvaluationContext.
9. Optional ResultAnalyst converts the measured result into a ResearchMemoryEntry. The memory entry must cite this round ID as an evidence source.
10. All proposals, revision requests, revised candidates, review decisions, evaluations, and memory writes are appended to an immutable round-specific JSONL ledger.

## Budget controls

ResearchLoopLimits controls:
- maximum hypotheses per round;
- maximum candidates per round;
- maximum numerical evaluations per round.

Candidate generation stops when the candidate budget is exhausted. Review decisions and evaluation outcomes are still separately recorded. A candidate that is revised and later accepted is evaluated only once, using its final formula. Unresolved revise decisions are counted separately from rejects.

A round ID is unique. Reusing a round ID with an existing ledger path raises FileExistsError rather than silently appending to a previous experiment.

## Candidate-pool handoff

Run `scripts/export_round_candidates.py` against a completed round ledger to produce a reviewable JSON report. It includes only candidates whose final Reviewer decision is accept and whose deterministic evaluation completed. The report preserves the latest revised formula and final review decision.

Every exported factor is marked `待人工冻结`. The exporter does not promote factors or infer that positive in-sample metrics prove future usefulness. A separate human review must curate the list and explicitly set selected entries to `状态: 在池` before the LightGBM pool loader treats them as active.

## Private and shared memory

MemoryStore persists two separate namespaces:
- private memory is stored in a file keyed by a one-way hash of owner_id;
- shared memory is stored separately and can be retrieved by every researcher.

The loop retrieves the researcher's private entries plus shared entries using BM25 lexical ranking over content, evidence references, and source experiment IDs. It records the exact memory entries supplied to the researcher in the round ledger.

An optional ResultAnalyst can return a ResearchMemoryEntry after candidate evaluation. Private updates must belong to the current researcher, and every update must cite the current round ID. The entry is then written to the corresponding memory namespace.

This first version is a transparent lexical baseline. It is not embedding-based semantic retrieval and does not yet summarize, merge, or expire memories.

## Core contracts

- Researcher.propose(task, relevant_memory) -> HypothesisCard[]
- FactorBuilder.construct(hypothesis, researcher_id) -> FactorCandidate[]
- Reviewer.review(hypothesis, candidate) -> ReviewDecision
- FactorBuilder.revise(hypothesis, candidate, decision, researcher_id) -> revised FactorCandidate
- DeterministicEvaluator.evaluate(candidate) -> MetricValue[]
- ResultAnalyst.analyze(hypothesis, candidate, review, metrics, round_id) -> ResearchMemoryEntry | None

A single implementation may satisfy both Researcher and FactorBuilder while the first version is developed. The separate protocols allow the roles to be split later without changing the orchestrator.

## Run with or without an LLM

The loop has no hard dependency on an LLM provider. Unit tests use small stub implementations for every role, which keeps orchestration and ledger behavior independently testable.

For model-backed execution, OpenCodeCLI invokes the OpenCode CLI in JSONL mode. OpenCodeResearcher, OpenCodeFactorBuilder, OpenCodeReviewer, and OpenCodeResultAnalyst map strict JSON responses into the V2 dataclasses. The project profiles under .opencode/agents deny all tool permissions; the model receives only the task, memory entries, hypothesis, candidate, and metrics explicitly supplied by Python.

See [OpenCode runtime adapter](opencode_runtime.md) for setup, supported event fields, quick start, and known limitations. A real provider/model smoke test has not yet been run in CI.

## Not implemented yet

- the OpenCode adapter has not yet been smoke-tested with a real provider/model in this repository;
- no concurrent or independent multi-agent scheduling is included;
- no embedding-based semantic retrieval or automatic memory summarization;
- no automatic factor lifecycle promotion or retirement policy;
- no full experiment registry beyond the round JSONL journal.

These are deliberate follow-up milestones. The first loop establishes clear inputs, outputs, ordering, budget limits, and audit records before adding runtime-specific behavior.
