"""Unit tests for the pure SM-2 scheduler and study-day boundary."""

from datetime import UTC, date, datetime

from learning_app.data.srs import (
    AGAIN_REQUEUE_OFFSET,
    DEFAULT_EASE_FACTOR,
    GOOD_EASE_RECOVERY,
    HARD_REQUEUE_OFFSET,
    MIN_EASE_FACTOR,
    RETRY_EASY_INTERVAL_DAYS,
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
    assert again.next_state.interval_days == 0
    assert again.next_state.repetitions == 0
    assert again.next_state.lapses == 1
    assert again.next_state.ease_factor == 2.3
    assert again.next_state.due_date == today

    hard = schedule_next(fresh, ReviewRating.HARD, today)
    assert hard.requeue_in_session is True
    assert hard.requeue_offset == HARD_REQUEUE_OFFSET
    assert hard.requeue_offset > again.requeue_offset
    assert hard.next_state.interval_days == 0
    assert hard.next_state.repetitions == 0
    assert hard.next_state.lapses == 0
    assert hard.next_state.ease_factor == 2.35
    assert hard.next_state.due_date == today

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
    assert hard.next_state.interval_days < good.next_state.interval_days < easy.next_state.interval_days
    assert hard.next_state.ease_factor == MIN_EASE_FACTOR
    assert again.next_state.ease_factor == MIN_EASE_FACTOR
    assert again.next_state.lapses == 3
    assert again.next_state.repetitions == 0

    # Small interval at MIN_EASE_FACTOR must also keep Hard < Good < Easy distinct
    small_low_ef = SrsState(interval_days=3, ease_factor=MIN_EASE_FACTOR, repetitions=2)
    s_hard = schedule_next(small_low_ef, ReviewRating.HARD, today)
    s_good = schedule_next(small_low_ef, ReviewRating.GOOD, today)
    s_easy = schedule_next(small_low_ef, ReviewRating.EASY, today)
    assert s_hard.next_state.interval_days < s_good.next_state.interval_days < s_easy.next_state.interval_days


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


def test_retry_does_not_stack_penalties_or_boost_ease():
    today = date(2026, 12, 16)
    first_miss = schedule_next(
        SrsState(interval_days=10, ease_factor=2.5, repetitions=3, lapses=0, due_date=today),
        ReviewRating.AGAIN,
        today,
    ).next_state
    assert first_miss.ease_factor == 2.3
    assert first_miss.lapses == 1
    assert first_miss.due_date == today
    assert first_miss.interval_days == 0

    second_again = schedule_next(first_miss, ReviewRating.AGAIN, today, is_retry=True)
    assert second_again.requeue_in_session is True
    assert second_again.next_state.ease_factor == 2.3
    assert second_again.next_state.lapses == 1
    assert second_again.next_state.due_date == today
    assert second_again.next_state.interval_days == 0

    retry_hard = schedule_next(first_miss, ReviewRating.HARD, today, is_retry=True)
    assert retry_hard.requeue_in_session is True
    assert retry_hard.next_state.ease_factor == 2.3
    assert retry_hard.next_state.lapses == 1
    assert retry_hard.next_state.due_date == today

    retry_good = schedule_next(first_miss, ReviewRating.GOOD, today, is_retry=True)
    assert retry_good.requeue_in_session is False
    assert retry_good.next_state.interval_days == 1
    assert retry_good.next_state.repetitions == 1
    assert retry_good.next_state.ease_factor == 2.3
    assert retry_good.next_state.due_date == date(2026, 12, 17)

    retry_easy = schedule_next(first_miss, ReviewRating.EASY, today, is_retry=True)
    assert retry_easy.requeue_in_session is False
    assert retry_easy.next_state.interval_days == RETRY_EASY_INTERVAL_DAYS
    assert retry_easy.next_state.repetitions == 1
    assert retry_easy.next_state.ease_factor == 2.3
    assert retry_easy.next_state.due_date == date(2026, 12, 18)

    assert preview_intervals(first_miss, today, is_retry=True) == {
        ReviewRating.AGAIN: "Soon",
        ReviewRating.HARD: "Later",
        ReviewRating.GOOD: "1d",
        ReviewRating.EASY: f"{RETRY_EASY_INTERVAL_DAYS}d",
    }


def test_overdue_bonus_extends_intervals_proportionally():
    today = date(2026, 12, 26)
    overdue_due = date(2026, 12, 6)  # 20 days overdue

    # reps == 1, interval == 1, 20d overdue
    rep1 = SrsState(interval_days=1, ease_factor=2.5, repetitions=1, due_date=overdue_due)
    r1_hard = schedule_next(rep1, ReviewRating.HARD, today)
    r1_good = schedule_next(rep1, ReviewRating.GOOD, today)
    r1_easy = schedule_next(rep1, ReviewRating.EASY, today)
    assert r1_hard.next_state.interval_days > 3
    assert r1_good.next_state.interval_days > 6
    assert r1_easy.next_state.interval_days > 8
    assert r1_hard.next_state.interval_days < r1_good.next_state.interval_days < r1_easy.next_state.interval_days

    # reps == 2, interval == 2, 20d overdue -> Good reflects 2 + 10 effective days * 2.5 = 30d
    rep2 = SrsState(interval_days=2, ease_factor=2.5, repetitions=2, due_date=overdue_due)
    r2_hard = schedule_next(rep2, ReviewRating.HARD, today)
    r2_good = schedule_next(rep2, ReviewRating.GOOD, today)
    r2_easy = schedule_next(rep2, ReviewRating.EASY, today)
    assert r2_good.next_state.interval_days == 30
    assert r2_hard.next_state.interval_days < r2_good.next_state.interval_days < r2_easy.next_state.interval_days


def test_deterministic_interval_fuzz_preserves_order_and_matches_preview():
    today = date(2026, 12, 16)
    state = SrsState(interval_days=20, ease_factor=2.5, repetitions=3, due_date=today)

    # Repeatable for the same seed and matches preview_intervals
    seed = "card-abc:2026-12-16"
    t1 = schedule_next(state, ReviewRating.GOOD, today, fuzz_seed=seed)
    t2 = schedule_next(state, ReviewRating.GOOD, today, fuzz_seed=seed)
    assert t1 == t2
    previews = preview_intervals(state, today, fuzz_seed=seed)
    assert previews[ReviewRating.GOOD] == format_interval(t1.next_state.interval_days)

    # Distinct card seeds spread across multiple days while keeping Hard < Good < Easy
    good_intervals = set()
    for i in range(40):
        card_seed = f"card-{i}:2026-12-16"
        h = schedule_next(state, ReviewRating.HARD, today, fuzz_seed=card_seed).next_state.interval_days
        g = schedule_next(state, ReviewRating.GOOD, today, fuzz_seed=card_seed).next_state.interval_days
        e = schedule_next(state, ReviewRating.EASY, today, fuzz_seed=card_seed).next_state.interval_days
        assert h < g < e
        good_intervals.add(g)
    assert len(good_intervals) > 1

    # Brand-new card Easy stays at exact 4d even with a fuzz seed
    fresh_easy = schedule_next(SrsState(), ReviewRating.EASY, today, fuzz_seed=seed)
    assert fresh_easy.next_state.interval_days == 4


def test_good_gradually_recovers_depressed_ease_factor_up_to_default():
    today = date(2026, 12, 16)

    # At MIN_EASE_FACTOR, Good recovers by GOOD_EASE_RECOVERY
    low = SrsState(interval_days=10, ease_factor=MIN_EASE_FACTOR, repetitions=3, lapses=2)
    low_good = schedule_next(low, ReviewRating.GOOD, today)
    assert low_good.next_state.ease_factor == round(MIN_EASE_FACTOR + GOOD_EASE_RECOVERY, 4)

    # Just below default, Good clamps at DEFAULT_EASE_FACTOR (never overshoots)
    near_default = SrsState(interval_days=10, ease_factor=2.48, repetitions=3)
    near_good = schedule_next(near_default, ReviewRating.GOOD, today)
    assert near_good.next_state.ease_factor == DEFAULT_EASE_FACTOR

    # At or above default (e.g. after earlier Easy), Good leaves ease factor unchanged
    at_default = SrsState(interval_days=10, ease_factor=DEFAULT_EASE_FACTOR, repetitions=3)
    assert schedule_next(at_default, ReviewRating.GOOD, today).next_state.ease_factor == DEFAULT_EASE_FACTOR

    above_default = SrsState(interval_days=10, ease_factor=2.65, repetitions=3)
    assert schedule_next(above_default, ReviewRating.GOOD, today).next_state.ease_factor == 2.65

    # Repeated Good ratings after Hard penalties fully recover to DEFAULT_EASE_FACTOR
    state = SrsState(interval_days=6, ease_factor=2.35, repetitions=2)
    for expected_ef in (2.4, 2.45, 2.5, 2.5):
        state = schedule_next(state, ReviewRating.GOOD, today).next_state
        assert state.ease_factor == expected_ef


def test_reps_one_after_easy_4d_keeps_monotonic_hard_and_smooth_overdue_transition():
    from datetime import timedelta

    start = date(2026, 12, 16)
    after_easy = schedule_next(SrsState(), ReviewRating.EASY, start).next_state
    assert after_easy.repetitions == 1
    assert after_easy.interval_days == 4
    assert after_easy.due_date == date(2026, 12, 20)

    # On time (overdue_days == 0): Hard must not shrink below 4d, and Hard < Good < Easy
    on_time = after_easy.due_date
    h0 = schedule_next(after_easy, ReviewRating.HARD, on_time).next_state.interval_days
    g0 = schedule_next(after_easy, ReviewRating.GOOD, on_time).next_state.interval_days
    e0 = schedule_next(after_easy, ReviewRating.EASY, on_time).next_state.interval_days
    assert h0 > after_easy.interval_days
    assert h0 < g0 < e0

    # 1 day overdue must advance smoothly (no discontinuous jump) and stay monotonic
    late_1d = on_time + timedelta(days=1)
    h1 = schedule_next(after_easy, ReviewRating.HARD, late_1d).next_state.interval_days
    g1 = schedule_next(after_easy, ReviewRating.GOOD, late_1d).next_state.interval_days
    e1 = schedule_next(after_easy, ReviewRating.EASY, late_1d).next_state.interval_days
    assert h0 <= h1 <= h0 + 2
    assert g0 <= g1 <= g0 + 3
    assert e0 <= e1 <= e0 + 5
    assert h1 < g1 < e1

    # Fuzzing at reps==1 with interval==4 never drops Hard to or below previous_interval (4d)
    for i in range(40):
        seed = f"card-easy-{i}:{on_time.isoformat()}"
        hf = schedule_next(
            after_easy, ReviewRating.HARD, on_time, fuzz_seed=seed
        ).next_state.interval_days
        gf = schedule_next(
            after_easy, ReviewRating.GOOD, on_time, fuzz_seed=seed
        ).next_state.interval_days
        ef_days = schedule_next(
            after_easy, ReviewRating.EASY, on_time, fuzz_seed=seed
        ).next_state.interval_days
        assert hf >= after_easy.interval_days + 1
        assert hf < gf < ef_days
        previews = preview_intervals(after_easy, on_time, fuzz_seed=seed)
        assert previews[ReviewRating.HARD] == format_interval(hf)
        assert previews[ReviewRating.GOOD] == format_interval(gf)
        assert previews[ReviewRating.EASY] == format_interval(ef_days)

