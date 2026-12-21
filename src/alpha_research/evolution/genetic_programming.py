"""Small, deterministic genetic-programming primitives for factor formulas.

The module only manipulates formula ASTs. Evaluation is injected by the caller,
so factor computation and metrics remain in the existing deterministic engine.
"""
from __future__ import annotations

import ast
import copy
import random
from dataclasses import dataclass
from typing import Callable, Iterable

from alpha_research.factor.validation import FormulaConstraints, validate_formula


TERMINALS = ("open", "high", "low", "close", "volume", "mktcap", "mktret", "ivol20", "resid_ret")
UNARY_OPS = ("neg", "abs", "log", "rank", "sign", "sqrt", "inverse", "zscore", "winsorize", "scale")
BINARY_OPS = ("delta", "ts_mean", "ts_sum", "ts_std", "ts_min", "ts_max", "ts_rank",
              "ts_median", "ts_skew", "ts_kurt", "ts_decay", "ts_count",
              "ts_argmax", "ts_argmin", "ema", "decay_linear", "ts_slope", "ts_product")
WINDOWS = (3, 5, 10, 20, 40, 60, 120, 180, 252)


@dataclass(frozen=True)
class Individual:
    formula: str
    generation: int = 0
    parents: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScoredIndividual:
    individual: Individual
    fitness: float


def _expr_nodes(tree: ast.AST) -> list[ast.AST]:
    return [n for n in ast.walk(tree) if isinstance(n, (ast.Call, ast.BinOp, ast.UnaryOp, ast.Name))]


def _replace_node(root: ast.AST, target: ast.AST, replacement: ast.AST) -> ast.AST:
    result = copy.deepcopy(root)
    target_dump = ast.dump(target, include_attributes=False)

    class Replacer(ast.NodeTransformer):
        replaced = False
        def generic_visit(self, node):
            if self.replaced:
                return node
            if ast.dump(node, include_attributes=False) == target_dump:
                self.replaced = True
                return copy.deepcopy(replacement)
            return super().generic_visit(node)

    return ast.fix_missing_locations(Replacer().visit(result))


def _random_subtree(rng: random.Random, depth: int = 0) -> ast.AST:
    if depth >= 2 or rng.random() < 0.35:
        return ast.Name(id=rng.choice(TERMINALS), ctx=ast.Load())
    kind = rng.choice(("unary", "window", "binary"))
    if kind == "unary":
        return ast.Call(func=ast.Name(id=rng.choice(UNARY_OPS), ctx=ast.Load()),
                        args=[_random_subtree(rng, depth + 1)], keywords=[])
    if kind == "binary":
        return ast.BinOp(left=_random_subtree(rng, depth + 1),
                         op=rng.choice((ast.Add(), ast.Sub(), ast.Mult(), ast.Div())),
                         right=_random_subtree(rng, depth + 1))
    return ast.Call(func=ast.Name(id=rng.choice(BINARY_OPS), ctx=ast.Load()),
                    args=[_random_subtree(rng, depth + 1), ast.Constant(value=rng.choice(WINDOWS))],
                    keywords=[])


def _valid(formula: str, constraints: FormulaConstraints) -> bool:
    return validate_formula(formula, constraints=constraints, allow_static_sector=False).accepted


def crossover(parent_a: str, parent_b: str, rng: random.Random,
              constraints: FormulaConstraints | None = None) -> str:
    """Swap one randomly selected AST subtree between two parent formulas."""
    limits = constraints or FormulaConstraints()
    a, b = ast.parse(parent_a, mode="eval"), ast.parse(parent_b, mode="eval")
    nodes_a, nodes_b = _expr_nodes(a), _expr_nodes(b)
    for _ in range(30):
        child = _replace_node(a, rng.choice(nodes_a), rng.choice(nodes_b))
        formula = ast.unparse(child)
        if _valid(formula, limits):
            return formula
    return parent_a


def mutate(formula: str, rng: random.Random,
           constraints: FormulaConstraints | None = None) -> str:
    """Apply one AST-level mutation: subtree, operator, or rolling-window change."""
    limits = constraints or FormulaConstraints()
    tree = ast.parse(formula, mode="eval")
    nodes = _expr_nodes(tree)
    for _ in range(30):
        target = rng.choice(nodes)
        replacement: ast.AST
        if isinstance(target, ast.Name) and target.id in TERMINALS:
            replacement = ast.Name(id=rng.choice(TERMINALS), ctx=ast.Load())
        elif isinstance(target, ast.Call) and isinstance(target.func, ast.Name):
            name = target.func.id
            args = copy.deepcopy(target.args)
            if name in BINARY_OPS and len(args) >= 2 and isinstance(args[-1], ast.Constant):
                args[-1] = ast.Constant(value=rng.choice(WINDOWS))
                replacement = ast.Call(func=ast.Name(id=name, ctx=ast.Load()), args=args, keywords=[])
            elif name in UNARY_OPS:
                replacement = ast.Call(func=ast.Name(id=rng.choice(UNARY_OPS), ctx=ast.Load()),
                                        args=args, keywords=[])
            else:
                replacement = _random_subtree(rng)
        else:
            replacement = _random_subtree(rng)
        candidate = ast.unparse(_replace_node(tree, target, replacement))
        if candidate != formula and _valid(candidate, limits):
            return candidate
    return formula


def evolve(
    seed_formulas: Iterable[str],
    evaluate: Callable[[str], float],
    population_size: int = 100,
    generations: int = 10,
    seed: int = 42,
    elite_count: int = 10,
    crossover_probability: float = 0.70,
    mutation_probability: float = 0.30,
    constraints: FormulaConstraints | None = None,
    seed_constraints: FormulaConstraints | None = None,
) -> tuple[list[ScoredIndividual], list[dict]]:
    """Evolve formulas; evaluate(formula) returns a finite scalar (higher is better)."""
    if population_size < 2 or generations < 1:
        raise ValueError("population_size must be >=2 and generations >=1")
    if not 1 <= elite_count < population_size:
        raise ValueError("elite_count must be between 1 and population_size-1")
    if not 0 <= crossover_probability <= 1 or not 0 <= mutation_probability <= 1:
        raise ValueError("variation probabilities must be in [0, 1]")
    limits = constraints or FormulaConstraints()
    seed_limits = seed_constraints or limits
    rng = random.Random(seed)
    population: list[Individual] = []
    seen: set[str] = set()
    for formula in seed_formulas:
        if formula not in seen and _valid(formula, seed_limits):
            population.append(Individual(formula))
            seen.add(formula)
    if not population:
        raise ValueError("no valid seed formulas were supplied")
    while len(population) < population_size:
        parent = rng.choice(population)
        child = mutate(parent.formula, rng, limits)
        if child not in seen:
            population.append(Individual(child))
            seen.add(child)
        elif len(seen) < population_size:
            population.append(parent)

    history: list[dict] = []
    scored: list[ScoredIndividual] = []
    for generation in range(generations + 1):
        scored = []
        for item in population:
            try:
                value = float(evaluate(item.formula))
                if not (value == value and abs(value) != float("inf")):
                    value = float("-inf")
            except Exception:
                value = float("-inf")
            scored.append(ScoredIndividual(item, value))
        scored.sort(key=lambda x: x.fitness, reverse=True)
        finite = [x.fitness for x in scored if x.fitness != float("-inf")]
        history.append({
            "generation": generation,
            "population": len(population),
            "valid_evaluations": len(finite),
            "best_fitness": max(finite) if finite else None,
            "mean_fitness": sum(finite) / len(finite) if finite else None,
        })
        if generation == generations:
            break
        elites = [x.individual for x in scored[:elite_count]]
        next_population = list(elites)
        while len(next_population) < population_size:
            p1 = rng.choice(elites)
            p2 = rng.choice(elites)
            child_formula = p1.formula
            if rng.random() < crossover_probability:
                child_formula = crossover(p1.formula, p2.formula, rng, limits)
            if rng.random() < mutation_probability:
                child_formula = mutate(child_formula, rng, limits)
            if not _valid(child_formula, limits):
                child_formula = p1.formula
            next_population.append(Individual(
                child_formula, generation + 1, (p1.formula, p2.formula)
            ))
        population = next_population
    return scored, history
