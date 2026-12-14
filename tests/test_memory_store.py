from alpha_research.core.schemas import ResearchMemoryEntry
from alpha_research.memory.store import MemoryStore


def memory_entry(
    memory_id,
    owner_id,
    visibility,
    content,
    experiment_id,
    entry_type="lesson",
):
    return ResearchMemoryEntry(
        memory_id=memory_id,
        owner_id=owner_id,
        visibility=visibility,
        entry_type=entry_type,
        content=content,
        source_experiment_ids=(experiment_id,),
    )


def test_private_memory_isolated_and_shared_memory_visible(tmp_path):
    store = MemoryStore(tmp_path)
    store.append(
        memory_entry(
            "M-A",
            "researcher-a",
            "private",
            "Liquidity pressure can create short-term reversal.",
            "round-a",
        )
    )
    store.append(
        memory_entry(
            "M-B",
            "researcher-b",
            "private",
            "Momentum continuation after earnings surprise.",
            "round-b",
        )
    )
    store.append(
        memory_entry(
            "M-S",
            "team",
            "shared",
            "High turnover can amplify temporary selling pressure.",
            "round-shared",
        )
    )

    visible_to_a = store.retrieve("researcher-a", "selling pressure")
    visible_ids_a = {entry.memory_id for entry in visible_to_a}
    assert visible_ids_a == {"M-A", "M-S"}

    visible_to_b = store.retrieve("researcher-b", "selling pressure")
    visible_ids_b = {entry.memory_id for entry in visible_to_b}
    assert visible_ids_b == {"M-S"}


def test_bm25_ranks_relevant_memory_and_filters_type(tmp_path):
    store = MemoryStore(tmp_path)
    store.append(
        memory_entry(
            "M-REV",
            "researcher-a",
            "private",
            "Liquidity pressure and abnormal selling may predict reversal.",
            "round-1",
            entry_type="lesson",
        )
    )
    store.append(
        memory_entry(
            "M-MOM",
            "researcher-a",
            "private",
            "Momentum continuation after a strong earnings surprise.",
            "round-2",
            entry_type="warning",
        )
    )

    results = store.search(
        owner_id="researcher-a",
        query="liquidity pressure reversal",
        limit=5,
        entry_types=("lesson",),
    )
    assert len(results) == 1
    assert results[0].entry.memory_id == "M-REV"
    assert results[0].score > 0
    assert set(results[0].matched_terms) == {"liquidity", "pressure", "reversal"}


def test_duplicate_memory_id_is_rejected_in_same_scope(tmp_path):
    store = MemoryStore(tmp_path)
    entry = memory_entry(
        "M-DUP",
        "researcher-a",
        "private",
        "Failed attempt.",
        "round-1",
    )
    store.append(entry)
    try:
        store.append(entry)
    except ValueError as exc:
        assert "duplicate memory_id" in str(exc)
    else:
        raise AssertionError("duplicate memory id should be rejected")
