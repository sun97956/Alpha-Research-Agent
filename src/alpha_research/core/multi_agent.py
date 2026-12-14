"""Deterministic multi-researcher task assignment and budget allocation.

This module schedules independent research scopes. It does not call an LLM or
claim that multiple researchers have run; execution is handled by the caller.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from alpha_research.core.schemas import ResearchTask


@dataclass(frozen=True)
class ResearcherProfile:
    researcher_id: str
    specialization: str
    scope_tags: tuple[str, ...]
    research_brief: str
    context_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("researcher_id", "specialization", "research_brief"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if not self.scope_tags or any(not tag.strip() for tag in self.scope_tags):
            raise ValueError("scope_tags must contain non-empty research directions")
        if len(self.scope_tags) != len(set(self.scope_tags)):
            raise ValueError("scope_tags must be unique within a profile")


@dataclass(frozen=True)
class ResearcherBudget:
    max_hypotheses: int
    max_candidates: int
    max_evaluations: int
    max_revisions_per_candidate: int = 1


@dataclass(frozen=True)
class ResearchAssignment:
    researcher_id: str
    specialization: str
    task: ResearchTask
    research_brief: str
    private_memory_owner_id: str
    budget: ResearcherBudget


class MultiAgentScheduler:
    """Assign every requested scope to exactly one specialized researcher."""

    @staticmethod
    def _allocate(total: int, count: int) -> tuple[int, ...]:
        if total < 0:
            raise ValueError("budget totals cannot be negative")
        base, remainder = divmod(total, count)
        return tuple(base + (1 if index < remainder else 0) for index in range(count))

    def schedule(
        self,
        task: ResearchTask,
        profiles: tuple[ResearcherProfile, ...] | list[ResearcherProfile],
        *,
        total_candidate_budget: int,
        total_evaluation_budget: int,
        max_hypotheses_per_researcher: int = 4,
        max_revisions_per_candidate: int = 1,
    ) -> tuple[ResearchAssignment, ...]:
        if not profiles:
            raise ValueError("at least one researcher profile is required")
        if max_hypotheses_per_researcher < 1:
            raise ValueError("max_hypotheses_per_researcher must be positive")
        if max_revisions_per_candidate < 0:
            raise ValueError("max_revisions_per_candidate cannot be negative")
        if total_candidate_budget < len(profiles):
            raise ValueError("total_candidate_budget must provide at least one slot per researcher")

        ids = [profile.researcher_id for profile in profiles]
        if len(ids) != len(set(ids)):
            raise ValueError("researcher_id values must be unique")

        requested = set(task.scope)
        owners: dict[str, ResearcherProfile] = {}
        for profile in profiles:
            unknown = set(profile.scope_tags) - requested
            if unknown:
                raise ValueError(
                    f"researcher {profile.researcher_id} claims unknown scopes: {sorted(unknown)}"
                )
            for scope in profile.scope_tags:
                if scope in owners:
                    raise ValueError(
                        f"scope {scope!r} is assigned to multiple researchers: "
                        f"{owners[scope].researcher_id}, {profile.researcher_id}"
                    )
                owners[scope] = profile

        unassigned = requested - set(owners)
        if unassigned:
            raise ValueError(f"task scopes have no researcher assignment: {sorted(unassigned)}")

        candidate_budgets = self._allocate(total_candidate_budget, len(profiles))
        evaluation_budgets = self._allocate(total_evaluation_budget, len(profiles))
        assignments: list[ResearchAssignment] = []
        for index, profile in enumerate(profiles):
            scoped_task = replace(
                task,
                task_id=f"{task.task_id}--{profile.researcher_id}",
                research_question=(
                    f"{task.research_question}\n\n"
                    f"Assigned specialization: {profile.specialization}.\n"
                    f"Research brief: {profile.research_brief}"
                ),
                scope=profile.scope_tags,
                context_refs=task.context_refs + profile.context_refs,
            )
            assignments.append(
                ResearchAssignment(
                    researcher_id=profile.researcher_id,
                    specialization=profile.specialization,
                    task=scoped_task,
                    research_brief=profile.research_brief,
                    private_memory_owner_id=profile.researcher_id,
                    budget=ResearcherBudget(
                        max_hypotheses=max_hypotheses_per_researcher,
                        max_candidates=candidate_budgets[index],
                        max_evaluations=evaluation_budgets[index],
                        max_revisions_per_candidate=max_revisions_per_candidate,
                    ),
                )
            )
        return tuple(assignments)
