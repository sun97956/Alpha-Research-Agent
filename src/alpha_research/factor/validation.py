"""Static formula validation shared by research agents and deterministic tools."""
from __future__ import annotations

import ast
from dataclasses import dataclass

from alpha_research.factor import formula_engine


@dataclass(frozen=True)
class FormulaConstraints:
    max_operators: int = 15
    max_rolling_window: int = 252
    def __post_init__(self) -> None:
        if self.max_operators < 0:
            raise ValueError("max_operators cannot be negative")
        if self.max_rolling_window < 1:
            raise ValueError("max_rolling_window must be positive")


@dataclass(frozen=True)
class FormulaValidation:
    accepted: bool
    formula: str
    operator_count: int
    reasons: tuple[str, ...]


def validate_formula(
    formula: str,
    constraints: FormulaConstraints | None = None,
    allow_static_sector: bool = False,
) -> FormulaValidation:
    """Check syntax, engine whitelist, operator count, and rolling-window limits."""
    limits = constraints or FormulaConstraints()
    reasons: list[str] = []

    try:
        tree = ast.parse(formula, mode="eval")
    except SyntaxError as exc:
        return FormulaValidation(
            accepted=False,
            formula=formula,
            operator_count=0,
            reasons=(f"syntax error: {exc.msg}",),
        )

    allowed_node_types = (
        ast.Expression,
        ast.Constant,
        ast.Name,
        ast.Load,
        ast.UnaryOp,
        ast.USub,
        ast.BinOp,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Div,
        ast.Call,
    )
    unsupported = [
        type(node).__name__
        for node in ast.walk(tree)
        if not isinstance(node, allowed_node_types)
    ]
    if unsupported:
        reasons.append(
            "unsupported expression structure: " + ", ".join(sorted(set(unsupported)))
        )

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                reasons.append("only numeric constants are permitted")
        if isinstance(node, ast.Call) and node.keywords:
            reasons.append("keyword arguments are not supported in factor formulas")

    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    operator_count = len(calls)

    if operator_count > limits.max_operators:
        reasons.append(
            f"operator count {operator_count} exceeds limit {limits.max_operators}"
        )

    allowed, whitelist_reasons = formula_engine.check_whitelist(
        formula, allow_static_sector=allow_static_sector
    )

    if not allowed:
        reasons.extend(whitelist_reasons)

    # For rolling operators, the final argument is the window, except
    # ts_quantile(a, d, q), whose second argument is the window.
    rolling_names = formula_engine.WINDOW_OPS | {"ts_quantile"}
    for call in calls:
        if not isinstance(call.func, ast.Name) or call.func.id not in rolling_names:
            continue
        window_arg_index = 1 if call.func.id == "ts_quantile" else len(call.args) - 1
        if window_arg_index < 0 or len(call.args) <= window_arg_index:
            continue
        window_node = call.args[window_arg_index]
        if isinstance(window_node, ast.Constant) and isinstance(window_node.value, (int, float)):
            window = window_node.value
            if window < 1 or int(window) != window:
                reasons.append(f"{call.func.id} window must be a positive integer")
            elif window > limits.max_rolling_window:
                reasons.append(
                    f"{call.func.id} window {int(window)} exceeds limit "
                    f"{limits.max_rolling_window}"
                )
        else:
            reasons.append(f"{call.func.id} window must be a numeric constant")

    return FormulaValidation(
        accepted=not reasons,
        formula=formula,
        operator_count=operator_count,
        reasons=tuple(reasons),
    )
