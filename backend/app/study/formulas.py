"""Deterministic formula solver.

Two jobs, both done by plain Python code with no AI provider:
  * evaluate an arithmetic expression with optional variables;
  * solve an equation for one variable when the equation is linear or quadratic
    in that variable and the other values are known.

The result and the steps are exact rational arithmetic where possible. The
solver never sees the network and never runs user text as code: expressions are
parsed with the safe ``ast`` module and only a small set of nodes is allowed.
"""
from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass
from fractions import Fraction

MAX_LENGTH = 300
MAX_DEGREE = 2
MAX_ABS_VALUE = 1e12
MAX_EXPONENT = 100

FUNCTIONS: dict[str, object] = {
    "sqrt": math.sqrt,
    "abs": abs,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
}
CONSTANTS: dict[str, float] = {"pi": math.pi, "e": math.e}

Poly = dict[int, Fraction]


class FormulaError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class FormulaResult:
    formula: str
    solve_for: str | None
    steps: list[str]
    solutions: list[dict]
    value: float | None = None
    exact: str | None = None
    kind: str = "solve"  # "evaluate" | "solve"


def _parse(text: str) -> ast.Expression:
    text = text.strip()
    if not text:
        raise FormulaError("empty_formula", "Type a formula first.")
    if len(text) > MAX_LENGTH:
        raise FormulaError("formula_too_long", f"Keep the formula under {MAX_LENGTH} characters.")
    try:
        tree = ast.parse(_normalise(text), mode="eval")
    except SyntaxError as exc:
        raise FormulaError("invalid_formula", "The formula is not valid maths.") from exc
    return tree


def _normalise(text: str) -> str:
    """Accept the usual maths notation: x^2, 2x, 5(x + 1), 2(x + 1)."""
    text = text.replace("^", "**")

    def _name_paren(match: re.Match[str]) -> str:
        name = match.group(1)
        return match.group(0) if name in FUNCTIONS else f"{name}*("

    text = re.sub(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", _name_paren, text)
    text = re.sub(r"(\d)\s*([A-Za-z_(])", r"\1*\2", text)
    text = re.sub(r"\)\s*([A-Za-z0-9_(])", r")*\1", text)
    return text


def _number(value: float) -> Fraction:
    if not math.isfinite(value) or abs(value) > MAX_ABS_VALUE:
        raise FormulaError("number_out_of_range", "A number in the formula is too large.")
    return Fraction(str(round(value, 12))) if isinstance(value, float) else Fraction(value)


def _constant(expr: ast.AST) -> Fraction:
    """Evaluate a sub-expression that must not contain variables."""
    value = _eval_node(expr, {})
    return _number(value)


def _eval_node(node: ast.AST, values: dict[str, Fraction]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, values)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise FormulaError("invalid_formula", "Only numbers are allowed in a formula.")
        number = float(node.value)
        if not math.isfinite(number) or abs(number) > MAX_ABS_VALUE:
            raise FormulaError("number_out_of_range", "A number in the formula is too large.")
        return number
    if isinstance(node, ast.Name):
        if node.id in values:
            return float(values[node.id])
        if node.id in CONSTANTS:
            return CONSTANTS[node.id]
        raise FormulaError("missing_value", f"Give a value for '{node.id}'.")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        inner = _eval_node(node.operand, values)
        return inner if isinstance(node.op, ast.UAdd) else -inner
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, values)
        right = _eval_node(node.right, values)
        try:
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                if right == 0:
                    raise FormulaError("division_by_zero", "The formula divides by zero.")
                return left / right
            if isinstance(node.op, ast.Mod):
                if right == 0:
                    raise FormulaError("division_by_zero", "The formula divides by zero.")
                return left % right
            if isinstance(node.op, ast.Pow):
                if abs(right) > MAX_EXPONENT:
                    raise FormulaError("exponent_too_large", "The exponent is too large.")
                return left**right
        except OverflowError as exc:
            raise FormulaError("number_out_of_range", "The result is too large.") from exc
        raise FormulaError("unsupported_operator", "This operator is not supported.")
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
            raise FormulaError("unsupported_function", "This function is not supported.")
        if node.keywords or len(node.args) != 1:
            raise FormulaError("invalid_formula", "Each function takes exactly one value.")
        argument = _eval_node(node.args[0], values)
        try:
            result = float(FUNCTIONS[node.func.id](argument))  # type: ignore[operator]
        except (ValueError, OverflowError) as exc:
            raise FormulaError("math_error", "The function has no real answer for that value.") from exc
        if not math.isfinite(result):
            raise FormulaError("math_error", "The function has no real answer for that value.")
        return result
    raise FormulaError("invalid_formula", "The formula contains something that is not maths.")


def _clean(value: Fraction) -> tuple[float, str]:
    approx = float(value)
    if abs(approx) < 1e-12:
        approx = 0.0
    exact = str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"
    return round(approx, 10), exact


def _poly(node: ast.AST, target: str, values: dict[str, Fraction]) -> Poly:
    """Turn an expression into c0 + c1*x + c2*x^2 over exact fractions."""
    if isinstance(node, ast.Expression):
        return _poly(node.body, target, values)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise FormulaError("invalid_formula", "Only numbers are allowed in a formula.")
        return {0: _number(node.value)}
    if isinstance(node, ast.Name):
        if node.id == target:
            return {1: Fraction(1)}
        if node.id in values:
            return {0: values[node.id]}
        raise FormulaError("missing_value", f"Give a value for '{node.id}'.")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        inner = _poly(node.operand, target, values)
        sign = 1 if isinstance(node.op, ast.UAdd) else -1
        return _trim({degree: sign * coefficient for degree, coefficient in inner.items()})
    if isinstance(node, ast.BinOp):
        left = _poly(node.left, target, values)
        right = _poly(node.right, target, values)
        if isinstance(node.op, ast.Add):
            return _add(left, right, 1)
        if isinstance(node.op, ast.Sub):
            return _add(left, right, -1)
        if isinstance(node.op, ast.Mult):
            return _mul(left, right)
        if isinstance(node.op, ast.Div):
            if set(right) - {0}:
                raise FormulaError(
                    "non_linear",
                    "The solver can divide only by a known number. Move the unknown out of the divisor first.",
                )
            divisor = right.get(0, Fraction(0))
            if divisor == 0:
                raise FormulaError("division_by_zero", "The formula divides by zero.")
            return _trim({degree: coefficient / divisor for degree, coefficient in left.items()})
        if isinstance(node.op, ast.Pow):
            if set(right) - {0}:
                raise FormulaError("non_linear", "The exponent must be a known whole number.")
            exponent = right.get(0, Fraction(0))
            if exponent.denominator != 1 or exponent < 0:
                raise FormulaError("non_linear", "The exponent must be a known whole number.")
            power = int(exponent)
            if power > MAX_DEGREE and set(left) - {0}:
                raise FormulaError(
                    "too_complex",
                    "The solver handles equations up to squared unknowns. Try a simpler form.",
                )
            result: Poly = {0: Fraction(1)}
            for _ in range(power):
                result = _mul(result, left)
            return result
        raise FormulaError("unsupported_operator", "This operator is not supported.")
    if isinstance(node, ast.Call):
        raise FormulaError(
            "unsupported_function",
            "Functions like sqrt are allowed in a plain calculation, not inside a solved equation.",
        )
    raise FormulaError("invalid_formula", "The formula contains something that is not maths.")


def _trim(poly: Poly) -> Poly:
    return {degree: coefficient for degree, coefficient in poly.items() if coefficient != 0}


def _add(left: Poly, right: Poly, sign: int) -> Poly:
    result = dict(left)
    for degree, coefficient in right.items():
        result[degree] = result.get(degree, Fraction(0)) + sign * coefficient
    if any(degree > MAX_DEGREE and coefficient != 0 for degree, coefficient in result.items()):
        raise FormulaError("too_complex", "The solver handles equations up to squared unknowns.")
    return _trim(result)


def _mul(left: Poly, right: Poly) -> Poly:
    result: Poly = {}
    for ld, lc in left.items():
        for rd, rc in right.items():
            if ld + rd > MAX_DEGREE and lc != 0 and rc != 0:
                raise FormulaError("too_complex", "The solver handles equations up to squared unknowns.")
            result[ld + rd] = result.get(ld + rd, Fraction(0)) + lc * rc
    return _trim(result)


def _variables(node: ast.AST) -> list[str]:
    names: list[str] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and child.id not in CONSTANTS and child.id not in FUNCTIONS:
            if child.id not in names:
                names.append(child.id)
        elif isinstance(child, ast.Call) and isinstance(child.func, ast.Name):
            if child.func.id not in FUNCTIONS:
                raise FormulaError("unsupported_function", "This function is not supported.")
        elif isinstance(child, (ast.Attribute, ast.Subscript, ast.Lambda, ast.List, ast.Dict, ast.Tuple)):
            raise FormulaError("invalid_formula", "The formula contains something that is not maths.")
    return names


def formula_variables(formula: str) -> list[str]:
    """Names that need a value, in the order they first appear."""
    for side in formula.split("="):
        _variables(_parse(side).body)
    return _variables(_parse(formula.replace("=", " + ")).body)


def _format_number(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.6g}"


def _terms(a: Fraction, b: Fraction, c: Fraction, target: str) -> str:
    """Write a*x + b*x^2 + c with signs that read well."""
    parts: list[str] = []
    if a != 0:
        parts.append(f"{_format_number(float(a))} * {target}")
    if b != 0:
        parts.append(f"{_format_number(float(b))} * {target}^2")
    if c != 0:
        number = _format_number(abs(float(c)))
        if parts:
            parts.append(("+ " if c > 0 else "- ") + number)
        else:
            parts.append(("-" if c < 0 else "") + number)
    return " ".join(parts) or "0"


def solve_formula(formula: str, solve_for: str | None, values: dict[str, float]) -> FormulaResult:
    """Solve the formula. Raises FormulaError with a clear message on bad input."""
    cleaned_values: dict[str, Fraction] = {}
    for name, raw in values.items():
        if not name.isidentifier():
            raise FormulaError("invalid_variable", "Variable names must be plain letters and digits.")
        if not math.isfinite(raw) or abs(raw) > MAX_ABS_VALUE:
            raise FormulaError("number_out_of_range", "A value is not a usable number.")
        cleaned_values[name] = _number(raw)

    parts = formula.split("=")
    if len(parts) > 2:
        raise FormulaError("invalid_formula", "Use only one '=' sign.")

    if len(parts) == 2:
        left_expr = _parse(parts[0])
        right_expr = _parse(parts[1])
        used = _variables(left_expr.body) + [n for n in _variables(right_expr.body) if n not in _variables(left_expr.body)]
        target = (solve_for or "").strip() or None
        if target is None:
            unknowns = [name for name in used if name not in cleaned_values]
            if len(unknowns) != 1:
                raise FormulaError(
                    "choose_unknown",
                    "Name the value you want to find. Give values for all the other letters.",
                )
            target = unknowns[0]
        if not target.isidentifier():
            raise FormulaError("invalid_variable", "The value to find must be a letter like x or v.")
        if target in cleaned_values and any(name != target and name not in cleaned_values for name in used):
            raise FormulaError("missing_value", "Give a value for every other letter in the formula.")
        left = _poly(left_expr, target, cleaned_values)
        right = _poly(right_expr, target, cleaned_values)
        poly = _add(left, right, -1)
        steps = [f"Write the formula: {formula.strip()}"]
        given = ", ".join(f"{name} = {_format_number(float(cleaned_values[name]))}" for name in used if name in cleaned_values and name != target)
        if given:
            steps.append(f"Put in the known values: {given}.")
        a = poly.get(2, Fraction(0))
        b = poly.get(1, Fraction(0))
        c = poly.get(0, Fraction(0))
        if a == 0 and b == 0:
            if c == 0:
                return FormulaResult(
                    formula=formula,
                    solve_for=target,
                    steps=steps,
                    solutions=[],
                    kind="solve",
                )
            raise FormulaError("no_solution", "This equation has no solution.")
        if a == 0:
            steps.append(f"Collect the {target} terms: {_terms(b, Fraction(0), c, target)} = 0.")
            root = -c / b
            steps.append(
                f"Move the number across and divide: {target} = {_format_number(float(-c))} / {_format_number(float(b))}."
            )
            return _solutions(formula, target, steps, [root])
        discriminant = b * b - 4 * a * c
        steps.append(
            f"Collect the terms: {_terms(b, a, c, target)} = 0."
        )
        if discriminant < 0:
            raise FormulaError("no_real_solution", "This equation has no real solution.")
        steps.append("Use the quadratic formula with a, b and c from the line above.")
        if discriminant == 0:
            return _solutions(formula, target, steps, [-b / (2 * a)])
        root_d = math.sqrt(float(discriminant))
        roots = [(-float(b) + root_d) / (2 * float(a)), (-float(b) - root_d) / (2 * float(a))]
        steps.append(
            f"{target} = ({_format_number(-float(b))} +/- sqrt({_format_number(float(discriminant))})) / {_format_number(2 * float(a))}."
        )
        return FormulaResult(
            formula=formula,
            solve_for=target,
            steps=steps,
            solutions=[
                {"value": round(root, 10), "exact": f"{root:.10g}", "approx": True} for root in roots
            ],
            kind="solve",
        )

    tree = _parse(parts[0])
    used = _variables(tree.body)
    value = _eval_node(tree.body, cleaned_values)
    value = round(value, 10)
    steps = [f"Read the expression: {formula.strip()}"]
    if cleaned_values:
        given = ", ".join(f"{name} = {_format_number(float(cleaned_values[name]))}" for name in used if name in cleaned_values)
        if given:
            steps.append(f"Put in the values: {given}.")
    steps.append(f"Work out the result: {_format_number(value)}.")
    exact = None
    if all(name in cleaned_values for name in used):
        try:
            poly = _poly(tree, "\0", cleaned_values)
            if set(poly) <= {0}:
                exact = str(poly.get(0, Fraction(0)))
        except FormulaError:
            exact = None
    return FormulaResult(
        formula=formula,
        solve_for=None,
        steps=steps,
        solutions=[],
        value=value,
        exact=exact if exact not in (None, _format_number(value)) else None,
        kind="evaluate",
    )


def _solutions(formula: str, target: str, steps: list[str], roots: list[Fraction]) -> FormulaResult:
    steps.append(f"Answer: {target} = " + " or ".join(_format_number(float(root)) for root in roots) + ".")
    return FormulaResult(
        formula=formula,
        solve_for=target,
        steps=steps,
        solutions=[{"value": _clean(root)[0], "exact": _clean(root)[1], "approx": False} for root in roots],
        kind="solve",
    )
