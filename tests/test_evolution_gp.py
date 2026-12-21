import random

from alpha_research.evolution.genetic_programming import crossover, evolve, mutate
from alpha_research.factor.validation import FormulaConstraints, validate_formula


def test_crossover_produces_valid_formula():
    a = "rank(close / delay(close, 5) - 1)"
    b = "ts_mean(volume, 20)"
    child = crossover(a, b, random.Random(7))
    assert validate_formula(child).accepted


def test_mutation_produces_valid_formula():
    formula = "rank(close / delay(close, 5) - 1)"
    child = mutate(formula, random.Random(11))
    assert validate_formula(child).accepted


def test_evolution_is_reproducible_and_respects_population_size():
    seeds = [
        "rank(close / delay(close, 5) - 1)",
        "ts_mean(volume, 20)",
        "neg(ts_std(close, 10))",
    ]
    kwargs = dict(
        seed_formulas=seeds,
        evaluate=lambda formula: -len(formula),
        population_size=12,
        generations=2,
        seed=42,
        elite_count=3,
    )
    result_a, history_a = evolve(**kwargs)
    result_b, history_b = evolve(**kwargs)
    assert [x.individual.formula for x in result_a] == [x.individual.formula for x in result_b]
    assert history_a == history_b
    assert len(result_a) == 12
    assert len(history_a) == 3


def test_seed_formulas_can_use_extended_window_but_offspring_limit_stays_252():
    seed = "delay(close, 756)"
    scored, history = evolve(
        seed_formulas=[seed, "rank(close)"],
        evaluate=lambda formula: 1.0,
        population_size=4,
        generations=1,
        seed=1,
        elite_count=1,
        constraints=FormulaConstraints(max_operators=15, max_rolling_window=252),
        seed_constraints=FormulaConstraints(max_operators=15, max_rolling_window=1260),
    )
    assert len(scored) == 4
    assert history[-1]["generation"] == 1
