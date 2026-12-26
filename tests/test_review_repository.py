"""Repository and service tests for daily SRS flashcard reviews."""

from datetime import date, timedelta
from types import SimpleNamespace

import pandas as pd
from sqlmodel import Session, select

from learning_app.data.app_data import (
    AppData,
    add_new_file,
    create_empty_set,
    delate_set,
    load_set,
    save_set,
    set_default_progress,
)
from learning_app.data.constants import (
    CARD_ID_COLUMN,
    CHECKS_COLUMN,
    EXAMPLE_SENTENCE_COLUMN,
    StatsColumns,
    WordDefinitions,
)
from learning_app.data.models import Card, CardReview, LearningSet, ReviewLog
from learning_app.data.repository import get_engine, init_db, reset_storage
from learning_app.data.review_service import (
    EXTRA_DUE_BATCH_SIZE,
    EXTRA_NEW_BATCH_SIZE,
    build_review_queue,
    get_learning_set_include_in_reviews,
    get_review_dashboard_summary,
    get_review_progress_stats,
    list_review_cards,
    list_sets_review_status,
    record_review_grade,
    set_card_review_excluded,
    set_learning_set_include_in_reviews,
    undo_review_grade,
)
from learning_app.data.srs import ReviewRating, local_review_day


def _definition_row(word: str, definition: str, *, known: bool = False, example: str = "") -> dict:
    return {
        WordDefinitions.DEFINITION.value: definition,
        WordDefinitions.WORD.value: word,
        EXAMPLE_SENTENCE_COLUMN: example,
        StatsColumns.CORRECT_ANSWERS.value: 2 if known else 0,
        StatsColumns.GOOD_ANSWER.value: known,
        StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: known,
        StatsColumns.WORD_TO_LEARN.value: False,
        CHECKS_COLUMN: 2 if known else 0,
    }


def _create_definitions_set(file_name: str, title: str, rows: list[dict]) -> pd.DataFrame:
    df = create_empty_set("definitions")
    if rows:
        df = pd.DataFrame(rows)
    save_set(df, file_name)
    add_new_file(file_name, title, "")
    return load_set(file_name)


def test_reaching_known_in_learn_enrolls_card_due_tomorrow():
    file_name = "Enroll_definitions.csv"
    _create_definitions_set(
        file_name,
        "Enroll",
        [_definition_row("apple", "a fruit", known=False)],
    )

    app_data = AppData(file_name)
    app_data.draw_index_group()
    app_data.draw_new_row()
    # First correct answer -> 1/0/0 (not Known yet)
    app_data.good_answer_at_current_row()

    with Session(get_engine()) as session:
        assert session.exec(select(CardReview)).all() == []

    # Second correct answer -> 1/1/0 (Known) -> auto-enrolled due tomorrow
    app_data.good_answer_at_current_row()
    tomorrow = (local_review_day() + timedelta(days=1)).isoformat()

    with Session(get_engine()) as session:
        reviews = session.exec(select(CardReview)).all()
        assert len(reviews) == 1
        assert reviews[0].due_date == tomorrow
        assert reviews[0].excluded is False


def test_daily_new_and_total_caps_and_review_more():
    today = date(2026, 12, 16)
    file_name = "Caps_definitions.csv"
    rows = [_definition_row(f"word{i}", f"def{i}", known=True) for i in range(6)]
    _create_definitions_set(file_name, "Caps", rows)

    summary = get_review_dashboard_summary(
        today=today,
        daily_new_limit=2,
        daily_review_limit=4,
    )
    assert summary.new_known_available == 6
    assert summary.today_queue_count == 2
    assert summary.extra_available_count == 4

    queue = build_review_queue(
        today=today,
        daily_new_limit=2,
        daily_review_limit=4,
    )
    assert len(queue) == 2
    assert all(item.is_new_enrollment for item in queue)

    for item in queue:
        record_review_grade(
            item.card_id,
            ReviewRating.GOOD,
            today=today,
            is_new_enrollment=item.is_new_enrollment,
        )

    after_cap = get_review_dashboard_summary(
        today=today,
        daily_new_limit=2,
        daily_review_limit=4,
    )
    assert after_cap.reviewed_today == 2
    assert after_cap.new_enrolled_today == 2
    assert after_cap.today_queue_count == 0
    assert after_cap.extra_available_count == 4
    assert after_cap.extra_due_available == 0
    assert after_cap.extra_new_available == 4
    assert after_cap.due_tomorrow_total == 2
    assert after_cap.daily_review_limit == 4
    assert after_cap.daily_new_limit == 2

    extra_new_queue = build_review_queue(
        today=today,
        daily_new_limit=2,
        daily_review_limit=4,
        extra_mode="new",
    )
    assert len(extra_new_queue) == 2
    assert all(item.is_new_enrollment and item.is_first_review for item in extra_new_queue)

    extra_due_queue = build_review_queue(
        today=today,
        daily_new_limit=2,
        daily_review_limit=4,
        extra_mode="due",
    )
    assert extra_due_queue == []


def test_split_extra_due_and_new_batches_and_tomorrow_forecast():
    today = date(2026, 12, 16)
    yesterday = today - timedelta(days=1)
    file_name = "SplitExtra_definitions.csv"
    # 20 due cards + 15 new Known cards
    rows = [_definition_row(f"word{i}", f"def{i}", known=True) for i in range(35)]
    frame = _create_definitions_set(file_name, "SplitExtra", rows)

    for i in range(20):
        card_id = str(frame.loc[i, CARD_ID_COLUMN])
        record_review_grade(card_id, ReviewRating.GOOD, today=yesterday, is_new_enrollment=True)

    # Set daily review limit to 50 and daily new limit to 15, then review 5 due cards
    for i in range(5):
        card_id = str(frame.loc[i, CARD_ID_COLUMN])
        # Graded GOOD on reps==1 -> 6d interval (not due tomorrow)
        record_review_grade(card_id, ReviewRating.GOOD, today=today, is_new_enrollment=False)

    # With a 5-card daily review cap already met, 15 due + 15 new remain waiting
    summary = get_review_dashboard_summary(
        today=today,
        daily_new_limit=15,
        daily_review_limit=5,
    )
    assert summary.today_queue_count == 0
    assert summary.extra_due_available == 15
    assert summary.extra_new_available == 15
    assert summary.extra_available_count == 30
    # Remaining 15 unreviewed due cards carry into tomorrow's forecast
    assert summary.due_tomorrow_total == 15

    # Default caps (50 review / 15 new) still limit extra batches to smaller chunks (15 due / 10 new)
    extra_due = build_review_queue(
        today=today,
        daily_new_limit=15,
        daily_review_limit=50,
        extra_mode="due",
    )
    assert len(extra_due) == min(15, EXTRA_DUE_BATCH_SIZE)
    assert all(item.has_existing_review and not item.is_first_review for item in extra_due)

    extra_new = build_review_queue(
        today=today,
        daily_new_limit=15,
        daily_review_limit=50,
        extra_mode="new",
    )
    assert len(extra_new) == EXTRA_NEW_BATCH_SIZE
    assert all(item.is_new_enrollment and item.is_first_review for item in extra_new)


def test_auto_enrolled_known_card_is_marked_first_review_until_graded():
    file_name = "FirstReview_definitions.csv"
    _create_definitions_set(
        file_name,
        "FirstReview",
        [_definition_row("compass", "shows direction", known=False)],
    )
    app_data = AppData(file_name)
    app_data.draw_index_group()
    app_data.draw_new_row()
    app_data.good_answer_at_current_row()
    app_data.good_answer_at_current_row()

    tomorrow = local_review_day() + timedelta(days=1)
    queue = build_review_queue(today=tomorrow)
    assert len(queue) == 1
    assert queue[0].has_existing_review is True
    assert queue[0].is_first_review is True


def test_again_rating_keeps_known_flags_intact_and_undo_reverts_db():
    today = date(2026, 12, 16)
    file_name = "Again_definitions.csv"
    frame = _create_definitions_set(
        file_name,
        "Again",
        [_definition_row("bridge", "crosses a river", known=True)],
    )
    card_id = str(frame.loc[0, CARD_ID_COLUMN])

    token, next_state, requeue = record_review_grade(
        card_id,
        ReviewRating.AGAIN,
        today=today,
        is_new_enrollment=True,
    )
    assert requeue is True
    assert next_state.lapses == 1

    # Card learning stats stay Known (1/1/0) — learning and retention stay separated
    with Session(get_engine()) as session:
        card = session.get(Card, card_id)
        assert card is not None
        assert card.good_answer is True
        assert card.good_answers_in_a_row is True
        assert card.word_to_learn is False
        assert session.get(CardReview, card_id) is not None
        assert len(session.exec(select(ReviewLog)).all()) == 1

    undo_review_grade(token)
    with Session(get_engine()) as session:
        assert session.get(CardReview, card_id) is None
        assert session.exec(select(ReviewLog)).all() == []


def test_reset_default_progress_preserves_existing_card_reviews():
    today = date(2026, 12, 16)
    file_name = "KeepSrs_definitions.csv"
    frame = _create_definitions_set(
        file_name,
        "KeepSrs",
        [_definition_row("harbor", "sheltered water", known=True)],
    )
    card_id = str(frame.loc[0, CARD_ID_COLUMN])
    record_review_grade(card_id, ReviewRating.EASY, today=today, is_new_enrollment=True)

    # Resetting set learning progress to 0/0/0 must NOT wipe CardReview
    set_default_progress(file_name)

    with Session(get_engine()) as session:
        card = session.get(Card, card_id)
        review = session.get(CardReview, card_id)
        assert card is not None
        assert card.good_answer is False
        assert card.correct_answers == 0
        assert review is not None
        assert review.interval_days == 4
        assert review.excluded is False


def test_edit_set_menu_preserves_card_id_and_card_review_on_content_edit():
    from learning_app.ui.screens.edit_set_menu import EditSetMenu

    today = date(2026, 12, 16)
    file_name = "EditKeep_definitions.csv"
    frame = _create_definitions_set(
        file_name,
        "EditKeep",
        [_definition_row("appel", "a round fruit", known=True)],
    )
    original_card_id = str(frame.loc[0, CARD_ID_COLUMN])
    record_review_grade(original_card_id, ReviewRating.GOOD, today=today, is_new_enrollment=True)

    menu = EditSetMenu(file_name)
    # Fix typo on the first edit card
    card_control = menu.lv.controls[0]
    card_control.dict_word_fields[WordDefinitions.WORD.value].value = "apple"
    card_control.edited = True

    dialogs = []
    fake_page = SimpleNamespace(
        show_dialog=dialogs.append,
        update=lambda: None,
    )
    menu.on_save_click(SimpleNamespace(page=fake_page))

    reloaded = load_set(file_name)
    assert len(reloaded) == 1
    assert reloaded.loc[0, WordDefinitions.WORD.value] == "apple"
    assert str(reloaded.loc[0, CARD_ID_COLUMN]) == original_card_id
    # Learning stats still reset to 0/0/0, while CardReview survives on the same card_id
    assert bool(reloaded.loc[0, StatsColumns.GOOD_ANSWER.value]) is False

    with Session(get_engine()) as session:
        card = session.get(Card, original_card_id)
        review = session.get(CardReview, original_card_id)
        assert card is not None
        assert card.streak == 0
        assert card.last_checked_step == 0
        assert card.last_checked_at is None
        assert review is not None
        assert review.interval_days == 1


def test_manual_exclusion_prevents_reenrollment_and_supports_restore():
    today = date(2026, 12, 16)
    file_name = "ExcludeCard_definitions.csv"
    frame = _create_definitions_set(
        file_name,
        "ExcludeCard",
        [_definition_row("lantern", "portable light", known=True)],
    )
    card_id = str(frame.loc[0, CARD_ID_COLUMN])

    # Remove unenrolled Known card from reviews
    set_card_review_excluded(card_id, True, today=today)
    assert build_review_queue(today=today) == []
    assert [c.card_id for c in list_review_cards(status="excluded", today=today)] == [card_id]
    assert list_review_cards(status="active", today=today) == []

    # Re-answering in learn must not undo manual exclusion
    app_data = AppData(file_name)
    app_data.current_word_index = 0
    app_data.current_word_row = app_data.words.loc[0]
    app_data.good_answer_at_current_row()
    assert build_review_queue(today=today) == []

    # Restoring puts it back into active/due queue
    set_card_review_excluded(card_id, False, today=today)
    assert [item.card_id for item in build_review_queue(today=today)] == [card_id]


def test_set_include_in_reviews_filter_and_cascade_delete():
    today = date(2026, 12, 16)
    included_file = "Included_definitions.csv"
    excluded_file = "Excluded_definitions.csv"
    _create_definitions_set(included_file, "Included", [_definition_row("sun", "star", known=True)])
    excl_frame = _create_definitions_set(
        excluded_file,
        "Excluded",
        [_definition_row("moon", "satellite", known=True)],
    )
    excl_card_id = str(excl_frame.loc[0, CARD_ID_COLUMN])
    record_review_grade(excl_card_id, ReviewRating.GOOD, today=today, is_new_enrollment=True)

    assert get_learning_set_include_in_reviews(excluded_file) is True
    set_learning_set_include_in_reviews(excluded_file, False)
    assert get_learning_set_include_in_reviews(excluded_file) is False

    statuses = {s.file_name: s for s in list_sets_review_status(today=today)}
    assert statuses[included_file].include_in_reviews is True
    assert statuses[excluded_file].include_in_reviews is False

    queue = build_review_queue(today=today + timedelta(days=2))
    assert {item.set_file_name for item in queue} == {included_file}

    # Deleting the set cascades to CardReview and ReviewLog
    delate_set(excluded_file)
    with Session(get_engine()) as session:
        assert session.get(CardReview, excl_card_id) is None
        logs = session.exec(select(ReviewLog).where(ReviewLog.card_id == excl_card_id)).all()
        assert logs == []


def test_migration_adds_include_in_reviews_to_legacy_db():
    init_db()
    engine = get_engine()
    # Simulate a legacy database lacking include_in_reviews on learning_set
    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        conn.exec_driver_sql(
            """
            CREATE TABLE learning_set_old (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                title TEXT NOT NULL,
                subtitle TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                last_used TEXT,
                use_count INTEGER NOT NULL DEFAULT 0,
                source_file_name TEXT UNIQUE,
                tts_language TEXT,
                tts_auto_speak BOOLEAN,
                speakers_word_formations BOOLEAN,
                speakers_word BOOLEAN,
                speakers_definition BOOLEAN,
                speakers_example BOOLEAN,
                retry_until_correct BOOLEAN,
                queue_size INTEGER,
                example_mode TEXT
            )
            """
        )
        conn.exec_driver_sql(
            """
            INSERT INTO learning_set_old (id, kind, title, subtitle, created_at, source_file_name)
            VALUES ('legacy-1', 'definitions', 'Legacy', '', '2026-01-01T00:00:00', 'Legacy_definitions.csv')
            """
        )
        conn.exec_driver_sql("DROP TABLE learning_set")
        conn.exec_driver_sql("ALTER TABLE learning_set_old RENAME TO learning_set")
        conn.exec_driver_sql("PRAGMA foreign_keys=ON")

    reset_storage()
    init_db()
    with Session(get_engine()) as session:
        row = session.get(LearningSet, "legacy-1")
        assert row is not None
        assert row.include_in_reviews is True


def test_review_progress_stats_weekly_bars_ratings_vs_type_and_tomorrow():
    today = date(2026, 12, 18)
    day_minus_2 = today - timedelta(days=2)
    day_minus_1 = today - timedelta(days=1)

    rows = [_definition_row(f"word{i}", f"def{i}", known=True) for i in range(4)]
    frame = _create_definitions_set("Progress_definitions.csv", "Progress", rows)
    c0, c1, c2, _c3 = [str(frame.loc[i, CARD_ID_COLUMN]) for i in range(4)]

    # 2 days ago: c0 new -> GOOD (1d interval -> due yesterday)
    record_review_grade(c0, ReviewRating.GOOD, today=day_minus_2, is_new_enrollment=True)
    # Yesterday: c0 reviewed -> GOOD (6d interval -> due in 5d); c1 new -> GOOD (1d -> due today)
    record_review_grade(c0, ReviewRating.GOOD, today=day_minus_1, is_new_enrollment=False)
    record_review_grade(c1, ReviewRating.GOOD, today=day_minus_1, is_new_enrollment=True)
    # Today: c1 reviewed -> AGAIN then HARD (2 ratings, 1 unique review card -> due tomorrow)
    record_review_grade(c1, ReviewRating.AGAIN, today=today, is_new_enrollment=False)
    record_review_grade(c1, ReviewRating.HARD, today=today, is_new_enrollment=False)
    # Today: c2 new -> AGAIN then EASY (2 ratings, 1 unique new card -> due tomorrow/4d)
    record_review_grade(c2, ReviewRating.AGAIN, today=today, is_new_enrollment=True)
    record_review_grade(c2, ReviewRating.EASY, today=today, is_new_enrollment=False)
    # c3 stays unenrolled Known (counts as new maturity, not due tomorrow)

    stats = get_review_progress_stats(today=today, daily_review_limit=20)
    assert len(stats.weekly_bars) == 7  # 5 past + Today + Tomorrow
    by_day = {pt.day: pt for pt in stats.weekly_bars}

    assert by_day[today].is_today is True
    assert by_day[today].again_count == 2
    assert by_day[today].hard_count == 1
    assert by_day[today].easy_count == 1
    assert by_day[today].ratings_total == 4
    # Unique cards today: c2 is new, c1 is review
    assert by_day[today].new_cards == 1
    assert by_day[today].review_cards == 1
    assert by_day[today].cards_total == 2

    assert by_day[day_minus_1].new_cards == 1
    assert by_day[day_minus_1].review_cards == 1
    assert by_day[day_minus_1].good_count == 2

    tomorrow_bar = stats.weekly_bars[-1]
    assert tomorrow_bar.is_tomorrow is True
    assert tomorrow_bar.day == today + timedelta(days=1)
    # c1 has 1d interval -> due tomorrow; c2 got AGAIN (reps=0) then EASY (4d); c0 due in 5d
    assert tomorrow_bar.due_forecast == 1

    # Streak covers day_minus_2, day_minus_1, today
    assert stats.current_streak == 3
    assert stats.longest_streak == 3
    assert stats.active_days_30d == 3

    # Retention over 30d: 7 total logs (2 AGAIN, 1 HARD, 3 GOOD, 1 EASY) -> 5/7
    assert stats.retention_30d.total_reviews == 7
    assert stats.retention_30d.again_count == 2
    assert stats.retention_30d.retention_rate == 5 / 7


def test_review_progress_stats_streaks_maturity_and_14_day_forecast():
    today = date(2026, 12, 18)
    included = _create_definitions_set(
        "MatInc_definitions.csv",
        "MatInc",
        [_definition_row(f"inc{i}", f"def{i}", known=True) for i in range(5)],
    )
    excluded_set = _create_definitions_set(
        "MatExc_definitions.csv",
        "MatExc",
        [_definition_row("exc0", "def0", known=True)],
    )
    set_learning_set_include_in_reviews("MatExc_definitions.csv", False)

    _c_new, c_young, c_mature, c_overdue, c_removed = [
        str(included.loc[i, CARD_ID_COLUMN]) for i in range(5)
    ]
    c_exc_set = str(excluded_set.loc[0, CARD_ID_COLUMN])

    # Remove c_removed manually
    set_card_review_excluded(c_removed, True, today=today)

    # Create a historical 4-day streak (days -10..-7) and a 2-day streak ending yesterday (-2, -1)
    # No review today -> current_streak should still be 2 (yesterday keeps streak alive)
    for offset in (10, 9, 8, 7):
        record_review_grade(
            c_mature,
            ReviewRating.EASY,
            today=today - timedelta(days=offset),
            is_new_enrollment=(offset == 10),
        )
    record_review_grade(c_young, ReviewRating.GOOD, today=today - timedelta(days=2), is_new_enrollment=True)
    record_review_grade(c_young, ReviewRating.GOOD, today=today - timedelta(days=1), is_new_enrollment=False)
    record_review_grade(c_overdue, ReviewRating.GOOD, today=today - timedelta(days=5), is_new_enrollment=True)
    record_review_grade(c_exc_set, ReviewRating.GOOD, today=today - timedelta(days=1), is_new_enrollment=True)

    # Force exact intervals/due dates to verify maturity buckets and 14-day forecast deterministically
    with Session(get_engine()) as session:
        rev_mature = session.get(CardReview, c_mature)
        rev_mature.interval_days = 25
        rev_mature.due_date = (today + timedelta(days=10)).isoformat()

        rev_young = session.get(CardReview, c_young)
        rev_young.interval_days = 6
        rev_young.due_date = (today + timedelta(days=5)).isoformat()

        rev_overdue = session.get(CardReview, c_overdue)
        rev_overdue.interval_days = 1
        rev_overdue.due_date = (today - timedelta(days=4)).isoformat()

        session.add(rev_mature)
        session.add(rev_young)
        session.add(rev_overdue)
        session.commit()

    stats = get_review_progress_stats(today=today, daily_review_limit=15)

    # Yesterday was active, today is not yet active -> current streak = 2, longest = 4
    assert stats.current_streak == 2
    assert stats.longest_streak == 4
    # Active dates: -10,-9,-8,-7,-5,-2,-1 -> 7 active days in last 30d
    assert stats.active_days_30d == 7

    # Maturity excludes c_removed and c_exc_set: c_new (new), c_young + c_overdue (young), c_mature (mature)
    assert stats.maturity.new_count == 1
    assert stats.maturity.young_count == 2
    assert stats.maturity.mature_count == 1
    assert stats.maturity.total_active == 4

    # 14-day forecast: day +1 carries overdue c_overdue (1), day +5 has c_young (1), day +10 has c_mature (1)
    assert len(stats.forecast_days) == 14
    by_forecast_day = {item.day: item.due_count for item in stats.forecast_days}
    assert by_forecast_day[today + timedelta(days=1)] == 1
    assert by_forecast_day[today + timedelta(days=5)] == 1
    assert by_forecast_day[today + timedelta(days=10)] == 1
    assert sum(item.due_count for item in stats.forecast_days) == 3

    # Heatmap starts on a Monday and ends on today
    assert stats.heatmap_days[0].day.weekday() == 0
    assert stats.heatmap_days[-1].day == today

    # Empty state returns None retention and 0 streaks
    stats_empty = get_review_progress_stats(today=date(2025, 1, 1))
    assert stats_empty.current_streak == 0
    assert stats_empty.longest_streak == 0
    assert stats_empty.retention_30d.retention_rate is None


def test_auto_enrolled_cards_respect_daily_new_limit_and_never_displace_due_reviews():
    from learning_app.data.review_service import enroll_card_if_known

    today = date(2026, 12, 18)
    yesterday = today - timedelta(days=1)
    file_name = "AutoCap_definitions.csv"
    # 3 real due cards + 5 auto-enrolled yesterday + 4 pre-existing Known + 1 auto-enrolled today
    rows = [_definition_row(f"word{i:02d}", f"def{i:02d}", known=True) for i in range(13)]
    frame = _create_definitions_set(file_name, "AutoCap", rows)

    due_ids = [str(frame.loc[i, CARD_ID_COLUMN]) for i in range(3)]
    auto_ready_ids = [str(frame.loc[i, CARD_ID_COLUMN]) for i in range(3, 8)]
    preexisting_ids = [str(frame.loc[i, CARD_ID_COLUMN]) for i in range(8, 12)]
    auto_today_id = str(frame.loc[12, CARD_ID_COLUMN])

    for card_id in due_ids:
        record_review_grade(card_id, ReviewRating.GOOD, today=yesterday, is_new_enrollment=True)

    with Session(get_engine()) as session:
        for card_id in auto_ready_ids:
            card = session.get(Card, card_id)
            assert card is not None
            enroll_card_if_known(session, card, today=yesterday)
        card_today = session.get(Card, auto_today_id)
        assert card_today is not None
        enroll_card_if_known(session, card_today, today=today)
        session.commit()

    # With daily_review_limit=5, daily_new_limit=3: 3 due + 2 auto-enrolled fit; none of the due cards are displaced
    tight_summary = get_review_dashboard_summary(
        today=today,
        daily_new_limit=3,
        daily_review_limit=5,
    )
    assert tight_summary.due_today_total == 3
    assert tight_summary.new_known_available == 9  # 5 auto-ready + 4 pre-existing (excludes auto_today_id)
    assert tight_summary.today_due_count == 3
    assert tight_summary.today_new_count == 2
    assert tight_summary.today_queue_count == 5
    assert tight_summary.extra_due_available == 0
    assert tight_summary.extra_new_available == 7
    assert tight_summary.due_tomorrow_total == 3  # Only real reviewed cards, not never-reviewed auto-enrolled

    tight_queue = build_review_queue(today=today, daily_new_limit=3, daily_review_limit=5)
    assert len(tight_queue) == 5
    assert {item.card_id for item in tight_queue[:3]} == set(due_ids)
    assert all(not item.is_first_review for item in tight_queue[:3])
    assert {item.card_id for item in tight_queue[3:]}.issubset(set(auto_ready_ids))
    assert all(item.has_existing_review and item.is_first_review for item in tight_queue[3:])

    # With daily_review_limit=10, daily_new_limit=3: auto-enrolled cards are still capped at 3 (not all 5)
    capped_summary = get_review_dashboard_summary(
        today=today,
        daily_new_limit=3,
        daily_review_limit=10,
    )
    assert capped_summary.today_due_count == 3
    assert capped_summary.today_new_count == 3
    assert capped_summary.today_queue_count == 6
    assert capped_summary.extra_new_available == 6

    capped_queue = build_review_queue(today=today, daily_new_limit=3, daily_review_limit=10)
    assert {item.card_id for item in capped_queue[:3]} == set(due_ids)
    assert len(capped_queue[3:]) == 3
    assert {item.card_id for item in capped_queue[3:]}.issubset(set(auto_ready_ids))

    # extra_mode="due" serves only real due reviews; extra_mode="new" serves auto-enrolled before pre-existing Known
    extra_due = build_review_queue(
        today=today,
        daily_new_limit=10,
        daily_review_limit=10,
        extra_mode="due",
    )
    assert {item.card_id for item in extra_due} == set(due_ids)

    extra_new = build_review_queue(
        today=today,
        daily_new_limit=10,
        daily_review_limit=10,
        extra_mode="new",
    )
    assert {item.card_id for item in extra_new[:5]} == set(auto_ready_ids)
    assert {item.card_id for item in extra_new[5:]} == set(preexisting_ids)

    # Set status and progress forecast also separate never-reviewed auto-enrolled cards from due reviews
    statuses = {s.file_name: s for s in list_sets_review_status(today=today)}
    assert statuses[file_name].due_count == 3
    assert statuses[file_name].new_known_count == 9

    stats = get_review_progress_stats(today=today, daily_review_limit=10)
    assert stats.maturity.new_count == 10  # 5 auto-ready + 4 pre-existing + 1 auto-today
    assert stats.forecast_days[0].due_count == 3

    # First grade of an auto-enrolled card counts toward new_enrolled_today, and undo reverts it cleanly
    token, _state, _requeue = record_review_grade(
        auto_ready_ids[0],
        ReviewRating.GOOD,
        today=today,
        is_new_enrollment=False,
    )
    after_grade = get_review_dashboard_summary(today=today, daily_new_limit=3, daily_review_limit=10)
    assert after_grade.reviewed_today == 1
    assert after_grade.new_enrolled_today == 1
    assert after_grade.today_new_count == 2
    assert after_grade.due_tomorrow_total == 4

    undo_review_grade(token)
    after_undo = get_review_dashboard_summary(today=today, daily_new_limit=3, daily_review_limit=10)
    assert after_undo.reviewed_today == 0
    assert after_undo.new_enrolled_today == 0
    assert after_undo.today_new_count == 3
    assert after_undo.due_tomorrow_total == 3


def test_upcoming_new_card_projection_multi_day_and_unlearned_source_counts():
    from learning_app.data.review_service import enroll_card_if_known

    today = date(2026, 12, 18)
    yesterday = today - timedelta(days=1)

    # Included set: 24 Known cards + 2 unlearned cards
    included_rows = [
        _definition_row(f"inc_known_{i:02d}", f"def_k_{i:02d}", known=True)
        for i in range(24)
    ] + [
        _definition_row("inc_unlearned_0", "def_u_0", known=False),
        _definition_row("inc_unlearned_1", "def_u_1", known=False),
    ]
    inc_frame = _create_definitions_set("ForecastInc_definitions.csv", "ForecastInc", included_rows)

    # Excluded set: 1 Known unenrolled, 1 unlearned, 1 already reviewed (should NOT count as new/unlearned)
    excluded_rows = [
        _definition_row("exc_known", "def_ek", known=True),
        _definition_row("exc_unlearned", "def_eu", known=False),
        _definition_row("exc_reviewed", "def_er", known=True),
    ]
    exc_frame = _create_definitions_set("ForecastExc_definitions.csv", "ForecastExc", excluded_rows)
    exc_reviewed_id = str(exc_frame.loc[2, CARD_ID_COLUMN])
    record_review_grade(exc_reviewed_id, ReviewRating.GOOD, today=yesterday, is_new_enrollment=True)
    set_learning_set_include_in_reviews("ForecastExc_definitions.csv", False)

    # 8 cards reviewed yesterday -> due today (and still due tomorrow until reviewed)
    for i in range(8):
        card_id = str(inc_frame.loc[i, CARD_ID_COLUMN])
        record_review_grade(card_id, ReviewRating.GOOD, today=yesterday, is_new_enrollment=True)

    # 3 cards auto-enrolled today -> due tomorrow (never reviewed yet)
    with Session(get_engine()) as session:
        for i in range(8, 11):
            card = session.get(Card, str(inc_frame.loc[i, CARD_ID_COLUMN]))
            assert card is not None
            enroll_card_if_known(session, card, today=today)
        session.commit()

    # Remaining 13 Known cards (indices 11..23) are pre-existing Known available today.
    # With daily_review_limit=10, daily_new_limit=5:
    # Today: 8 due + 2 new fit in today's cap (10).
    # Today's extra_new_available = 13 - 2 = 11 (the 2 in today's queue are NOT double-counted).
    # Tomorrow new pool = 11 (extra_new_available) + 3 (auto-enrolled today) = 14.
    # Tomorrow due = 8 -> free_slots = 10 - 8 = 2 -> planned_new_tomorrow = min(14, 5, 2) = 2.
    # Day +2 due = 0 -> free_slots = 10 -> planned_new = min(12, 5, 10) = 5.
    # Day +3 due = 0 -> free_slots = 10 -> planned_new = min(7, 5, 10) = 5.
    # Day +4 due = 0 -> free_slots = 10 -> planned_new = min(2, 5, 10) = 2.
    # Day +5..+14 -> planned_new = 0.
    summary = get_review_dashboard_summary(
        today=today,
        daily_new_limit=5,
        daily_review_limit=10,
    )
    assert summary.today_due_count == 8
    assert summary.today_new_count == 2
    assert summary.extra_new_available == 11
    assert summary.upcoming_new_total == 14
    assert summary.due_tomorrow_total == 8
    assert summary.planned_new_tomorrow == 2
    assert summary.unlearned_in_included_sets == 2
    assert summary.excluded_sets_new_or_unlearned == 2  # exc_known + exc_unlearned (not exc_reviewed)

    stats = get_review_progress_stats(
        today=today,
        daily_new_limit=5,
        daily_review_limit=10,
    )
    assert stats.daily_new_limit == 5
    assert stats.upcoming_new_total == 14
    assert stats.weekly_bars[-1].is_tomorrow is True
    assert stats.weekly_bars[-1].due_forecast == 8
    assert stats.weekly_bars[-1].new_forecast == 2

    planned_seq = [day.planned_new_count for day in stats.forecast_days]
    assert planned_seq[:5] == [2, 5, 5, 2, 0]
    assert sum(planned_seq) == 14

    # When due_tomorrow >= daily_review_limit (e.g. review_limit=6), tomorrow gets 0 planned new
    # and the entire upcoming pool shifts to later days without losing cards
    over_cap_summary = get_review_dashboard_summary(
        today=today,
        daily_new_limit=5,
        daily_review_limit=6,
    )
    assert over_cap_summary.today_new_count == 0
    assert over_cap_summary.extra_new_available == 13
    assert over_cap_summary.upcoming_new_total == 16  # 13 extra + 3 auto-enrolled today
    assert over_cap_summary.planned_new_tomorrow == 0

    over_cap_stats = get_review_progress_stats(
        today=today,
        daily_new_limit=5,
        daily_review_limit=6,
    )
    assert over_cap_stats.weekly_bars[-1].due_forecast == 8
    assert over_cap_stats.weekly_bars[-1].new_forecast == 0
    assert [d.planned_new_count for d in over_cap_stats.forecast_days[:5]] == [0, 5, 5, 5, 1]
    assert sum(d.planned_new_count for d in over_cap_stats.forecast_days) == 16


def test_unfinished_again_and_hard_retries_survive_session_exit_and_skip_double_penalty():
    today = date(2026, 12, 18)
    yesterday = today - timedelta(days=1)
    rows = [_definition_row(f"word{i}", f"def{i}", known=True) for i in range(4)]
    frame = _create_definitions_set("RetryPersist_definitions.csv", "RetryPersist", rows)
    c_due_good, c_due_again, c_new_hard, c_extra_due = [
        str(frame.loc[i, CARD_ID_COLUMN]) for i in range(4)
    ]

    # Seed 3 due cards from yesterday
    for cid in (c_due_good, c_due_again, c_extra_due):
        record_review_grade(cid, ReviewRating.GOOD, today=yesterday, is_new_enrollment=True)

    # User hits daily_review_limit=3 by grading c_due_good=GOOD, c_due_again=AGAIN, c_new_hard=HARD
    record_review_grade(c_due_good, ReviewRating.GOOD, today=today, is_new_enrollment=False)
    _, state_again, req_again = record_review_grade(
        c_due_again, ReviewRating.AGAIN, today=today, is_new_enrollment=False
    )
    _, state_hard, req_hard = record_review_grade(
        c_new_hard, ReviewRating.HARD, today=today, is_new_enrollment=True
    )
    assert req_again is True
    assert req_hard is True
    assert state_again.due_date == today
    assert state_again.interval_days == 0
    assert state_hard.due_date == today
    assert state_hard.interval_days == 0

    # User leaves session mid-way and reopens today: even though daily_review_limit=3 is reached,
    # both unfinished retries still appear in today's queue ahead of untouched extra due cards
    summary = get_review_dashboard_summary(today=today, daily_new_limit=15, daily_review_limit=3)
    assert summary.reviewed_today == 3
    assert summary.today_due_count == 2
    assert summary.today_queue_count == 2
    assert summary.extra_due_available == 1

    resumed_queue = build_review_queue(today=today, daily_new_limit=15, daily_review_limit=3)
    assert {item.card_id for item in resumed_queue} == {c_due_again, c_new_hard}
    assert all(item.in_session_requeue is True for item in resumed_queue)

    # Maturity classifies pending-retry cards as young (not new)
    stats = get_review_progress_stats(today=today, daily_new_limit=15, daily_review_limit=3)
    assert stats.maturity.new_count == 0
    assert stats.maturity.young_count == 4

    # Missing c_due_again a second time today does NOT stack EF or lapse penalties
    _, retry_again, still_req = record_review_grade(
        c_due_again, ReviewRating.AGAIN, today=today, is_new_enrollment=False
    )
    assert still_req is True
    assert retry_again.ease_factor == state_again.ease_factor
    assert retry_again.lapses == state_again.lapses == 1

    # Passing both retries graduates them to tomorrow and clears today's queue
    _, grad_again, req_done_1 = record_review_grade(
        c_due_again, ReviewRating.GOOD, today=today, is_new_enrollment=False
    )
    _, grad_hard, req_done_2 = record_review_grade(
        c_new_hard, ReviewRating.GOOD, today=today, is_new_enrollment=False
    )
    assert req_done_1 is False
    assert req_done_2 is False
    assert grad_again.interval_days == 1
    assert grad_again.due_date == today + timedelta(days=1)
    assert grad_hard.interval_days == 1
    assert grad_hard.due_date == today + timedelta(days=1)

    finished_summary = get_review_dashboard_summary(today=today, daily_new_limit=15, daily_review_limit=3)
    assert finished_summary.today_queue_count == 0
    assert finished_summary.extra_due_available == 1


def test_queue_shuffles_within_buckets_while_preserving_priority_tiers():
    import random

    from learning_app.data.review_service import enroll_card_if_known

    today = date(2026, 12, 18)
    yesterday = today - timedelta(days=1)
    four_days_ago = today - timedelta(days=4)

    rows_a = [_definition_row(f"a{i}", f"def_a{i}", known=True) for i in range(10)]
    rows_b = [_definition_row(f"b{i}", f"def_b{i}", known=True) for i in range(10)]
    frame_a = _create_definitions_set("Alpha_definitions.csv", "Alpha", rows_a)
    frame_b = _create_definitions_set("Beta_definitions.csv", "Beta", rows_b)

    overdue_ids = [str(frame_a.loc[i, CARD_ID_COLUMN]) for i in range(4)]
    due_today_ids = [str(frame_a.loc[i, CARD_ID_COLUMN]) for i in range(4, 10)]
    auto_new_ids = [str(frame_b.loc[i, CARD_ID_COLUMN]) for i in range(5)]
    preexisting_ids = [str(frame_b.loc[i, CARD_ID_COLUMN]) for i in range(5, 10)]

    for cid in overdue_ids:
        record_review_grade(cid, ReviewRating.GOOD, today=four_days_ago, is_new_enrollment=True)
    for cid in due_today_ids:
        record_review_grade(cid, ReviewRating.GOOD, today=yesterday, is_new_enrollment=True)
    with Session(get_engine()) as session:
        for cid in auto_new_ids:
            card = session.get(Card, cid)
            assert card is not None
            enroll_card_if_known(session, card, today=yesterday)
        session.commit()

    deterministic = build_review_queue(
        today=today, daily_new_limit=20, daily_review_limit=30, shuffle=False
    )
    shuffled = build_review_queue(
        today=today,
        daily_new_limit=20,
        daily_review_limit=30,
        shuffle=True,
        rng=random.Random(42),
    )

    det_ids = [item.card_id for item in deterministic]
    shuf_ids = [item.card_id for item in shuffled]

    # Exact priority tier boundaries preserved: overdue -> due_today -> auto_new -> pre-existing
    assert set(shuf_ids[:4]) == set(overdue_ids)
    assert set(shuf_ids[4:10]) == set(due_today_ids)
    assert set(shuf_ids[10:15]) == set(auto_new_ids)
    assert set(shuf_ids[15:20]) == set(preexisting_ids)

    # Within-bucket order differs from deterministic card.position order
    assert shuf_ids != det_ids


def test_daily_new_limit_zero_pauses_new_cards_and_keeps_extra_batch_size():
    from learning_app.data.review_service import (
        EXTRA_NEW_BATCH_SIZE,
        extra_new_batch_size,
    )

    today = date(2026, 12, 18)
    rows = [_definition_row(f"word{i}", f"def{i}", known=True) for i in range(15)]
    _create_definitions_set("PauseNew_definitions.csv", "PauseNew", rows)

    summary = get_review_dashboard_summary(today=today, daily_new_limit=0, daily_review_limit=50)
    assert summary.today_queue_count == 0
    assert summary.today_new_count == 0
    assert summary.extra_new_available == 15
    assert summary.planned_new_tomorrow == 0
    assert extra_new_batch_size(0) == EXTRA_NEW_BATCH_SIZE

    normal_queue = build_review_queue(today=today, daily_new_limit=0, daily_review_limit=50)
    assert normal_queue == []

    extra_new = build_review_queue(
        today=today, daily_new_limit=0, daily_review_limit=50, extra_mode="new"
    )
    assert len(extra_new) == EXTRA_NEW_BATCH_SIZE


def test_exclude_card_from_review_and_undo_for_enrolled_and_unenrolled_cards():
    from learning_app.data.review_service import (
        exclude_card_from_review,
        undo_card_review_exclusion,
    )

    today = date(2026, 12, 18)
    rows = [
        _definition_row("unenrolled", "not yet in card_review", known=True),
        _definition_row("enrolled", "already has card_review", known=True),
    ]
    frame = _create_definitions_set("ExcludeUndo_definitions.csv", "ExcludeUndo", rows)
    unenrolled_id = str(frame.loc[0, CARD_ID_COLUMN])
    enrolled_id = str(frame.loc[1, CARD_ID_COLUMN])

    record_review_grade(
        enrolled_id, ReviewRating.GOOD, today=today - timedelta(days=1), is_new_enrollment=True
    )

    # Unenrolled card: excluding creates an excluded row; undoing deletes the row completely
    tok_unenrolled = exclude_card_from_review(unenrolled_id, today=today)
    assert tok_unenrolled is not None
    assert tok_unenrolled.existed_before is False
    with Session(get_engine()) as session:
        rev = session.get(CardReview, unenrolled_id)
        assert rev is not None and rev.excluded is True

    undo_card_review_exclusion(tok_unenrolled)
    with Session(get_engine()) as session:
        assert session.get(CardReview, unenrolled_id) is None

    # Enrolled card: excluding flips excluded=True; undoing restores excluded=False & keeps schedule
    tok_enrolled = exclude_card_from_review(enrolled_id, today=today)
    assert tok_enrolled is not None
    assert tok_enrolled.existed_before is True
    assert tok_enrolled.previous_excluded is False
    with Session(get_engine()) as session:
        rev = session.get(CardReview, enrolled_id)
        assert rev is not None and rev.excluded is True

    undo_card_review_exclusion(tok_enrolled)
    with Session(get_engine()) as session:
        rev = session.get(CardReview, enrolled_id)
        assert rev is not None and rev.excluded is False and rev.interval_days == 1


def test_list_sets_review_status_counts_preexisting_known_cards_as_active():
    today = date(2026, 12, 18)
    rows = [
        _definition_row(f"known_{i}", f"def_{i}", known=True) for i in range(4)
    ] + [_definition_row("unlearned", "still learning", known=False)]
    frame = _create_definitions_set("ActiveMatch_definitions.csv", "ActiveMatch", rows)

    # 1 card graded yesterday (due today), 1 excluded, 2 pre-existing Known without CardReview
    graded_id = str(frame.loc[0, CARD_ID_COLUMN])
    excluded_id = str(frame.loc[1, CARD_ID_COLUMN])
    record_review_grade(
        graded_id, ReviewRating.GOOD, today=today - timedelta(days=1), is_new_enrollment=True
    )
    set_card_review_excluded(excluded_id, True, today=today)

    statuses = {s.file_name: s for s in list_sets_review_status(today=today)}
    status = statuses["ActiveMatch_definitions.csv"]
    summary = get_review_dashboard_summary(today=today)
    stats = get_review_progress_stats(today=today)
    active_cards = list_review_cards(status="active", today=today)

    # 1 graded + 2 pre-existing Known = 3 active (matching Hub, Stats, and Cards)
    assert status.enrolled_count == 3
    assert status.due_count == 1
    assert status.new_known_count == 2
    assert status.excluded_count == 1
    assert summary.total_in_reviews == 3
    assert stats.maturity.total_active == 3
    assert len(active_cards) == 3


def test_dashboard_summary_total_excluded_respects_scoped_sets():
    today = date(2026, 12, 18)
    frame_a = _create_definitions_set(
        "ScopeA_definitions.csv",
        "ScopeA",
        [
            _definition_row("a_active", "def a1", known=True),
            _definition_row("a_removed", "def a2", known=True),
        ],
    )
    frame_b = _create_definitions_set(
        "ScopeB_definitions.csv",
        "ScopeB",
        [
            _definition_row("b_removed_1", "def b1", known=True),
            _definition_row("b_removed_2", "def b2", known=True),
        ],
    )

    set_card_review_excluded(str(frame_a.loc[1, CARD_ID_COLUMN]), True, today=today)
    set_card_review_excluded(str(frame_b.loc[0, CARD_ID_COLUMN]), True, today=today)
    set_card_review_excluded(str(frame_b.loc[1, CARD_ID_COLUMN]), True, today=today)

    # Both sets included -> 3 total excluded globally; file_name scopes to that set only
    all_included = get_review_dashboard_summary(today=today)
    assert all_included.total_excluded == 3
    only_a = get_review_dashboard_summary(today=today, file_name="ScopeA_definitions.csv")
    assert only_a.total_excluded == 1
    only_b = get_review_dashboard_summary(today=today, file_name="ScopeB_definitions.csv")
    assert only_b.total_excluded == 2

    # Excluding Set B from daily reviews removes Set B's excluded cards from global summary
    set_learning_set_include_in_reviews("ScopeB_definitions.csv", False)
    after_exclude_b = get_review_dashboard_summary(today=today)
    assert after_exclude_b.total_excluded == 1




