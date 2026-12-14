from scripts import run_multi_agent_round, run_single_agent_round


def test_single_agent_research_defaults_stop_before_common_validation(monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_single_agent_round.py",
            "--data-dir",
            "data",
            "--seed-pool",
            "pool.json",
            "--question",
            "test question",
            "--scope",
            "test scope",
        ],
    )

    args = run_single_agent_round.parse_args()

    assert args.load_end == "2015-12-31"
    assert args.data_as_of is None
    assert args.end_date == "2015-11-30"


def test_multi_agent_research_defaults_stop_before_common_validation(monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_multi_agent_round.py",
            "--data-dir",
            "data",
            "--seed-pool",
            "pool.json",
            "--profiles",
            "profiles.yaml",
            "--question",
            "test question",
        ],
    )

    args = run_multi_agent_round.parse_args()

    assert args.load_end == "2015-12-31"
    assert args.data_as_of is None
    assert args.end_date == "2015-11-30"
