"""Pure SM-2 spaced-repetition scheduler for daily flashcard reviews.

This module has no database or UI dependencies. All scheduling functions take
an explicit ``today`` date so interval transitions and day boundaries are
deterministic and straightforward to unit-test.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import IntEnum

DEFAULT_EASE_FACTOR = 2.5
MIN_EASE_FACTOR = 1.3
DEFAULT_DAY_START_HOUR = 4
AGAIN_REQUEUE_OFFSET = 3
HARD_REQUEUE_OFFSET = 7


class ReviewRating(IntEnum):
    """Four Anki-style self-assessment ratings."""

    AGAIN = 1
    HARD = 2
    GOOD = 3
    EASY = 4


@dataclass(frozen=True)
class SrsState:
    """Scheduling state of one card in the SRS queue."""

    interval_days: int = 0
    ease_factor: float = DEFAULT_EASE_FACTOR
    repetitions: int = 0
    lapses: int = 0
    due_date: date | None = None


@dataclass(frozen=True)
class SrsTransition:
    """Outcome of grading one flashcard."""

    next_state: SrsState
    requeue_in_session: bool
    requeue_offset: int | None = None


def local_review_day(
    now: datetime | None = None,
    *,
    day_start_hour: int = DEFAULT_DAY_START_HOUR,
) -> date:
    """Return the local study date, rolling over at ``day_start_hour`` (default 04:00)."""
    current = now if now is not None else datetime.now().astimezone()
    shifted = current - timedelta(hours=day_start_hour)
    return shifted.date()


def schedule_next(
    state: SrsState,
    rating: ReviewRating,
    today: date,
) -> SrsTransition:
    """Compute the next SM-2 state for ``rating`` evaluated on ``today``."""
    ef = max(MIN_EASE_FACTOR, float(state.ease_factor or DEFAULT_EASE_FACTOR))
    reps = max(0, int(state.repetitions))
    interval = max(0, int(state.interval_days))
    lapses = max(0, int(state.lapses))

    if rating is ReviewRating.AGAIN:
        next_ef = max(MIN_EASE_FACTOR, round(ef - 0.20, 4))
        next_interval = 1
        return SrsTransition(
            next_state=SrsState(
                interval_days=next_interval,
                ease_factor=next_ef,
                repetitions=0,
                lapses=lapses + 1,
                due_date=today + timedelta(days=next_interval),
            ),
            requeue_in_session=True,
            requeue_offset=AGAIN_REQUEUE_OFFSET,
        )

    if rating is ReviewRating.HARD and reps == 0:
        next_ef = max(MIN_EASE_FACTOR, round(ef - 0.15, 4))
        next_interval = 1
        return SrsTransition(
            next_state=SrsState(
                interval_days=next_interval,
                ease_factor=next_ef,
                repetitions=0,
                lapses=lapses,
                due_date=today + timedelta(days=next_interval),
            ),
            requeue_in_session=True,
            requeue_offset=HARD_REQUEUE_OFFSET,
        )

    hard_interval = _hard_interval(reps, interval)
    good_interval = _good_interval(reps, interval, ef, hard_interval)
    easy_interval = _easy_interval(reps, interval, ef, good_interval)

    if rating is ReviewRating.HARD:
        next_ef = max(MIN_EASE_FACTOR, round(ef - 0.15, 4))
        next_interval = hard_interval
    elif rating is ReviewRating.GOOD:
        next_ef = round(ef, 4)
        next_interval = good_interval
    else:
        next_ef = round(ef + 0.15, 4)
        next_interval = easy_interval

    return SrsTransition(
        next_state=SrsState(
            interval_days=next_interval,
            ease_factor=next_ef,
            repetitions=reps + 1,
            lapses=lapses,
            due_date=today + timedelta(days=next_interval),
        ),
        requeue_in_session=False,
        requeue_offset=None,
    )


def _hard_interval(reps: int, interval: int) -> int:
    if reps == 0:
        return 1
    if reps == 1:
        return 3
    return max(interval + 1, round(interval * 1.2))


def _good_interval(reps: int, interval: int, ef: float, hard_interval: int) -> int:
    if reps == 0:
        return 1
    if reps == 1:
        return 6
    return max(hard_interval, round(interval * ef))


def _easy_interval(reps: int, interval: int, ef: float, good_interval: int) -> int:
    if reps == 0:
        return 4
    if reps == 1:
        return 8
    return max(good_interval + 1, round(interval * ef * 1.3))


def format_interval(days: int) -> str:
    """Format an interval in days as a compact label for rating buttons."""
    if days <= 0:
        return "Today"
    if days < 14:
        return f"{days}d"
    if days < 60:
        weeks = round(days / 7)
        return f"{weeks}w"
    if days < 365:
        months = round(days / 30)
        return f"{months}mo"
    years = round(days / 365, 1)
    if years.is_integer():
        return f"{int(years)}y"
    return f"{years}y"


def preview_intervals(state: SrsState, today: date) -> dict[ReviewRating, str]:
    """Return human-readable next-interval labels for all four rating buttons."""
    previews: dict[ReviewRating, str] = {}
    for rating in ReviewRating:
        transition = schedule_next(state, rating, today)
        if rating is ReviewRating.AGAIN:
            previews[rating] = "Soon"
        elif rating is ReviewRating.HARD and transition.requeue_in_session:
            previews[rating] = "Later"
        else:
            previews[rating] = format_interval(transition.next_state.interval_days)
    return previews
