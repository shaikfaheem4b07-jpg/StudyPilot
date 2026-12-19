"""SM-2 spaced repetition scheduling.

Ratings follow the usual SM-2 quality scale: 0 to 5. A rating below 3 is a
failure: the repetition count resets and the card comes back tomorrow. Ease is
adjusted on every review and never drops below 1.3.
"""
from __future__ import annotations

from dataclasses import dataclass

MIN_EASE = 1.3
DEFAULT_EASE = 2.5
FAILURE_INTERVAL_DAYS = 1
SECOND_INTERVAL_DAYS = 6


@dataclass(frozen=True)
class Sm2State:
    ease: float = DEFAULT_EASE
    interval_days: int = 0
    repetitions: int = 0


@dataclass(frozen=True)
class Sm2Result:
    ease: float
    interval_days: int
    repetitions: int
    lapsed: bool


def schedule(state: Sm2State, quality: int) -> Sm2Result:
    if not 0 <= quality <= 5:
        raise ValueError("quality must be between 0 and 5")

    ease = state.ease + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    ease = max(MIN_EASE, round(ease, 4))

    if quality < 3:
        return Sm2Result(
            ease=ease,
            interval_days=FAILURE_INTERVAL_DAYS,
            repetitions=0,
            lapsed=True,
        )

    if state.repetitions == 0:
        interval = 1
    elif state.repetitions == 1:
        interval = SECOND_INTERVAL_DAYS
    else:
        interval = max(1, round(state.interval_days * ease))

    return Sm2Result(
        ease=ease,
        interval_days=interval,
        repetitions=state.repetitions + 1,
        lapsed=False,
    )
