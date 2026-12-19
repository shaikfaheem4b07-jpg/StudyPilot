"""Formula solver API.

The result and the steps come from the deterministic solver in
``app.study.formulas``. No AI provider is called.
"""
from __future__ import annotations

from fastapi import APIRouter

from app.deps import CurrentAuth
from app.errors import AppError
from app.schemas import FormulaSolveOut, FormulaSolveRequest
from app.study.formulas import FormulaError, solve_formula

router = APIRouter(prefix="/formulas", tags=["formulas"])

NOTE = (
    "The answer and every step come from a deterministic solver in this app. "
    "No AI provider is used, so the result is the same each time."
)


@router.post("/solve", response_model=FormulaSolveOut)
def solve(payload: FormulaSolveRequest, auth: CurrentAuth):
    try:
        result = solve_formula(payload.formula, payload.solve_for, payload.values)
    except FormulaError as exc:
        raise AppError(422, exc.code, exc.message) from exc
    return FormulaSolveOut(
        formula=result.formula,
        solve_for=result.solve_for,
        kind=result.kind,
        value=result.value,
        exact=result.exact,
        solutions=result.solutions,
        steps=result.steps,
        note=NOTE,
    )
