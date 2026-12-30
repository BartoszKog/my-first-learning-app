"""Persistence and queue orchestration for daily SRS flashcard reviews.

Rules:
- Cards entering ``Known`` (``1/1/0``) are auto-enrolled with ``due_date = tomorrow``.
- Once a card has a ``CardReview`` row, it stays in reviews across card content
  edits, learning progress resets (``Set default progress``), and ``Again`` grades.
- Never-reviewed cards (both auto-enrolled cards once their ``due_date`` arrives
  and pre-existing ``Known`` cards without a ``CardReview`` row) enter gradually
  up to the daily new-card limit, after real due reviews. Auto-enrolled cards
  take priority ahead of pre-existing ``Known`` cards within that new-card quota.
- Manually removing a card sets ``CardReview.excluded = True`` so it is not
  auto-re-enrolled while still ``Known``; the user can restore it from ``/review``.
"""

from __future__ import annotations

import os
import random
from dataclasses import dataclass
from datetime import date, timedelta

from sqlmodel import Session, select

from learning_app.data.models import Card, CardReview, LearningSet, ReviewLog
from learning_app.data.repository import _session, _utc_now, ensure_db
from learning_app.data.srs import (
    DEFAULT_EASE_FACTOR,
    ReviewRating,
    SrsState,
    local_review_day,
    schedule_next,
)

EXTRA_DUE_BATCH_SIZE = 15
EXTRA_NEW_BATCH_SIZE = 10


@dataclass(frozen=True)
class ReviewQueueItem:
    """One flashcard prepared for a review session."""

    card_id: str
    set_id: str
    set_file_name: str
    set_title: str
    set_kind: str
    verb: str
    person: str
    thing: str
    adjective: str
    adverb: str
    definition: str
    word: str
    example_sentence: str
    srs_state: SrsState
    is_new_enrollment: bool
    has_existing_review: bool
    is_first_review: bool = False
    in_session_requeue: bool = False


@dataclass(frozen=True)
class ReviewDashboardSummary:
    """Aggregate counts for the Home tile and the ``/review`` hub."""

    due_today_total: int
    new_known_available: int
    reviewed_today: int
    new_enrolled_today: int
    today_queue_count: int
    extra_available_count: int
    total_in_reviews: int
    total_excluded: int
    included_sets_count: int
    total_sets_count: int
    extra_due_available: int = 0
    extra_new_available: int = 0
    due_tomorrow_total: int = 0
    daily_new_limit: int = 15
    daily_review_limit: int = 50
    today_due_count: int = 0
    today_new_count: int = 0
    planned_new_tomorrow: int = 0
    upcoming_new_total: int = 0
    unlearned_in_included_sets: int = 0
    excluded_sets_new_or_unlearned: int = 0


@dataclass(frozen=True)
class ReviewUndoToken:
    """Snapshot allowing single-step undo of the most recent review grade."""

    card_id: str
    log_id: str
    existed_before: bool
    previous_due_date: str | None = None
    previous_interval_days: int = 0
    previous_ease_factor: float = DEFAULT_EASE_FACTOR
    previous_repetitions: int = 0
    previous_lapses: int = 0
    previous_last_reviewed_at: object = None
    previous_excluded: bool = False


@dataclass(frozen=True)
class ReviewExcludeUndoToken:
    """Snapshot allowing single-step undo of excluding a card during a session."""

    card_id: str
    existed_before: bool
    previous_excluded: bool = False


@dataclass(frozen=True)
class ManagedReviewCard:
    """Summary of one reviewable or excluded card shown in ``/review``."""

    card_id: str
    set_file_name: str
    set_title: str
    set_kind: str
    set_included: bool
    primary_text: str
    secondary_text: str
    due_date: str | None
    interval_days: int
    lapses: int
    excluded: bool
    is_enrolled: bool


@dataclass(frozen=True)
class SetReviewStatus:
    """Per-set summary for the ``/review/sets`` toggle screen.

    ``enrolled_count`` counts all active reviewable cards in the set (both
    non-excluded ``CardReview`` rows and pre-existing ``Known`` cards not yet
    enrolled), matching the active totals on Hub, Stats, and Cards.
    """

    set_id: str
    file_name: str
    title: str
    subtitle: str
    kind: str
    include_in_reviews: bool
    enrolled_count: int
    due_count: int
    new_known_count: int
    excluded_count: int


MATURE_INTERVAL_DAYS = 21


@dataclass(frozen=True)
class DailyActivityPoint:
    """One bar in the 7-day progress chart (past days, today, or tomorrow's forecast)."""

    day: date
    is_today: bool = False
    is_tomorrow: bool = False
    again_count: int = 0
    hard_count: int = 0
    good_count: int = 0
    easy_count: int = 0
    new_cards: int = 0
    review_cards: int = 0
    due_forecast: int = 0
    new_forecast: int = 0

    @property
    def ratings_total(self) -> int:
        return self.again_count + self.hard_count + self.good_count + self.easy_count

    @property
    def cards_total(self) -> int:
        return self.new_cards + self.review_cards


@dataclass(frozen=True)
class CardMaturityStats:
    """Active flashcard counts grouped by SM-2 interval maturity."""

    new_count: int = 0
    young_count: int = 0
    mature_count: int = 0
    total_active: int = 0


@dataclass(frozen=True)
class HeatmapDay:
    """One calendar day cell in the consistency heatmap."""

    day: date
    count: int = 0


@dataclass(frozen=True)
class RetentionStats:
    """Rating distribution and non-Again retention over a rolling day window."""

    window_days: int
    again_count: int = 0
    hard_count: int = 0
    good_count: int = 0
    easy_count: int = 0
    total_reviews: int = 0
    retention_rate: float | None = None


@dataclass(frozen=True)
class ForecastDay:
    """Projected due and planned new card counts for one upcoming study day."""

    day: date
    due_count: int = 0
    planned_new_count: int = 0


@dataclass(frozen=True)
class ReviewProgressStats:
    """Aggregated SRS progress, consistency, maturity, retention, and forecast stats."""

    study_day: date
    daily_review_limit: int
    current_streak: int
    longest_streak: int
    active_days_30d: int
    weekly_bars: tuple[DailyActivityPoint, ...]
    maturity: CardMaturityStats
    heatmap_days: tuple[HeatmapDay, ...]
    retention_30d: RetentionStats
    forecast_days: tuple[ForecastDay, ...]
    daily_new_limit: int = 15
    upcoming_new_total: int = 0


def is_card_known(card: Card) -> bool:
    """Return whether ``card`` is in the Known (``1/1/0``) learning state."""
    return bool(card.good_answer) and bool(card.good_answers_in_a_row) and (not bool(card.word_to_learn))


def enroll_card_if_known(
    session: Session,
    card: Card,
    *,
    today: date | None = None,
) -> CardReview | None:
    """Enroll a card into SRS due tomorrow when it reaches Known for the first time.

    Existing rows (including manually excluded ones) are left unchanged.
    """
    if not is_card_known(card):
        return None
    existing = session.get(CardReview, card.id)
    if existing is not None:
        return existing
    study_day = today if today is not None else local_review_day()
    tomorrow_iso = (study_day + timedelta(days=1)).isoformat()
    review = CardReview(
        card_id=card.id,
        due_date=tomorrow_iso,
        interval_days=0,
        ease_factor=DEFAULT_EASE_FACTOR,
        repetitions=0,
        lapses=0,
        last_reviewed_at=None,
        enrolled_at=_utc_now(),
        excluded=False,
    )
    session.add(review)
    return review


def review_fuzz_seed(card_id: str, study_day: date) -> str:
    """Return a deterministic fuzz seed shared by interval preview and grade persistence."""
    return f"{card_id}:{study_day.isoformat()}"


def _is_pending_retry_today(review: CardReview, today_iso: str) -> bool:
    """Return whether ``review`` is an unfinished same-day relearning retry."""
    return (
        review.last_reviewed_at is not None
        and int(review.interval_days or 0) == 0
        and review.due_date == today_iso
    )


def _order_bucketed_entries(
    entries: list[tuple[tuple, tuple, ReviewQueueItem]],
    *,
    shuffle: bool,
    rng: random.Random | None,
) -> list[ReviewQueueItem]:
    """Order entries by ascending ``bucket_key``, shuffling within each bucket when enabled."""
    if not entries:
        return []
    buckets: dict[tuple, list[tuple[tuple, ReviewQueueItem]]] = {}
    for bucket_key, det_key, item in entries:
        buckets.setdefault(bucket_key, []).append((det_key, item))

    shuffler = rng if rng is not None else random
    ordered: list[ReviewQueueItem] = []
    for bucket_key in sorted(buckets):
        bucket = buckets[bucket_key]
        bucket.sort(key=lambda pair: pair[0])
        items = [item for _, item in bucket]
        if shuffle and len(items) > 1:
            shuffler.shuffle(items)
        ordered.extend(items)
    return ordered


def extra_due_batch_size(daily_review_limit: int | None = None) -> int:
    """Return the maximum number of due cards drawn in one extra review batch."""
    _, review_limit = _resolve_limits(None, daily_review_limit)
    return max(1, min(review_limit, EXTRA_DUE_BATCH_SIZE))


def extra_new_batch_size(daily_new_limit: int | None = None) -> int:
    """Return the maximum number of new cards drawn in one extra review batch."""
    new_limit, _ = _resolve_limits(daily_new_limit, None)
    if new_limit <= 0:
        return EXTRA_NEW_BATCH_SIZE
    return max(1, min(new_limit, EXTRA_NEW_BATCH_SIZE))


def _resolve_limits(
    daily_new_limit: int | None,
    daily_review_limit: int | None,
) -> tuple[int, int]:
    from learning_app.ui.review_preferences import ReviewPreferences

    new_limit = (
        int(daily_new_limit)
        if daily_new_limit is not None
        else ReviewPreferences.daily_new_limit
    )
    review_limit = (
        int(daily_review_limit)
        if daily_review_limit is not None
        else ReviewPreferences.daily_review_limit
    )
    return max(0, new_limit), max(0, review_limit)


def _today_log_counts(session: Session, today_iso: str) -> tuple[int, int]:
    logs = session.exec(
        select(ReviewLog).where(ReviewLog.reviewed_date == today_iso)
    ).all()
    reviewed_card_ids = {row.card_id for row in logs}
    new_card_ids = {row.card_id for row in logs if row.is_new_enrollment}
    return len(reviewed_card_ids), len(new_card_ids)


def _target_sets(
    session: Session,
    *,
    file_name: str | None = None,
    only_included: bool = True,
) -> list[LearningSet]:
    sets = list(session.exec(select(LearningSet)).all())
    sets = [s for s in sets if s.source_file_name]
    if file_name is not None:
        basename = os.path.basename(str(file_name))
        return [s for s in sets if s.source_file_name == basename]
    if only_included:
        return [s for s in sets if bool(s.include_in_reviews)]
    return sets


def get_review_dashboard_summary(
    *,
    today: date | None = None,
    daily_new_limit: int | None = None,
    daily_review_limit: int | None = None,
    file_name: str | None = None,
) -> ReviewDashboardSummary:
    """Compute today's review counts and totals across included sets (or one set)."""
    ensure_db()
    study_day = today if today is not None else local_review_day()
    today_iso = study_day.isoformat()
    tomorrow_iso = (study_day + timedelta(days=1)).isoformat()
    new_limit, review_limit = _resolve_limits(daily_new_limit, daily_review_limit)

    with _session() as session:
        all_sets = [
            s for s in session.exec(select(LearningSet)).all() if s.source_file_name
        ]
        included_sets_count = sum(1 for s in all_sets if bool(s.include_in_reviews))
        total_sets_count = len(all_sets)

        scoped_sets = _target_sets(
            session,
            file_name=file_name,
            only_included=(file_name is None),
        )
        scoped_set_ids = {s.id for s in scoped_sets}
        excluded_set_ids = {s.id for s in all_sets if not bool(s.include_in_reviews)}

        cards = list(session.exec(select(Card)).all())
        reviews_by_card = {
            r.card_id: r for r in session.exec(select(CardReview)).all()
        }

        pending_retry_today = 0
        due_today_unstarted = 0
        due_tomorrow_total = 0
        new_known_available = 0
        new_for_tomorrow = 0
        new_for_future_after_tomorrow = 0
        unlearned_in_included_sets = 0
        excluded_sets_new_or_unlearned = 0
        total_in_reviews = 0
        total_excluded = 0

        for card in cards:
            review = reviews_by_card.get(card.id)
            if review is not None and review.excluded:
                if card.set_id in scoped_set_ids:
                    total_excluded += 1
                continue
            if review is not None:
                if card.set_id in scoped_set_ids:
                    total_in_reviews += 1
                    if review.last_reviewed_at is None:
                        if review.due_date <= today_iso:
                            new_known_available += 1
                        elif review.due_date <= tomorrow_iso:
                            new_for_tomorrow += 1
                        else:
                            new_for_future_after_tomorrow += 1
                    elif _is_pending_retry_today(review, today_iso):
                        pending_retry_today += 1
                        due_tomorrow_total += 1
                    else:
                        if review.due_date <= today_iso:
                            due_today_unstarted += 1
                        if review.due_date <= tomorrow_iso:
                            due_tomorrow_total += 1
                elif (
                    file_name is None
                    and card.set_id in excluded_set_ids
                    and review.last_reviewed_at is None
                ):
                    excluded_sets_new_or_unlearned += 1
            elif card.set_id in scoped_set_ids:
                if is_card_known(card):
                    total_in_reviews += 1
                    new_known_available += 1
                else:
                    unlearned_in_included_sets += 1
            elif file_name is None and card.set_id in excluded_set_ids:
                excluded_sets_new_or_unlearned += 1

        reviewed_today, new_enrolled_today = _today_log_counts(session, today_iso)

    remaining_new_quota = max(0, new_limit - new_enrolled_today)
    remaining_total_quota = max(0, review_limit - reviewed_today)

    due_today_total = pending_retry_today + due_today_unstarted
    due_capped = min(due_today_unstarted, remaining_total_quota)
    new_capped = min(
        new_known_available,
        remaining_new_quota,
        max(0, remaining_total_quota - due_capped),
    )
    today_due_count = pending_retry_today + due_capped
    today_queue_count = today_due_count + new_capped
    extra_due_available = max(0, due_today_unstarted - due_capped)
    extra_new_available = max(0, new_known_available - new_capped)
    extra_available_count = extra_due_available + extra_new_available

    tomorrow_new_pool = extra_new_available + new_for_tomorrow
    upcoming_new_total = tomorrow_new_pool + new_for_future_after_tomorrow
    planned_new_tomorrow = min(
        tomorrow_new_pool,
        new_limit,
        max(0, review_limit - due_tomorrow_total),
    )

    return ReviewDashboardSummary(
        due_today_total=due_today_total,
        new_known_available=new_known_available,
        reviewed_today=reviewed_today,
        new_enrolled_today=new_enrolled_today,
        today_queue_count=today_queue_count,
        extra_available_count=extra_available_count,
        total_in_reviews=total_in_reviews,
        total_excluded=total_excluded,
        included_sets_count=included_sets_count,
        total_sets_count=total_sets_count,
        extra_due_available=extra_due_available,
        extra_new_available=extra_new_available,
        due_tomorrow_total=due_tomorrow_total,
        daily_new_limit=new_limit,
        daily_review_limit=review_limit,
        today_due_count=today_due_count,
        today_new_count=new_capped,
        planned_new_tomorrow=planned_new_tomorrow,
        upcoming_new_total=upcoming_new_total,
        unlearned_in_included_sets=unlearned_in_included_sets,
        excluded_sets_new_or_unlearned=excluded_sets_new_or_unlearned,
    )


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _compute_streaks(active_dates: set[date], study_day: date) -> tuple[int, int]:
    """Return ``(current_streak, longest_streak)`` from active review dates <= ``study_day``."""
    eligible = sorted(d for d in active_dates if d <= study_day)
    if not eligible:
        return 0, 0

    longest = 1
    run = 1
    for idx in range(1, len(eligible)):
        if (eligible[idx] - eligible[idx - 1]).days == 1:
            run += 1
            longest = max(longest, run)
        else:
            run = 1

    eligible_set = set(eligible)
    if study_day in eligible_set:
        cursor = study_day
    elif (study_day - timedelta(days=1)) in eligible_set:
        cursor = study_day - timedelta(days=1)
    else:
        return 0, longest

    current = 0
    while cursor in eligible_set:
        current += 1
        cursor -= timedelta(days=1)
    return current, longest


def get_review_progress_stats(
    *,
    today: date | None = None,
    history_days: int = 5,
    heatmap_weeks: int = 12,
    forecast_days: int = 14,
    daily_new_limit: int | None = None,
    daily_review_limit: int | None = None,
    file_name: str | None = None,
) -> ReviewProgressStats:
    """Compute progress, consistency, maturity, retention, and forecast stats."""
    ensure_db()
    study_day = today if today is not None else local_review_day()
    today_iso = study_day.isoformat()
    history_span = max(1, int(history_days))
    weeks_span = max(1, int(heatmap_weeks))
    forecast_span = max(1, int(forecast_days))
    new_limit, review_limit = _resolve_limits(daily_new_limit, daily_review_limit)

    tomorrow = study_day + timedelta(days=1)
    tomorrow_iso = tomorrow.isoformat()
    forecast_end = study_day + timedelta(days=forecast_span)
    forecast_counts: dict[date, int] = {
        study_day + timedelta(days=offset): 0
        for offset in range(1, forecast_span + 1)
    }
    newly_unlocking_by_day: dict[date, int] = {}

    with _session() as session:
        scoped_sets = _target_sets(
            session,
            file_name=file_name,
            only_included=(file_name is None),
        )
        scoped_set_ids = {s.id for s in scoped_sets}

        cards = list(session.exec(select(Card)).all())
        reviews_by_card = {
            r.card_id: r for r in session.exec(select(CardReview)).all()
        }

        scoped_card_ids: set[str] = set()
        new_count = 0
        young_count = 0
        mature_count = 0
        due_today_total = 0
        new_known_available = 0
        new_after_forecast_end = 0

        for card in cards:
            if card.set_id not in scoped_set_ids:
                continue
            scoped_card_ids.add(card.id)
            review = reviews_by_card.get(card.id)
            if review is not None and review.excluded:
                continue
            if review is not None:
                interval = int(review.interval_days or 0)
                if review.last_reviewed_at is None:
                    new_count += 1
                elif interval < MATURE_INTERVAL_DAYS:
                    young_count += 1
                else:
                    mature_count += 1

                if review.last_reviewed_at is None:
                    if review.due_date <= today_iso:
                        new_known_available += 1
                    else:
                        due_day = _parse_iso_date(review.due_date)
                        if due_day is None or due_day <= tomorrow:
                            newly_unlocking_by_day[tomorrow] = (
                                newly_unlocking_by_day.get(tomorrow, 0) + 1
                            )
                        elif due_day <= forecast_end:
                            newly_unlocking_by_day[due_day] = (
                                newly_unlocking_by_day.get(due_day, 0) + 1
                            )
                        else:
                            new_after_forecast_end += 1
                elif _is_pending_retry_today(review, today_iso):
                    forecast_counts[tomorrow] += 1
                else:
                    if review.due_date <= today_iso:
                        due_today_total += 1
                    if review.due_date <= tomorrow_iso:
                        forecast_counts[tomorrow] += 1
                    else:
                        due_day = _parse_iso_date(review.due_date)
                        if due_day is not None and tomorrow < due_day <= forecast_end:
                            forecast_counts[due_day] += 1
            elif is_card_known(card):
                new_count += 1
                new_known_available += 1

        reviewed_today, new_enrolled_today = _today_log_counts(session, today_iso)
        logs = list(session.exec(select(ReviewLog)).all())

        if file_name is not None:
            logs = [row for row in logs if row.card_id in scoped_card_ids]

        ratings_by_day: dict[date, dict[int, int]] = {}
        cards_by_day: dict[date, set[str]] = {}
        new_cards_by_day: dict[date, set[str]] = {}

        for row in logs:
            log_day = _parse_iso_date(row.reviewed_date)
            if log_day is None or log_day > study_day:
                continue
            day_ratings = ratings_by_day.setdefault(log_day, {})
            rating_val = int(row.rating)
            day_ratings[rating_val] = day_ratings.get(rating_val, 0) + 1

            day_cards = cards_by_day.setdefault(log_day, set())
            day_cards.add(row.card_id)
            if row.is_new_enrollment:
                new_cards_by_day.setdefault(log_day, set()).add(row.card_id)

    remaining_new_quota = max(0, new_limit - new_enrolled_today)
    remaining_total_quota = max(0, review_limit - reviewed_today)
    due_capped = min(due_today_total, remaining_total_quota)
    new_capped = min(
        new_known_available,
        remaining_new_quota,
        max(0, remaining_total_quota - due_capped),
    )
    extra_new_available = max(0, new_known_available - new_capped)
    upcoming_new_total = (
        extra_new_available
        + sum(newly_unlocking_by_day.values())
        + new_after_forecast_end
    )

    pool = extra_new_available
    forecast_list: list[ForecastDay] = []
    for offset in range(1, forecast_span + 1):
        day = study_day + timedelta(days=offset)
        pool += newly_unlocking_by_day.get(day, 0)
        due_d = forecast_counts[day]
        free_slots = max(0, review_limit - due_d)
        planned_new = min(pool, new_limit, free_slots)
        pool -= planned_new
        forecast_list.append(
            ForecastDay(
                day=day,
                due_count=due_d,
                planned_new_count=planned_new,
            )
        )
    forecast = tuple(forecast_list)

    weekly_points: list[DailyActivityPoint] = []
    for offset in range(-history_span, 1):
        day = study_day + timedelta(days=offset)
        day_ratings = ratings_by_day.get(day, {})
        all_day_cards = cards_by_day.get(day, set())
        new_day_cards = new_cards_by_day.get(day, set()) & all_day_cards
        weekly_points.append(
            DailyActivityPoint(
                day=day,
                is_today=(offset == 0),
                is_tomorrow=False,
                again_count=day_ratings.get(int(ReviewRating.AGAIN), 0),
                hard_count=day_ratings.get(int(ReviewRating.HARD), 0),
                good_count=day_ratings.get(int(ReviewRating.GOOD), 0),
                easy_count=day_ratings.get(int(ReviewRating.EASY), 0),
                new_cards=len(new_day_cards),
                review_cards=len(all_day_cards) - len(new_day_cards),
                due_forecast=0,
            )
        )
    weekly_points.append(
        DailyActivityPoint(
            day=tomorrow,
            is_today=False,
            is_tomorrow=True,
            due_forecast=forecast[0].due_count,
            new_forecast=forecast[0].planned_new_count,
        )
    )

    active_dates = {day for day, card_ids in cards_by_day.items() if card_ids}
    current_streak, longest_streak = _compute_streaks(active_dates, study_day)

    window_30_start = study_day - timedelta(days=29)
    active_days_30d = sum(
        1 for day in active_dates if window_30_start <= day <= study_day
    )

    r_again = 0
    r_hard = 0
    r_good = 0
    r_easy = 0
    for day, day_ratings in ratings_by_day.items():
        if window_30_start <= day <= study_day:
            r_again += day_ratings.get(int(ReviewRating.AGAIN), 0)
            r_hard += day_ratings.get(int(ReviewRating.HARD), 0)
            r_good += day_ratings.get(int(ReviewRating.GOOD), 0)
            r_easy += day_ratings.get(int(ReviewRating.EASY), 0)
    r_total = r_again + r_hard + r_good + r_easy
    retention_rate = ((r_hard + r_good + r_easy) / r_total) if r_total > 0 else None

    current_week_monday = study_day - timedelta(days=study_day.weekday())
    grid_start = current_week_monday - timedelta(weeks=weeks_span - 1)
    total_grid_days = (study_day - grid_start).days + 1
    heatmap_days = tuple(
        HeatmapDay(
            day=grid_start + timedelta(days=i),
            count=len(cards_by_day.get(grid_start + timedelta(days=i), set())),
        )
        for i in range(total_grid_days)
    )

    maturity = CardMaturityStats(
        new_count=new_count,
        young_count=young_count,
        mature_count=mature_count,
        total_active=new_count + young_count + mature_count,
    )
    retention_30d = RetentionStats(
        window_days=30,
        again_count=r_again,
        hard_count=r_hard,
        good_count=r_good,
        easy_count=r_easy,
        total_reviews=r_total,
        retention_rate=retention_rate,
    )

    return ReviewProgressStats(
        study_day=study_day,
        daily_review_limit=review_limit,
        current_streak=current_streak,
        longest_streak=longest_streak,
        active_days_30d=active_days_30d,
        weekly_bars=tuple(weekly_points),
        maturity=maturity,
        heatmap_days=heatmap_days,
        retention_30d=retention_30d,
        forecast_days=forecast,
        daily_new_limit=new_limit,
        upcoming_new_total=upcoming_new_total,
    )


def build_review_queue(
    *,
    today: date | None = None,
    daily_new_limit: int | None = None,
    daily_review_limit: int | None = None,
    file_name: str | None = None,
    ignore_daily_cap: bool = False,
    extra_mode: str | None = None,
    shuffle: bool = True,
    rng: random.Random | None = None,
) -> list[ReviewQueueItem]:
    """Build the ordered queue of flashcards for a review session."""
    ensure_db()
    study_day = today if today is not None else local_review_day()
    today_iso = study_day.isoformat()
    new_limit, review_limit = _resolve_limits(daily_new_limit, daily_review_limit)

    resolved_extra = (extra_mode or "").strip().lower() or None
    if resolved_extra is None and ignore_daily_cap:
        resolved_extra = "all"

    with _session() as session:
        scoped_sets = _target_sets(
            session,
            file_name=file_name,
            only_included=(file_name is None),
        )
        sets_by_id = {s.id: s for s in scoped_sets}
        if not sets_by_id:
            return []

        cards = [
            card
            for card in session.exec(select(Card)).all()
            if card.set_id in sets_by_id
        ]
        reviews_by_card = {
            r.card_id: r for r in session.exec(select(CardReview)).all()
        }

        retry_entries: list[tuple[tuple, tuple, ReviewQueueItem]] = []
        due_entries: list[tuple[tuple, tuple, ReviewQueueItem]] = []
        new_entries: list[tuple[tuple, tuple, ReviewQueueItem]] = []

        for card in cards:
            learning_set = sets_by_id[card.set_id]
            review = reviews_by_card.get(card.id)
            if review is not None:
                if review.excluded or review.due_date > today_iso:
                    continue
                if review.last_reviewed_at is None:
                    item = _to_queue_item(
                        card,
                        learning_set,
                        srs_state=_state_from_review(review),
                        is_new_enrollment=False,
                        has_existing_review=True,
                        is_first_review=True,
                    )
                    new_entries.append(
                        (
                            (0, review.due_date),
                            (0, review.due_date, card.position, card.id),
                            item,
                        )
                    )
                elif _is_pending_retry_today(review, today_iso):
                    item = _to_queue_item(
                        card,
                        learning_set,
                        srs_state=_state_from_review(review),
                        is_new_enrollment=False,
                        has_existing_review=True,
                        is_first_review=False,
                        in_session_requeue=True,
                    )
                    retry_entries.append(
                        (
                            (0,),
                            (card.position, card.id),
                            item,
                        )
                    )
                else:
                    item = _to_queue_item(
                        card,
                        learning_set,
                        srs_state=_state_from_review(review),
                        is_new_enrollment=False,
                        has_existing_review=True,
                        is_first_review=False,
                    )
                    due_entries.append(
                        (
                            (review.due_date,),
                            (review.due_date, review.interval_days, card.position, card.id),
                            item,
                        )
                    )
            elif is_card_known(card):
                item = _to_queue_item(
                    card,
                    learning_set,
                    srs_state=SrsState(),
                    is_new_enrollment=True,
                    has_existing_review=False,
                    is_first_review=True,
                )
                new_entries.append(
                    (
                        (1, ""),
                        (1, learning_set.title.lower(), card.position, card.id),
                        item,
                    )
                )

        reviewed_today, new_enrolled_today = _today_log_counts(session, today_iso)

    retry_items = _order_bucketed_entries(retry_entries, shuffle=shuffle, rng=rng)
    due_items = _order_bucketed_entries(due_entries, shuffle=shuffle, rng=rng)
    new_items = _order_bucketed_entries(new_entries, shuffle=shuffle, rng=rng)

    if resolved_extra == "due":
        return due_items[: extra_due_batch_size(review_limit)]
    if resolved_extra == "new":
        return new_items[: extra_new_batch_size(new_limit)]
    if resolved_extra == "all":
        due_cap = extra_due_batch_size(review_limit)
        selected_due = due_items[:due_cap]
        slots_left = max(0, due_cap - len(selected_due))
        selected_new = new_items[: min(extra_new_batch_size(new_limit), slots_left)]
        return selected_due + selected_new

    remaining_new = max(0, new_limit - new_enrolled_today)
    remaining_total = max(0, review_limit - reviewed_today)

    selected_due = due_items[:remaining_total]
    slots_left = max(0, remaining_total - len(selected_due))
    selected_new = new_items[: min(remaining_new, slots_left)]
    return retry_items + selected_due + selected_new


def record_review_grade(
    card_id: str,
    rating: ReviewRating,
    *,
    today: date | None = None,
    is_new_enrollment: bool = False,
    is_retry: bool | None = None,
    apply_fuzz: bool = True,
) -> tuple[ReviewUndoToken, SrsState, bool] | None:
    """Persist one flashcard rating immediately and return an Undo token.

    Returns:
        Tuple ``(undo_token, next_state, requeue_in_session)``, or ``None`` if
        the card no longer exists.
    """
    ensure_db()
    study_day = today if today is not None else local_review_day()
    today_iso = study_day.isoformat()
    now_utc = _utc_now()

    with _session() as session:
        card = session.get(Card, str(card_id))
        if card is None:
            return None
        existing = session.get(CardReview, card.id)
        if existing is not None:
            existed_before = True
            current_state = _state_from_review(existing)
            prev_due = existing.due_date
            prev_interval = existing.interval_days
            prev_ef = existing.ease_factor
            prev_reps = existing.repetitions
            prev_lapses = existing.lapses
            prev_last = existing.last_reviewed_at
            prev_excluded = existing.excluded
        else:
            existed_before = False
            current_state = SrsState()
            prev_due = None
            prev_interval = 0
            prev_ef = DEFAULT_EASE_FACTOR
            prev_reps = 0
            prev_lapses = 0
            prev_last = None
            prev_excluded = False

        if is_retry is not None:
            effective_is_retry = bool(is_retry)
        else:
            effective_is_retry = existing is not None and _is_pending_retry_today(
                existing, today_iso
            )

        fuzz_seed = review_fuzz_seed(str(card_id), study_day) if apply_fuzz else None
        transition = schedule_next(
            current_state,
            rating,
            study_day,
            is_retry=effective_is_retry,
            fuzz_seed=fuzz_seed,
        )
        next_state = transition.next_state
        next_due_iso = (
            next_state.due_date.isoformat()
            if next_state.due_date is not None
            else today_iso
        )

        if existing is not None:
            existing.due_date = next_due_iso
            existing.interval_days = next_state.interval_days
            existing.ease_factor = next_state.ease_factor
            existing.repetitions = next_state.repetitions
            existing.lapses = next_state.lapses
            existing.last_reviewed_at = now_utc
            existing.excluded = False
            session.add(existing)
        else:
            session.add(
                CardReview(
                    card_id=str(card_id),
                    due_date=next_due_iso,
                    interval_days=next_state.interval_days,
                    ease_factor=next_state.ease_factor,
                    repetitions=next_state.repetitions,
                    lapses=next_state.lapses,
                    last_reviewed_at=now_utc,
                    enrolled_at=now_utc,
                    excluded=False,
                )
            )

        first_srs_grade = (is_new_enrollment and not existed_before) or (
            existed_before and prev_last is None
        )
        log_row = ReviewLog(
            card_id=str(card_id),
            rating=int(rating),
            reviewed_date=today_iso,
            reviewed_at=now_utc,
            is_new_enrollment=bool(first_srs_grade),
            interval_before=current_state.interval_days,
            interval_after=next_state.interval_days,
        )
        session.add(log_row)
        session.flush()
        log_id = log_row.id

    token = ReviewUndoToken(
        card_id=str(card_id),
        log_id=log_id,
        existed_before=existed_before,
        previous_due_date=prev_due,
        previous_interval_days=prev_interval,
        previous_ease_factor=prev_ef,
        previous_repetitions=prev_reps,
        previous_lapses=prev_lapses,
        previous_last_reviewed_at=prev_last,
        previous_excluded=prev_excluded,
    )
    return token, next_state, transition.requeue_in_session


def undo_review_grade(token: ReviewUndoToken) -> None:
    """Revert the database effect of the grade captured in ``token``."""
    ensure_db()
    with _session() as session:
        log_row = session.get(ReviewLog, token.log_id)
        if log_row is not None:
            session.delete(log_row)

        review = session.get(CardReview, token.card_id)
        if token.existed_before:
            if review is not None:
                review.due_date = token.previous_due_date or local_review_day().isoformat()
                review.interval_days = token.previous_interval_days
                review.ease_factor = token.previous_ease_factor
                review.repetitions = token.previous_repetitions
                review.lapses = token.previous_lapses
                review.last_reviewed_at = token.previous_last_reviewed_at
                review.excluded = token.previous_excluded
                session.add(review)
        else:
            if review is not None:
                session.delete(review)


def exclude_card_from_review(
    card_id: str,
    *,
    today: date | None = None,
) -> ReviewExcludeUndoToken | None:
    """Exclude ``card_id`` from daily reviews and return a single-step Undo token."""
    ensure_db()
    study_day = today if today is not None else local_review_day()
    today_iso = study_day.isoformat()
    with _session() as session:
        card = session.get(Card, str(card_id))
        if card is None:
            return None
        review = session.get(CardReview, card.id)
        if review is None:
            session.add(
                CardReview(
                    card_id=card.id,
                    due_date=today_iso,
                    interval_days=0,
                    ease_factor=DEFAULT_EASE_FACTOR,
                    repetitions=0,
                    lapses=0,
                    last_reviewed_at=None,
                    enrolled_at=_utc_now(),
                    excluded=True,
                )
            )
            return ReviewExcludeUndoToken(
                card_id=card.id,
                existed_before=False,
                previous_excluded=False,
            )
        prev_excluded = bool(review.excluded)
        review.excluded = True
        session.add(review)
        return ReviewExcludeUndoToken(
            card_id=card.id,
            existed_before=True,
            previous_excluded=prev_excluded,
        )


def undo_card_review_exclusion(token: ReviewExcludeUndoToken) -> None:
    """Revert the database effect of ``exclude_card_from_review``."""
    ensure_db()
    with _session() as session:
        review = session.get(CardReview, token.card_id)
        if token.existed_before:
            if review is not None:
                review.excluded = token.previous_excluded
                session.add(review)
        else:
            if review is not None:
                session.delete(review)


def set_card_review_excluded(
    card_id: str,
    excluded: bool,
    *,
    today: date | None = None,
) -> None:
    """Manually remove a flashcard from daily reviews or restore it."""
    ensure_db()
    study_day = today if today is not None else local_review_day()
    today_iso = study_day.isoformat()
    with _session() as session:
        card = session.get(Card, str(card_id))
        if card is None:
            return
        review = session.get(CardReview, card.id)
        if review is None:
            review = CardReview(
                card_id=card.id,
                due_date=today_iso,
                interval_days=0,
                ease_factor=DEFAULT_EASE_FACTOR,
                repetitions=0,
                lapses=0,
                last_reviewed_at=None,
                enrolled_at=_utc_now(),
                excluded=bool(excluded),
            )
            session.add(review)
            return
        review.excluded = bool(excluded)
        session.add(review)


def list_review_cards(
    *,
    status: str = "active",
    search: str = "",
    file_name: str | None = None,
    today: date | None = None,
) -> list[ManagedReviewCard]:
    """List reviewable or manually excluded flashcards for ``/review`` management.

    Args:
        status: ``"active"`` (all cards in reviews), ``"due"`` (due today or
            pending new Known cards from included sets), or ``"excluded"``
            (manually removed flashcards).
        search: Case-insensitive substring filter across card content and set title.
        file_name: Optional set basename filter.
    """
    ensure_db()
    study_day = today if today is not None else local_review_day()
    today_iso = study_day.isoformat()
    needle = search.strip().lower()

    with _session() as session:
        scoped_sets = _target_sets(session, file_name=file_name, only_included=False)
        sets_by_id = {s.id: s for s in scoped_sets}
        if not sets_by_id:
            return []

        cards = [
            card
            for card in session.exec(select(Card)).all()
            if card.set_id in sets_by_id
        ]
        reviews_by_card = {
            r.card_id: r for r in session.exec(select(CardReview)).all()
        }

        items: list[ManagedReviewCard] = []
        for card in cards:
            learning_set = sets_by_id[card.set_id]
            review = reviews_by_card.get(card.id)
            set_included = bool(learning_set.include_in_reviews)

            if status == "excluded":
                if review is None or not review.excluded:
                    continue
            elif status == "due":
                if not set_included:
                    continue
                if review is not None:
                    if review.excluded or review.due_date > today_iso:
                        continue
                elif not is_card_known(card):
                    continue
            else:
                # "active"
                if review is not None:
                    if review.excluded:
                        continue
                elif not is_card_known(card):
                    continue

            primary, secondary = _card_preview_texts(card, learning_set.kind)
            if needle:
                haystack = f"{primary} {secondary} {learning_set.title}".lower()
                if needle not in haystack:
                    continue

            items.append(
                ManagedReviewCard(
                    card_id=card.id,
                    set_file_name=learning_set.source_file_name or "",
                    set_title=learning_set.title,
                    set_kind=learning_set.kind,
                    set_included=set_included,
                    primary_text=primary,
                    secondary_text=secondary,
                    due_date=review.due_date if review is not None else None,
                    interval_days=review.interval_days if review is not None else 0,
                    lapses=review.lapses if review is not None else 0,
                    excluded=bool(review.excluded) if review is not None else False,
                    is_enrolled=review is not None,
                )
            )

    items.sort(
        key=lambda item: (
            item.due_date or "9999-99-99",
            item.set_title.lower(),
            item.primary_text.lower(),
        )
    )
    return items


def list_sets_review_status(*, today: date | None = None) -> list[SetReviewStatus]:
    """Return every set with its ``include_in_reviews`` flag and review counts."""
    ensure_db()
    study_day = today if today is not None else local_review_day()
    today_iso = study_day.isoformat()

    with _session() as session:
        sets = [
            s for s in session.exec(select(LearningSet)).all() if s.source_file_name
        ]
        cards = list(session.exec(select(Card)).all())
        reviews_by_card = {
            r.card_id: r for r in session.exec(select(CardReview)).all()
        }

        counts: dict[str, dict[str, int]] = {
            s.id: {"enrolled": 0, "due": 0, "new_known": 0, "excluded": 0}
            for s in sets
        }
        for card in cards:
            bucket = counts.get(card.set_id)
            if bucket is None:
                continue
            review = reviews_by_card.get(card.id)
            if review is not None:
                if review.excluded:
                    bucket["excluded"] += 1
                else:
                    bucket["enrolled"] += 1
                    if review.last_reviewed_at is None:
                        if review.due_date <= today_iso:
                            bucket["new_known"] += 1
                    elif review.due_date <= today_iso:
                        bucket["due"] += 1
            elif is_card_known(card):
                bucket["enrolled"] += 1
                bucket["new_known"] += 1

        statuses = [
            SetReviewStatus(
                set_id=s.id,
                file_name=s.source_file_name or "",
                title=s.title,
                subtitle=s.subtitle or "",
                kind=s.kind,
                include_in_reviews=bool(s.include_in_reviews),
                enrolled_count=counts[s.id]["enrolled"],
                due_count=counts[s.id]["due"],
                new_known_count=counts[s.id]["new_known"],
                excluded_count=counts[s.id]["excluded"],
            )
            for s in sets
        ]

    statuses.sort(key=lambda item: item.title.lower())
    return statuses


def get_learning_set_include_in_reviews(file_name: str) -> bool:
    """Return whether ``file_name`` is included in daily reviews (defaults to ``True``)."""
    ensure_db()
    basename = os.path.basename(str(file_name))
    with _session() as session:
        learning_set = session.exec(
            select(LearningSet).where(LearningSet.source_file_name == basename)
        ).first()
        if learning_set is None:
            return True
        return bool(learning_set.include_in_reviews)


def set_learning_set_include_in_reviews(file_name: str, include: bool) -> None:
    """Persist ``LearningSet.include_in_reviews`` for one set."""
    ensure_db()
    basename = os.path.basename(str(file_name))
    with _session() as session:
        learning_set = session.exec(
            select(LearningSet).where(LearningSet.source_file_name == basename)
        ).first()
        if learning_set is None:
            return
        learning_set.include_in_reviews = bool(include)
        session.add(learning_set)


def _state_from_review(review: CardReview) -> SrsState:
    due = None
    if review.due_date:
        try:
            due = date.fromisoformat(review.due_date)
        except ValueError:
            due = None
    return SrsState(
        interval_days=int(review.interval_days or 0),
        ease_factor=float(review.ease_factor or DEFAULT_EASE_FACTOR),
        repetitions=int(review.repetitions or 0),
        lapses=int(review.lapses or 0),
        due_date=due,
    )


def _to_queue_item(
    card: Card,
    learning_set: LearningSet,
    *,
    srs_state: SrsState,
    is_new_enrollment: bool,
    has_existing_review: bool,
    is_first_review: bool = False,
    in_session_requeue: bool = False,
) -> ReviewQueueItem:
    return ReviewQueueItem(
        card_id=card.id,
        set_id=learning_set.id,
        set_file_name=learning_set.source_file_name or "",
        set_title=learning_set.title,
        set_kind=learning_set.kind,
        verb=card.verb or "",
        person=card.person or "",
        thing=card.thing or "",
        adjective=card.adjective or "",
        adverb=card.adverb or "",
        definition=card.definition or "",
        word=card.word or "",
        example_sentence=card.example_sentence or "",
        srs_state=srs_state,
        is_new_enrollment=is_new_enrollment,
        has_existing_review=has_existing_review,
        is_first_review=is_first_review,
        in_session_requeue=in_session_requeue,
    )


def _card_preview_texts(card: Card, kind: str) -> tuple[str, str]:
    if kind == "definitions":
        return (card.word or "").strip(), (card.definition or "").strip()
    forms = [
        text.strip()
        for text in (card.verb, card.person, card.thing, card.adjective, card.adverb)
        if text and text.strip()
    ]
    if not forms:
        return "", ""
    return forms[0], " / ".join(forms[1:]) if len(forms) > 1 else ""
