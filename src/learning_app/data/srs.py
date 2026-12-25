"""Pure SM-2 spaced-repetition scheduler for daily flashcard reviews.

This module has no database or UI dependencies. All scheduling functions take
an explicit ``today`` date so interval transitions and day boundaries are
deterministic and straightforward to unit-test.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import IntEnum

DEFAULT_EASE_FACTOR = 2.5
MIN_EASE_FACTOR = 1.3
GOOD_EASE_RECOVERY = 0.05
DEFAULT_DAY_START_HOUR = 4
AGAIN_REQUEUE_OFFSET = 3
HARD_REQUEUE_OFFSET = 7
RETRY_EASY_INTERVAL_DAYS = 2
FUZZ_MIN_INTERVAL_DAYS = 4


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
    *,
    is_retry: bool = False,
    fuzz_seed: str | None = None,
) -> SrsTransition:
    """Compute the next SM-2 state for ``rating`` evaluated on ``today``.

    When ``is_retry`` is ``True`` (an in-session or same-day retry after an
    earlier ``Again`` or ``Hard`` at ``reps == 0``), further ``Again``/``Hard``
    grades keep the card due today without stacking additional ease-factor or
    lapse penalties, and ``Good``/``Easy`` graduate with a short interval
    without modifying ease factor.

    On regular (non-retry) reviews, ``Good`` gently recovers depressed ease
    factors by ``GOOD_EASE_RECOVERY`` up to ``DEFAULT_EASE_FACTOR`` to prevent
    cards from getting stuck in SM-2 "ease hell" after earlier ``Hard`` or
    ``Again`` ratings, while leaving ease factors at or above
    ``DEFAULT_EASE_FACTOR`` unchanged.
    """
    ef = max(MIN_EASE_FACTOR, float(state.ease_factor or DEFAULT_EASE_FACTOR))
    reps = max(0, int(state.repetitions))
    interval = max(0, int(state.interval_days))
    lapses = max(0, int(state.lapses))

    if rating is ReviewRating.AGAIN:
        next_ef = round(ef, 4) if is_retry else max(MIN_EASE_FACTOR, round(ef - 0.20, 4))
        next_lapses = lapses if is_retry else lapses + 1
        return SrsTransition(
            next_state=SrsState(
                interval_days=0,
                ease_factor=next_ef,
                repetitions=0,
                lapses=next_lapses,
                due_date=today,
            ),
            requeue_in_session=True,
            requeue_offset=AGAIN_REQUEUE_OFFSET,
        )

    if rating is ReviewRating.HARD and (reps == 0 or is_retry):
        next_ef = round(ef, 4) if is_retry else max(MIN_EASE_FACTOR, round(ef - 0.15, 4))
        return SrsTransition(
            next_state=SrsState(
                interval_days=0,
                ease_factor=next_ef,
                repetitions=0,
                lapses=lapses,
                due_date=today,
            ),
            requeue_in_session=True,
            requeue_offset=HARD_REQUEUE_OFFSET,
        )

    if is_retry:
        next_interval = 1 if rating is ReviewRating.GOOD else RETRY_EASY_INTERVAL_DAYS
        return SrsTransition(
            next_state=SrsState(
                interval_days=next_interval,
                ease_factor=round(ef, 4),
                repetitions=1,
                lapses=lapses,
                due_date=today + timedelta(days=next_interval),
            ),
            requeue_in_session=False,
            requeue_offset=None,
        )

    overdue_days = (
        max(0, (today - state.due_date).days)
        if (reps >= 1 and state.due_date is not None and today > state.due_date)
        else 0
    )

    hard_interval = _hard_interval(reps, interval, overdue_days)
    good_interval = _good_interval(reps, interval, ef, hard_interval, overdue_days)
    easy_interval = _easy_interval(reps, interval, ef, good_interval, overdue_days)

    if fuzz_seed is not None:
        hard_interval, good_interval, easy_interval = _apply_interval_fuzz(
            reps=reps,
            previous_interval=interval,
            hard_interval=hard_interval,
            good_interval=good_interval,
            easy_interval=easy_interval,
            fuzz_seed=fuzz_seed,
        )

    if rating is ReviewRating.HARD:
        next_ef = max(MIN_EASE_FACTOR, round(ef - 0.15, 4))
        next_interval = hard_interval
    elif rating is ReviewRating.GOOD:
        next_ef = (
            min(DEFAULT_EASE_FACTOR, round(ef + GOOD_EASE_RECOVERY, 4))
            if ef < DEFAULT_EASE_FACTOR
            else round(ef, 4)
        )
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


def _hard_interval(reps: int, interval: int, overdue_days: int = 0) -> int:
    if reps == 0:
        return 1
    if reps == 1:
        if overdue_days > 0:
            return max(3, round((interval + overdue_days / 4) * 1.2))
        return 3
    effective = interval + overdue_days / 4
    return max(interval + 1, round(effective * 1.2))


def _good_interval(
    reps: int,
    interval: int,
    ef: float,
    hard_interval: int,
    overdue_days: int = 0,
) -> int:
    if reps == 0:
        return 1
    if reps == 1:
        if overdue_days > 0:
            return max(6, hard_interval + 1, round((interval + overdue_days / 2) * ef))
        return 6
    effective = interval + overdue_days / 2
    return max(hard_interval + 1, round(effective * ef))


def _easy_interval(
    reps: int,
    interval: int,
    ef: float,
    good_interval: int,
    overdue_days: int = 0,
) -> int:
    if reps == 0:
        return 4
    if reps == 1:
        if overdue_days > 0:
            return max(8, good_interval + 1, round((interval + overdue_days) * ef * 1.3))
        return 8
    effective = interval + overdue_days
    return max(good_interval + 1, round(effective * ef * 1.3))


def _fuzz_delta(days: int, seed_key: str) -> int:
    if days < FUZZ_MIN_INTERVAL_DAYS:
        return 0
    if days < 7:
        max_delta = 1
    elif days < 30:
        max_delta = max(1, round(days * 0.05))
    else:
        max_delta = max(2, round(days * 0.05))
    digest = hashlib.sha256(seed_key.encode("utf-8")).digest()
    span = 2 * max_delta + 1
    return (int.from_bytes(digest[:4], "big") % span) - max_delta


def _apply_interval_fuzz(
    *,
    reps: int,
    previous_interval: int,
    hard_interval: int,
    good_interval: int,
    easy_interval: int,
    fuzz_seed: str,
) -> tuple[int, int, int]:
    if reps == 0:
        return hard_interval, good_interval, easy_interval

    hard_floor = previous_interval + 1 if reps >= 2 else 3
    fuzzed_hard = (
        max(hard_floor, hard_interval + _fuzz_delta(hard_interval, f"{fuzz_seed}:hard"))
        if hard_interval >= FUZZ_MIN_INTERVAL_DAYS
        else hard_interval
    )
    fuzzed_good = (
        max(fuzzed_hard + 1, good_interval + _fuzz_delta(good_interval, f"{fuzz_seed}:good"))
        if good_interval >= FUZZ_MIN_INTERVAL_DAYS
        else max(fuzzed_hard + 1, good_interval)
    )
    fuzzed_easy = (
        max(fuzzed_good + 1, easy_interval + _fuzz_delta(easy_interval, f"{fuzz_seed}:easy"))
        if easy_interval >= FUZZ_MIN_INTERVAL_DAYS
        else max(fuzzed_good + 1, easy_interval)
    )
    return fuzzed_hard, fuzzed_good, fuzzed_easy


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


def preview_intervals(
    state: SrsState,
    today: date,
    *,
    is_retry: bool = False,
    fuzz_seed: str | None = None,
) -> dict[ReviewRating, str]:
    """Return human-readable next-interval labels for all four rating buttons."""
    previews: dict[ReviewRating, str] = {}
    for rating in ReviewRating:
        transition = schedule_next(
            state,
            rating,
            today,
            is_retry=is_retry,
            fuzz_seed=fuzz_seed,
        )
        if rating is ReviewRating.AGAIN:
            previews[rating] = "Soon"
        elif rating is ReviewRating.HARD and transition.requeue_in_session:
            previews[rating] = "Later"
        else:
            previews[rating] = format_interval(transition.next_state.interval_days)
    return previews
