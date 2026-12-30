"""Tests for 5-state classification, PracticeLog persistence, and combined Learning + SRS stats."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pandas as pd
from sqlmodel import select

from learning_app.data.app_data import (
    AppData,
    add_new_file,
    record_set_use,
    save_set,
    set_default_progress,
)
from learning_app.data.constants import CHECKS_COLUMN, StatsColumns, WordDefinitions
from learning_app.data.learning_stats_service import (
    SCOPE_ALL,
    SCOPE_SETS,
    SCOPE_SRS,
    STATE_KNOWN,
    STATE_LEARNING,
    STATE_ONE_STEP,
    STATE_RETRY,
    STATE_TO_LEARN,
    classify_card_state,
    count_mastery_from_frame,
    get_combined_activity_stats,
    get_set_learning_stats,
    get_set_mastery_counts,
)
from learning_app.data.models import LearningSet, PracticeLog, ReviewLog, SetOpened
from learning_app.data.repository import _session, cards_for
from learning_app.data.srs import ReviewRating


def _definitions_frame(rows: list[dict[str, object]]) -> pd.DataFrame:
    normalized = []
    for item in rows:
        normalized.append(
            {
                WordDefinitions.DEFINITION.value: item["definition"],
                WordDefinitions.WORD.value: item["word"],
                StatsColumns.CORRECT_ANSWERS.value: item.get("correct", 0),
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: item.get("in_a_row", False),
                StatsColumns.GOOD_ANSWER.value: item.get("good", False),
                StatsColumns.WORD_TO_LEARN.value: item.get("to_learn", False),
                CHECKS_COLUMN: item.get("checks", 0),
            }
        )
    return pd.DataFrame(normalized)


def test_classify_card_state_maps_all_five_canonical_triples():
    assert classify_card_state(True, True, False) == STATE_KNOWN
    assert classify_card_state(True, False, False) == STATE_ONE_STEP
    assert classify_card_state(True, True, True) == STATE_ONE_STEP
    assert classify_card_state(True, False, True) == STATE_LEARNING
    assert classify_card_state(False, False, True) == STATE_RETRY
    assert classify_card_state(False, False, False) == STATE_TO_LEARN


def test_count_mastery_from_frame_and_get_set_mastery_counts():
    file_name = "FiveStates_definitions.csv"
    df = _definitions_frame(
        [
            {"definition": "d1", "word": "known", "good": True, "in_a_row": True, "to_learn": False, "checks": 2, "correct": 2},
            {"definition": "d2", "word": "one_clean", "good": True, "in_a_row": False, "to_learn": False, "checks": 1, "correct": 1},
            {"definition": "d3", "word": "one_hard", "good": True, "in_a_row": True, "to_learn": True, "checks": 3, "correct": 2},
            {"definition": "d4", "word": "learning", "good": True, "in_a_row": False, "to_learn": True, "checks": 2, "correct": 1},
            {"definition": "d5", "word": "retry", "good": False, "in_a_row": False, "to_learn": True, "checks": 2, "correct": 0},
            {"definition": "d6", "word": "unseen", "good": False, "in_a_row": False, "to_learn": False, "checks": 0, "correct": 0},
        ]
    )
    save_set(df, file_name)
    add_new_file(file_name, "Five States")

    from_df = count_mastery_from_frame(df)
    from_db = get_set_mastery_counts(file_name)

    for counts in (from_df, from_db):
        assert counts.known == 1
        assert counts.one_step_left == 2
        assert counts.learning == 1
        assert counts.retry == 1
        assert counts.to_learn == 1
        assert counts.total == 6
        assert counts.in_progress == 4


def test_practice_log_records_answers_and_survives_progress_reset():
    file_name = "LogPractice_definitions.csv"
    save_set(
        _definitions_frame(
            [
                {"definition": "d1", "word": "alpha"},
                {"definition": "d2", "word": "beta"},
            ]
        ),
        file_name,
    )
    add_new_file(file_name, "Log Practice")
    record_set_use(file_name)

    session_data = AppData(file_name)
    session_data.current_word_index = 0
    session_data.current_word_row = session_data.words.loc[0]
    session_data.good_answer_at_current_row()

    session_data.current_word_index = 1
    session_data.current_word_row = session_data.words.loc[1]
    session_data.bad_answer_at_current_row()

    with _session() as session:
        logs = list(session.exec(select(PracticeLog)).all())
        assert len(logs) == 2
        assert sorted(bool(row.correct) for row in logs) == [False, True]

    # Resetting card progress keeps PracticeLog and SetOpened intact.
    set_default_progress(file_name)
    with _session() as session:
        logs_after = list(session.exec(select(PracticeLog)).all())
        assert len(logs_after) == 2


def test_get_set_learning_stats_returns_accuracy_and_recent_sessions():
    file_name = "SetStats_definitions.csv"
    save_set(
        _definitions_frame(
            [
                {"definition": "d1", "word": "w1", "good": True, "in_a_row": True, "to_learn": False, "checks": 3, "correct": 3},
                {"definition": "d2", "word": "w2", "good": False, "in_a_row": False, "to_learn": True, "checks": 4, "correct": 1},
            ]
        ),
        file_name,
    )
    add_new_file(file_name, "Set Stats")

    today = date(2026, 12, 30)
    with _session() as session:
        lset = session.exec(
            select(LearningSet).where(LearningSet.source_file_name == file_name)
        ).one()
        # 0-check visit should be excluded from graded sessions
        session.add(SetOpened(set_id=lset.id, opened_at=datetime(2026, 12, 25, 10, 0, tzinfo=UTC), checks=0, correct_answers=0))
        session.add(SetOpened(set_id=lset.id, opened_at=datetime(2026, 12, 28, 10, 0, tzinfo=UTC), checks=4, correct_answers=2))
        session.add(SetOpened(set_id=lset.id, opened_at=datetime(2026, 12, 30, 10, 0, tzinfo=UTC), checks=3, correct_answers=3))

    stats = get_set_learning_stats(file_name, today=today)
    assert stats is not None
    assert stats.title == "Set Stats"
    assert stats.mastery.known == 1
    assert stats.mastery.retry == 1
    assert stats.accuracy.total_checks == 7
    assert stats.accuracy.correct_answers == 4
    assert stats.accuracy.mistakes == 3
    assert stats.accuracy.hard_cards_count == 1
    assert stats.sessions_count == 2
    assert len(stats.recent_sessions) == 2
    assert stats.recent_sessions[-1].is_today is True
    assert stats.recent_sessions[-1].correct_answers == 3
    assert stats.recent_sessions[-1].mistakes == 0

    assert get_set_learning_stats("missing_definitions.csv") is None


def test_combined_activity_stats_merges_practice_log_historical_visits_and_srs():
    file_name = "Combined_definitions.csv"
    save_set(
        _definitions_frame(
            [
                {"definition": "d1", "word": "w1", "good": True, "in_a_row": True, "to_learn": False, "checks": 5, "correct": 4},
                {"definition": "d2", "word": "w2", "good": True, "in_a_row": False, "to_learn": False, "checks": 1, "correct": 1},
            ]
        ),
        file_name,
    )
    add_new_file(file_name, "Combined")
    cards = cards_for(file_name)
    today = date(2026, 12, 30)

    with _session() as session:
        lset = session.exec(
            select(LearningSet).where(LearningSet.source_file_name == file_name)
        ).one()
        # Day -2: historical SetOpened only (before earliest PracticeLog at Day -1)
        session.add(
            SetOpened(
                set_id=lset.id,
                opened_at=datetime(2026, 12, 28, 12, 0, tzinfo=UTC),
                checks=5,
                correct_answers=4,
            )
        )
        # Day -1: PracticeLog only (no SRS review) -> breaks SRS streak but keeps combined streak!
        session.add(
            PracticeLog(
                card_id=cards[0].id,
                set_id=lset.id,
                correct=True,
                practiced_date=(today - timedelta(days=1)).isoformat(),
                practiced_at=datetime(2026, 12, 29, 12, 0, tzinfo=UTC),
            )
        )
        # Day 0 (Today): SRS review only (no PracticeLog today)
        session.add(
            ReviewLog(
                card_id=cards[0].id,
                rating=int(ReviewRating.GOOD),
                reviewed_date=today.isoformat(),
                reviewed_at=datetime(2026, 12, 30, 12, 0, tzinfo=UTC),
                is_new_enrollment=False,
                interval_before=1,
                interval_after=6,
            )
        )

    all_stats = get_combined_activity_stats(scope=SCOPE_ALL, today=today, heatmap_weeks=12)
    sets_stats = get_combined_activity_stats(scope=SCOPE_SETS, today=today, heatmap_weeks=12)
    srs_stats = get_combined_activity_stats(scope=SCOPE_SRS, today=today, heatmap_weeks=12)

    # Combined covers Day -2 (SetOpened), Day -1 (PracticeLog), Day 0 (SRS) -> 3d streak!
    assert all_stats.current_streak == 3
    assert all_stats.active_days_30d == 3
    # Learning-only covers Day -2 and Day -1 -> streak stays alive at 2 (yesterday counts for current streak)
    assert sets_stats.current_streak == 2
    assert sets_stats.active_days_30d == 2
    # SRS-only covers Day 0 only -> 1d streak
    assert srs_stats.current_streak == 1
    assert srs_stats.active_days_30d == 1

    # 7-day breakdown includes historical SetOpened at Day -2, PracticeLog at Day -1, SRS at Day 0
    by_day = {pt.day: pt for pt in all_stats.weekly_days}
    assert by_day[today - timedelta(days=2)].learning_checks == 5
    assert by_day[today - timedelta(days=1)].learning_checks == 1
    assert by_day[today].srs_reviews == 1
