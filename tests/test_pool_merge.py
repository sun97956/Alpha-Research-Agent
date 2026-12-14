import json

import pytest

from scripts.merge_candidate_pools import merge_candidate_reports


def report(path, rows, round_id):
    path.write_text(
        json.dumps(
            {
                "实验轮次": round_id,
                "候选数": len(rows),
                "因子": rows,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def factor(factor_id, formula):
    return {
        "种群编号": factor_id,
        "公式": formula,
        "状态": "待人工冻结",
        "预期符号": 1,
    }


def test_merge_preserves_candidates_and_reports_cross_researcher_duplicates(tmp_path):
    first = tmp_path / "researcher_a.json"
    second = tmp_path / "researcher_b.json"
    report(first, [factor("A-01", "rank(close)"), factor("A-02", "rank(volume)")], "round-a")
    report(second, [factor("B-01", "rank(close)")], "round-b")

    merged = merge_candidate_reports([first, second])

    assert merged["候选数"] == 3
    assert [item["种群编号"] for item in merged["因子"]] == [
        "A-01", "A-02", "B-01"
    ]
    assert merged["精确重复公式组数"] == 1
    assert merged["精确重复公式"]["rank(close)"] == ["A-01", "B-01"]
    assert len(merged["来源报告"]) == 2


def test_merge_rejects_duplicate_candidate_ids(tmp_path):
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    report(first, [factor("C-01", "rank(close)")], "round-a")
    report(second, [factor("C-01", "rank(volume)")], "round-b")

    with pytest.raises(ValueError, match="duplicate candidate ID"):
        merge_candidate_reports([first, second])


def test_merge_rejects_empty_or_malformed_reports(tmp_path):
    malformed = tmp_path / "bad.json"
    malformed.write_text('{"factors": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="因子 list"):
        merge_candidate_reports([malformed])
