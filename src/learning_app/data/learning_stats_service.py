"""Statistics and 5-state mastery aggregation for main learning sets and combined activity.

Provides a single source of truth for classifying cards into the five learning
states (``Known``, ``1 step left``, ``Learning``, ``Retry``, ``To learn``),
per-set accuracy and recent-session queries for ``/set/stats``, and combined
Learning + SRS daily activity queries for ``/stats``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pandas as pd
from sqlmodel import select

from learning_app.data.constants import StatsColumns
from learning_app.data.models import (
    Card,
    LearningSet,
    PracticeLog,
    ReviewLog,
    SetOpened,
)
from learning_app.data.repository import _session, ensure_db
from learning_app.data.review_service import (
    HeatmapDay,
    ReviewProgressStats,
    _compute_streaks,
    _parse_iso_date,
    get_review_progress_stats,
)
from learning_app.data.srs import local_review_day

STATE_KNOWN = "Known"
STATE_ONE_STEP = "1 step left"
STATE_LEARNING = "Learning"
STATE_RETRY = "Retry"
STATE_TO_LEARN = "To learn"

LEARNING_STATE_ORDER: tuple[str, ...] = (
    STATE_KNOWN,
    STATE_ONE_STEP,
    STATE_LEARNING,
    STATE_RETRY,
    STATE_TO_LEARN,
)

SCOPE_ALL = "all"
SCOPE_SETS = "sets"
SCOPE_SRS = "srs"
VALID_SCOPES: frozenset[str] = frozenset({SCOPE_ALL, SCOPE_SETS, SCOPE_SRS})


@dataclass(frozen=True)
class SetMasteryCounts:
    """Card counts broken down across the five main-learning mastery states."""

    known: int = 0
    one_step_left: int = 0
    learning: int = 0
    retry: int = 0
    to_learn: int = 0

    @property
    def total(self) -> int:
        return self.known + self.one_step_left + self.learning + self.retry + self.to_learn

    @property
    def in_progress(self) -> int:
        return self.one_step_left + self.learning + self.retry

    @property
    def known_ratio(self) -> float:
        return (self.known / self.total) if self.total > 0 else 0.0

    def count_for(self, state: str) -> int:
        mapping = {
            STATE_KNOWN: self.known,
            STATE_ONE_STEP: self.one_step_left,
            STATE_LEARNING: self.learning,
            STATE_RETRY: self.retry,
            STATE_TO_LEARN: self.to_learn,
        }
        return mapping.get(state, 0)


@dataclass(frozen=True)
class SessionActivityPoint:
    """Aggregated result of one visited practice session (``SetOpened`` row)."""

    opened_at: datetime
    label: str
    checks: int
    correct_answers: int
    mistakes: int
    is_today: bool = False

    @property
    def accuracy_rate(self) -> float | None:
        return (self.correct_answers / self.checks) if self.checks > 0 else None


@dataclass(frozen=True)
class SetAccuracyStats:
    """Lifetime check accuracy and mistake totals for one set or across all sets."""

    total_checks: int = 0
    correct_answers: int = 0
    mistakes: int = 0
    hard_cards_count: int = 0
    accuracy_rate: float | None = None


@dataclass(frozen=True)
class SetLearningStats:
    """Complete per-set statistics payload for ``/set/stats``."""

    file_name: str
    title: str
    kind: str
    mastery: SetMasteryCounts
    accuracy: SetAccuracyStats
    sessions_count: int
    recent_sessions: tuple[SessionActivityPoint, ...]


@dataclass(frozen=True)
class CombinedDailyPoint:
    """One day in the 7-day combined Learning + SRS activity bar chart."""

    day: date
    is_today: bool = False
    learning_checks: int = 0
    learning_correct: int = 0
    srs_reviews: int = 0

    @property
    def total(self) -> int:
        return self.learning_checks + self.srs_reviews

    def value_for(self, scope: str) -> int:
        if scope == SCOPE_SETS:
            return self.learning_checks
        if scope == SCOPE_SRS:
            return self.srs_reviews
        return self.total


@dataclass(frozen=True)
class CombinedHeatmapDay:
    """One day cell carrying both learning checks and SRS reviews."""

    day: date
    learning_checks: int = 0
    srs_reviews: int = 0

    @property
    def total(self) -> int:
        return self.learning_checks + self.srs_reviews

    def count_for(self, scope: str) -> int:
        if scope == SCOPE_SETS:
            return self.learning_checks
        if scope == SCOPE_SRS:
            return self.srs_reviews
        return self.total

    def to_heatmap_day(self, scope: str) -> HeatmapDay:
        return HeatmapDay(day=self.day, count=self.count_for(scope))


@dataclass(frozen=True)
class GlobalLearningStats:
    """Aggregate main-learning statistics across all stored sets."""

    sets_count: int
    total_cards: int
    mastery: SetMasteryCounts
    accuracy: SetAccuracyStats
    total_sessions: int


@dataclass(frozen=True)
class CombinedActivityStats:
    """Unified payload powering the global ``/stats`` screen."""

    study_day: date
    scope: str
    current_streak: int
    longest_streak: int
    active_days_30d: int
    heatmap_days: tuple[CombinedHeatmapDay, ...]
    weekly_days: tuple[CombinedDailyPoint, ...]
    global_learning: GlobalLearningStats
    review_stats: ReviewProgressStats


def _safe_bool(value: object) -> bool:
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    return bool(value)


def _safe_non_negative_int(value: object) -> int:
    if value is None:
        return 0
    try:
        if pd.isna(value):
            return 0
        return max(int(value), 0)
    except (TypeError, ValueError):
        return 0


def classify_card_state(
    good_answer: object,
    good_answers_in_a_row: object,
    word_to_learn: object,
) -> str:
    """Classify one card into one of the five canonical learning states.

    - ``1/1/0`` -> ``Known``
    - ``1/0/0`` or ``1/1/1`` -> ``1 step left``
    - ``1/0/1`` -> ``Learning``
    - ``0/0/1`` -> ``Retry``
    - ``0/0/0`` (and any other fallback) -> ``To learn``
    """
    good = _safe_bool(good_answer)
    in_a_row = _safe_bool(good_answers_in_a_row)
    to_learn_flag = _safe_bool(word_to_learn)

    if good and in_a_row and not to_learn_flag:
        return STATE_KNOWN
    if (good and not in_a_row and not to_learn_flag) or (good and in_a_row and to_learn_flag):
        return STATE_ONE_STEP
    if good and not in_a_row and to_learn_flag:
        return STATE_LEARNING
    if not good and not in_a_row and to_learn_flag:
        return STATE_RETRY
    if not good and not in_a_row and not to_learn_flag:
        return STATE_TO_LEARN
    return STATE_RETRY if to_learn_flag else STATE_TO_LEARN


def count_mastery_from_frame(data: pd.DataFrame) -> SetMasteryCounts:
    """Count cards across the five learning states from a set DataFrame."""
    required = (
        StatsColumns.GOOD_ANSWER.value,
        StatsColumns.GOOD_ANSWERS_IN_A_ROW.value,
        StatsColumns.WORD_TO_LEARN.value,
    )
    if data.empty or not all(col in data.columns for col in required):
        return SetMasteryCounts(to_learn=len(data))

    counts = {state: 0 for state in LEARNING_STATE_ORDER}
    for good, in_a_row, to_learn_flag in zip(
        data[StatsColumns.GOOD_ANSWER.value],
        data[StatsColumns.GOOD_ANSWERS_IN_A_ROW.value],
        data[StatsColumns.WORD_TO_LEARN.value],
    ):
        state = classify_card_state(good, in_a_row, to_learn_flag)
        counts[state] += 1

    return SetMasteryCounts(
        known=counts[STATE_KNOWN],
        one_step_left=counts[STATE_ONE_STEP],
        learning=counts[STATE_LEARNING],
        retry=counts[STATE_RETRY],
        to_learn=counts[STATE_TO_LEARN],
    )


def _mastery_from_cards(cards: list[Card]) -> SetMasteryCounts:
    counts = {state: 0 for state in LEARNING_STATE_ORDER}
    for card in cards:
        state = classify_card_state(
            card.good_answer,
            card.good_answers_in_a_row,
            card.word_to_learn,
        )
        counts[state] += 1
    return SetMasteryCounts(
        known=counts[STATE_KNOWN],
        one_step_left=counts[STATE_ONE_STEP],
        learning=counts[STATE_LEARNING],
        retry=counts[STATE_RETRY],
        to_learn=counts[STATE_TO_LEARN],
    )


def _accuracy_from_cards(cards: list[Card]) -> SetAccuracyStats:
    total_checks = 0
    total_correct = 0
    total_mistakes = 0
    hard_cards = 0

    for card in cards:
        checks = _safe_non_negative_int(card.checks)
        raw_correct = _safe_non_negative_int(card.correct_answers)
        mistakes = max(checks - raw_correct, 0)
        effective_correct = max(checks - mistakes, 0)
        total_checks += checks
        total_correct += effective_correct
        total_mistakes += mistakes
        if mistakes >= 1:
            hard_cards += 1

    rate = (total_correct / total_checks) if total_checks > 0 else None
    return SetAccuracyStats(
        total_checks=total_checks,
        correct_answers=total_correct,
        mistakes=total_mistakes,
        hard_cards_count=hard_cards,
        accuracy_rate=rate,
    )


def get_set_mastery_counts(file_name: str) -> SetMasteryCounts:
    """Return 5-state mastery counts for ``file_name`` without loading a full session."""
    ensure_db()
    basename = os.path.basename(str(file_name))
    with _session() as session:
        learning_set = session.exec(
            select(LearningSet).where(LearningSet.source_file_name == basename)
        ).first()
        if learning_set is None:
            return SetMasteryCounts()
        cards = list(
            session.exec(select(Card).where(Card.set_id == learning_set.id)).all()
        )
        return _mastery_from_cards(cards)


def _local_date_for_dt(dt: datetime) -> date:
    if dt.tzinfo is not None:
        return dt.astimezone().date()
    return dt.date()


def get_set_learning_stats(
    file_name: str,
    *,
    max_sessions: int = 7,
    today: date | None = None,
) -> SetLearningStats | None:
    """Return mastery, accuracy, and recent-session stats for one learning set."""
    ensure_db()
    basename = os.path.basename(str(file_name))
    study_day = today if today is not None else local_review_day()

    with _session() as session:
        learning_set = session.exec(
            select(LearningSet).where(LearningSet.source_file_name == basename)
        ).first()
        if learning_set is None:
            return None

        cards = list(
            session.exec(select(Card).where(Card.set_id == learning_set.id)).all()
        )
        visits = list(
            session.exec(
                select(SetOpened)
                .where(SetOpened.set_id == learning_set.id)
                .order_by(SetOpened.opened_at)
            ).all()
        )
        title = learning_set.title
        kind = learning_set.kind
        mastery = _mastery_from_cards(cards)
        accuracy = _accuracy_from_cards(cards)
        graded_visits = [
            (
                v.opened_at,
                _safe_non_negative_int(v.checks),
                _safe_non_negative_int(v.correct_answers),
            )
            for v in visits
            if _safe_non_negative_int(v.checks) > 0
        ]

    tail = graded_visits[-max(1, int(max_sessions)) :] if graded_visits else []
    recent_points: list[SessionActivityPoint] = []
    for opened_at, checks, raw_correct in tail:
        mistakes = max(checks - raw_correct, 0)
        correct = max(checks - mistakes, 0)
        visit_day = _local_date_for_dt(opened_at)
        is_today = visit_day == study_day
        label = "Today" if is_today else visit_day.strftime("%b %d")
        recent_points.append(
            SessionActivityPoint(
                opened_at=opened_at,
                label=label,
                checks=checks,
                correct_answers=correct,
                mistakes=mistakes,
                is_today=is_today,
            )
        )

    return SetLearningStats(
        file_name=basename,
        title=title,
        kind=kind,
        mastery=mastery,
        accuracy=accuracy,
        sessions_count=len(graded_visits),
        recent_sessions=tuple(recent_points),
    )


def get_combined_activity_stats(
    *,
    scope: str = SCOPE_ALL,
    today: date | None = None,
    heatmap_weeks: int = 36,
    weekly_days: int = 7,
) -> CombinedActivityStats:
    """Return combined Learning + SRS consistency, 7-day breakdown, and global mastery.

    Daily main-learning counts read exact per-check ``PracticeLog`` rows and
    gracefully fall back to historical ``SetOpened`` visits strictly prior to
    the earliest ``PracticeLog`` day so pre-existing users keep their history.
    """
    ensure_db()
    resolved_scope = scope if scope in VALID_SCOPES else SCOPE_ALL
    study_day = today if today is not None else local_review_day()
    weeks_span = max(1, int(heatmap_weeks))
    days_span = max(1, int(weekly_days))

    review_stats = get_review_progress_stats(
        today=study_day,
        heatmap_weeks=weeks_span,
    )

    learning_checks_by_day: dict[date, int] = {}
    learning_correct_by_day: dict[date, int] = {}
    earliest_log_day: date | None = None
    srs_cards_by_day: dict[date, set[str]] = {}

    with _session() as session:
        sets = [
            s for s in session.exec(select(LearningSet)).all() if s.source_file_name
        ]
        set_ids = {s.id for s in sets}
        cards = [
            c for c in session.exec(select(Card)).all() if c.set_id in set_ids
        ]
        practice_logs = list(session.exec(select(PracticeLog)).all())
        visits = [
            v for v in session.exec(select(SetOpened)).all() if v.set_id in set_ids
        ]
        review_logs = list(session.exec(select(ReviewLog)).all())

        for row in practice_logs:
            day = _parse_iso_date(row.practiced_date)
            if day is None or day > study_day:
                continue
            if earliest_log_day is None or day < earliest_log_day:
                earliest_log_day = day
            learning_checks_by_day[day] = learning_checks_by_day.get(day, 0) + 1
            if row.correct:
                learning_correct_by_day[day] = learning_correct_by_day.get(day, 0) + 1

        # Fallback to historical SetOpened visits before PracticeLog existed.
        graded_sessions = 0
        for visit in visits:
            checks = _safe_non_negative_int(visit.checks)
            if checks <= 0:
                continue
            graded_sessions += 1
            day = _local_date_for_dt(visit.opened_at)
            if day > study_day:
                continue
            if earliest_log_day is not None and day >= earliest_log_day:
                continue
            raw_correct = _safe_non_negative_int(visit.correct_answers)
            mistakes = max(checks - raw_correct, 0)
            correct = max(checks - mistakes, 0)
            learning_checks_by_day[day] = learning_checks_by_day.get(day, 0) + checks
            learning_correct_by_day[day] = learning_correct_by_day.get(day, 0) + correct

        for row in review_logs:
            day = _parse_iso_date(row.reviewed_date)
            if day is None or day > study_day:
                continue
            srs_cards_by_day.setdefault(day, set()).add(row.card_id)

        global_learning = GlobalLearningStats(
            sets_count=len(sets),
            total_cards=len(cards),
            mastery=_mastery_from_cards(cards),
            accuracy=_accuracy_from_cards(cards),
            total_sessions=graded_sessions,
        )

    srs_counts_by_day = {day: len(card_ids) for day, card_ids in srs_cards_by_day.items()}

    all_days = set(learning_checks_by_day) | set(srs_counts_by_day)
    if resolved_scope == SCOPE_SETS:
        active_dates = {d for d, count in learning_checks_by_day.items() if count > 0}
    elif resolved_scope == SCOPE_SRS:
        active_dates = {d for d, count in srs_counts_by_day.items() if count > 0}
    else:
        active_dates = {
            d
            for d in all_days
            if learning_checks_by_day.get(d, 0) + srs_counts_by_day.get(d, 0) > 0
        }

    current_streak, longest_streak = _compute_streaks(active_dates, study_day)
    window_30_start = study_day - timedelta(days=29)
    active_days_30d = sum(1 for d in active_dates if window_30_start <= d <= study_day)

    current_week_monday = study_day - timedelta(days=study_day.weekday())
    grid_start = current_week_monday - timedelta(weeks=weeks_span - 1)
    total_grid_days = (study_day - grid_start).days + 1
    heatmap_days = tuple(
        CombinedHeatmapDay(
            day=grid_start + timedelta(days=i),
            learning_checks=learning_checks_by_day.get(grid_start + timedelta(days=i), 0),
            srs_reviews=srs_counts_by_day.get(grid_start + timedelta(days=i), 0),
        )
        for i in range(total_grid_days)
    )

    weekly_points = tuple(
        CombinedDailyPoint(
            day=study_day - timedelta(days=(days_span - 1 - idx)),
            is_today=(idx == days_span - 1),
            learning_checks=learning_checks_by_day.get(
                study_day - timedelta(days=(days_span - 1 - idx)), 0
            ),
            learning_correct=learning_correct_by_day.get(
                study_day - timedelta(days=(days_span - 1 - idx)), 0
            ),
            srs_reviews=srs_counts_by_day.get(
                study_day - timedelta(days=(days_span - 1 - idx)), 0
            ),
        )
        for idx in range(days_span)
    )

    return CombinedActivityStats(
        study_day=study_day,
        scope=resolved_scope,
        current_streak=current_streak,
        longest_streak=longest_streak,
        active_days_30d=active_days_30d,
        heatmap_days=heatmap_days,
        weekly_days=weekly_points,
        global_learning=global_learning,
        review_stats=review_stats,
    )
