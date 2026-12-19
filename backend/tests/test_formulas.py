"""Deterministic formula solver: results, steps, errors and safety."""
from __future__ import annotations

import pytest

from tests.conftest import register_user


def _solve(client, **payload):
    response = client.post("/api/v1/formulas/solve", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _error(client, **payload) -> str:
    response = client.post("/api/v1/formulas/solve", json=payload)
    assert response.status_code == 422, response.text
    return response.json()["error"]["code"]


def test_solves_a_linear_formula(client):
    register_user(client)

    result = _solve(client, formula="v = s / t", solve_for="v", values={"s": 100, "t": 20})

    assert result["kind"] == "solve"
    assert result["solve_for"] == "v"
    assert result["solutions"] == [{"value": 5.0, "exact": "5", "approx": False}]
    assert any("v = s / t" in step for step in result["steps"])
    assert any("s = 100" in step and "t = 20" in step for step in result["steps"])
    assert any("Answer: v = 5." in step for step in result["steps"])
    assert "deterministic" in result["note"]


def test_finds_the_unknown_when_no_target_is_named(client):
    register_user(client)

    result = _solve(client, formula="F = m * a", values={"m": 4, "F": 20})

    assert result["solve_for"] == "a"
    assert result["solutions"][0]["value"] == 5.0


def test_solves_a_quadratic_exactly_when_possible(client):
    register_user(client)

    result = _solve(client, formula="x^2 - 5x + 6 = 0", solve_for="x", values={})

    values = sorted(item["value"] for item in result["solutions"])
    assert values == [2.0, 3.0]
    assert any("quadratic formula" in step for step in result["steps"])


def test_solves_a_quadratic_with_irrational_roots(client):
    register_user(client)

    result = _solve(client, formula="x^2 - 2 = 0", solve_for="x", values={})

    values = sorted(item["value"] for item in result["solutions"])
    assert values[0] == pytest.approx(-1.4142135624, abs=1e-6)
    assert values[1] == pytest.approx(1.4142135624, abs=1e-6)
    assert all(item["approx"] for item in result["solutions"])


def test_evaluates_a_plain_expression(client):
    register_user(client)

    result = _solve(client, formula="sqrt(16) + 2^3")

    assert result["kind"] == "evaluate"
    assert result["value"] == 12.0
    assert result["solutions"] == []


def test_evaluates_expression_with_values(client):
    register_user(client)

    result = _solve(client, formula="2 * pi * r", values={"r": 3})

    assert result["value"] == pytest.approx(18.8495559215, abs=1e-6)


def test_reports_honest_errors(client):
    register_user(client)

    assert _error(client, formula="v = s / t", solve_for="v", values={"s": 1}) == "missing_value"
    assert _error(client, formula="1 / 0") == "division_by_zero"
    assert _error(client, formula="x^3 - 1 = 0", solve_for="x", values={}) == "too_complex"
    assert _error(client, formula="x^2 + 1 = 0", solve_for="x", values={}) == "no_real_solution"
    assert _error(client, formula="2 + = 4") == "invalid_formula"
    assert _error(client, formula="x + y = 4") == "choose_unknown"
    assert _error(client, formula="__import__('os').system('id')") in {
        "invalid_formula",
        "unsupported_function",
    }
    assert _error(client, formula="a = b = c") == "invalid_formula"
    assert _error(client, formula="(" + "1+" * 200 + "1)") == "validation_error"


def test_formula_solver_needs_login(app):
    from tests.conftest import new_client

    client = new_client(app)
    response = client.post("/api/v1/formulas/solve", json={"formula": "1 + 1"})
    assert response.status_code == 401
