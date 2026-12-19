"""Estimated cost per AI call from an editable per-model price table.

If the model is not in the table or token usage is missing, the cost is
unknown (None). The app must show "cost unknown" rather than guess.
"""
from __future__ import annotations

import json
from decimal import Decimal

from app.ai.types import Usage


def parse_price_table(raw: str) -> dict[str, dict[str, float]]:
    try:
        data = json.loads(raw or "{}")
    except (ValueError, TypeError):
        return {}
    if not isinstance(data, dict):
        return {}
    table: dict[str, dict[str, float]] = {}
    for model, prices in data.items():
        if not isinstance(model, str) or not isinstance(prices, dict):
            continue
        entry: dict[str, float] = {}
        for field in ("input_per_1m", "output_per_1m"):
            value = prices.get(field)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
                entry[field] = float(value)
        if entry:
            table[model] = entry
    return table


def estimate_cost(table: dict[str, dict[str, float]], model: str | None, usage: Usage | None) -> Decimal | None:
    if usage is None or not model:
        return None
    prices = table.get(model)
    if not prices:
        return None
    prompt = usage.prompt_tokens
    completion = usage.completion_tokens
    if prompt is None or completion is None:
        return None
    cost = (
        Decimal(prompt) * Decimal(str(prices.get("input_per_1m", 0.0)))
        + Decimal(completion) * Decimal(str(prices.get("output_per_1m", 0.0)))
    ) / Decimal(1_000_000)
    return cost.quantize(Decimal("0.000001"))
