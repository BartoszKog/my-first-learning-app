"""Unit tests for the pure SM-2 scheduler and study-day boundary."""

from datetime import UTC, date, datetime

from learning_app.data.srs import (
    AGAIN_REQUEUE_OFFSET,
    DEFAULT_EASE_FACTOR,
    HARD_REQUEUE_OFFSET,
    MIN_EASE_FACTOR,
    ReviewRating,
    SrsState,
    format_interval,
    local_review_day,
    preview_intervals,
    schedule_next,
)


def test_local_review_day_rolls_over_at_4am():
    before_rollover = datetime(2026, 12, 16, 3, 59, 0, tzinfo=UTC)
    at_rollover = datetime(2026, 12, 16, 4, 0, 0, tzinfo=UTC)
    evening = datetime(2026, 12, 16, 23, 30, 0, tzinfo=UTC)

    assert local_review_day(before_rollover) == date(2026, 12, 15)
    assert local_review_day(at_rollover) == date(2026, 12, 16)
    assert local_review_day(evening) == date(2026, 12, 16)


def test_first_review_intervals_and_ease_changes():
    today = date(2026, 12, 16)
    fresh = SrsState()

    again = schedule_next(fresh, ReviewRating.AGAIN, today)
    assert again.requeue_in_session is True
    assert again.requeue_offset == AGAIN_REQUEUE_OFFSET
    assert again.next_state.interval_days == 1
    assert again.next_state.repetitions == 0
    assert again.next_state.lapses == 1
    assert again.next_state.ease_factor == 2.3
    assert again.next_state.due_date == date(2026, 12, 17)

    hard = schedule_next(fresh, ReviewRating.HARD, today)
    assert hard.requeue_in_session is True
    assert hard.requeue_offset == HARD_REQUEUE_OFFSET
    assert hard.requeue_offset > again.requeue_offset
    assert hard.next_state.interval_days == 1
    assert hard.next_state.repetitions == 0
    assert hard.next_state.lapses == 0
    assert hard.next_state.ease_factor == 2.35
    assert hard.next_state.due_date == date(2026, 12, 17)

    good = schedule_next(fresh, ReviewRating.GOOD, today)
    assert good.requeue_in_session is False
    assert good.requeue_offset is None
    assert good.next_state.interval_days == 1
    assert good.next_state.repetitions == 1
    assert good.next_state.ease_factor == DEFAULT_EASE_FACTOR

    easy = schedule_next(fresh, ReviewRating.EASY, today)
    assert easy.requeue_in_session is False
    assert easy.requeue_offset is None
    assert easy.next_state.interval_days == 4
    assert easy.next_state.repetitions == 1
    assert easy.next_state.ease_factor == 2.65
    assert easy.next_state.due_date == date(2026, 12, 20)


def test_subsequent_reviews_keep_monotonic_intervals_and_clamp_ease():
    today = date(2026, 12, 16)
    second = SrsState(interval_days=1, ease_factor=2.5, repetitions=1)
    second_hard = schedule_next(second, ReviewRating.HARD, today)
    assert second_hard.requeue_in_session is False
    assert second_hard.requeue_offset is None
    assert second_hard.next_state.interval_days == 3
    assert schedule_next(second, ReviewRating.GOOD, today).next_state.interval_days == 6
    assert schedule_next(second, ReviewRating.EASY, today).next_state.interval_days == 8

    mature = SrsState(interval_days=10, ease_factor=MIN_EASE_FACTOR, repetitions=3, lapses=2)
    hard = schedule_next(mature, ReviewRating.HARD, today)
    good = schedule_next(mature, ReviewRating.GOOD, today)
    easy = schedule_next(mature, ReviewRating.EASY, today)
    again = schedule_next(mature, ReviewRating.AGAIN, today)

    assert hard.requeue_in_session is False
    assert hard.next_state.interval_days <= good.next_state.interval_days < easy.next_state.interval_days
    assert hard.next_state.ease_factor == MIN_EASE_FACTOR
    assert again.next_state.ease_factor == MIN_EASE_FACTOR
    assert again.next_state.lapses == 3
    assert again.next_state.repetitions == 0


def test_format_interval_and_previews():
    assert format_interval(0) == "Today"
    assert format_interval(1) == "1d"
    assert format_interval(13) == "13d"
    assert format_interval(14) == "2w"
    assert format_interval(60) == "2mo"
    assert format_interval(365) == "1y"

    previews = preview_intervals(SrsState(), date(2026, 12, 16))
    assert previews == {
        ReviewRating.AGAIN: "Soon",
        ReviewRating.HARD: "Later",
        ReviewRating.GOOD: "1d",
        ReviewRating.EASY: "4d",
    }

    second_previews = preview_intervals(
        SrsState(interval_days=1, ease_factor=2.5, repetitions=1),
        date(2026, 12, 16),
    )
    assert second_previews == {
        ReviewRating.AGAIN: "Soon",
        ReviewRating.HARD: "3d",
        ReviewRating.GOOD: "6d",
        ReviewRating.EASY: "8d",
    }
