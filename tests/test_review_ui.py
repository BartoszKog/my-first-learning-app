"""UI, preferences, keyboard shortcut, and routing tests for daily SRS reviews."""

from datetime import timedelta
from types import SimpleNamespace

import flet as ft
import pandas as pd
import pytest

from learning_app.data.app_data import add_new_file, load_set, save_set
from learning_app.data.constants import (
    CARD_ID_COLUMN,
    CHECKS_COLUMN,
    EXAMPLE_SENTENCE_COLUMN,
    PartsOfSpeech,
    StatsColumns,
    WordDefinitions,
)
from learning_app.data.review_service import (
    get_learning_set_include_in_reviews,
    record_review_grade,
)
from learning_app.data.srs import (
    AGAIN_REQUEUE_OFFSET,
    HARD_REQUEUE_OFFSET,
    ReviewRating,
    local_review_day,
)
from learning_app.ui.app_session import AppSession
from learning_app.ui.components.daily_review_tile import DailyReviewTile
from learning_app.ui.components.review_charts import (
    ActivityHeatmap,
    WeeklyReviewBarChart,
)
from learning_app.ui.components.tiles_container import TilesContainer
from learning_app.ui.keyboard_shortcuts import reset_ctrl_enter_actions_for_tests
from learning_app.ui.review_preferences import (
    DAILY_NEW_LIMIT_KEY,
    DAILY_REVIEW_LIMIT_KEY,
    ReviewPreferences,
)
from learning_app.ui.route_paths import (
    REVIEW_CARDS_ROUTE,
    REVIEW_ROUTE,
    REVIEW_SESSION_ROUTE,
    REVIEW_SETS_ROUTE,
    REVIEW_STATS_ROUTE,
)
from learning_app.ui.route_registry import DEEP_ROUTES, DRAWER_ROUTES, get_route
from learning_app.ui.screens.review_cards_control import ReviewCardsControl
from learning_app.ui.screens.review_hub_control import ReviewHubControl
from learning_app.ui.screens.review_session_control import ReviewSessionControl
from learning_app.ui.screens.review_sets_control import ReviewSetsControl
from learning_app.ui.screens.review_stats_control import ReviewStatsControl
from learning_app.ui.screens.set_settings_menu import SetSettingsMenu


class MemoryPreferences:
    def __init__(self):
        self.data = {}

    async def set(self, key, value):
        self.data[key] = value
        return True

    async def get(self, key):
        return self.data.get(key)

    async def contains_key(self, key):
        return key in self.data

    async def remove(self, key):
        self.data.pop(key, None)
        return True


@pytest.fixture(autouse=True)
def restore_review_preferences():
    prev_new = ReviewPreferences.daily_new_limit
    prev_total = ReviewPreferences.daily_review_limit
    prev_page = AppSession._page
    yield
    ReviewPreferences.daily_new_limit = prev_new
    ReviewPreferences.daily_review_limit = prev_total
    AppSession._page = prev_page
    reset_ctrl_enter_actions_for_tests()


def _seed_sets():
    defs_df = pd.DataFrame(
        [
            {
                WordDefinitions.DEFINITION.value: "to make a formal request",
                WordDefinitions.WORD.value: "apply",
                EXAMPLE_SENTENCE_COLUMN: "Please {apply} before Friday.",
                StatsColumns.CORRECT_ANSWERS.value: 2,
                StatsColumns.GOOD_ANSWER.value: True,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
                StatsColumns.WORD_TO_LEARN.value: False,
                CHECKS_COLUMN: 2,
            }
        ]
    )
    save_set(defs_df, "Defs_definitions.csv")
    add_new_file("Defs_definitions.csv", "Defs", "")

    words_df = pd.DataFrame(
        [
            {
                PartsOfSpeech.VERB.value: "assist",
                PartsOfSpeech.PERSON.value: "assistant",
                PartsOfSpeech.THING.value: "assistance",
                PartsOfSpeech.ADJECTIVE.value: "",
                PartsOfSpeech.ADVERB.value: "",
                StatsColumns.CORRECT_ANSWERS.value: 2,
                StatsColumns.GOOD_ANSWER.value: True,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
                StatsColumns.WORD_TO_LEARN.value: False,
                CHECKS_COLUMN: 2,
            }
        ]
    )
    save_set(words_df, "Words_words.csv")
    add_new_file("Words_words.csv", "Words", "")


@pytest.mark.asyncio
async def test_review_preferences_load_clamp_and_save(monkeypatch):
    storage = MemoryPreferences()
    monkeypatch.setattr(
        "learning_app.ui.review_preferences.get_shared_preferences",
        lambda: storage,
    )

    await ReviewPreferences.load_from_preferences()
    assert ReviewPreferences.daily_new_limit == ReviewPreferences.DAILY_NEW_LIMIT_DEFAULT
    assert ReviewPreferences.daily_review_limit == ReviewPreferences.DAILY_REVIEW_LIMIT_DEFAULT
    assert storage.data[DAILY_NEW_LIMIT_KEY] == str(ReviewPreferences.DAILY_NEW_LIMIT_DEFAULT)
    assert storage.data[DAILY_REVIEW_LIMIT_KEY] == str(ReviewPreferences.DAILY_REVIEW_LIMIT_DEFAULT)

    await ReviewPreferences.save_daily_new_limit(999)
    await ReviewPreferences.save_daily_review_limit(1)
    assert ReviewPreferences.daily_new_limit == ReviewPreferences.DAILY_NEW_LIMIT_MAX
    assert ReviewPreferences.daily_review_limit == ReviewPreferences.DAILY_REVIEW_LIMIT_MIN

    await ReviewPreferences.save_daily_new_limit(-5)
    assert ReviewPreferences.daily_new_limit == 0
    assert storage.data[DAILY_NEW_LIMIT_KEY] == "0"


def test_routes_registered_in_drawer_and_deep_stack():
    assert REVIEW_ROUTE in DRAWER_ROUTES
    assert REVIEW_SETS_ROUTE in DEEP_ROUTES
    assert REVIEW_CARDS_ROUTE in DEEP_ROUTES
    assert REVIEW_STATS_ROUTE in DEEP_ROUTES
    assert REVIEW_SESSION_ROUTE in DEEP_ROUTES
    assert get_route(REVIEW_ROUTE).drawer_label == "Daily reviews"
    assert get_route(REVIEW_SETS_ROUTE).fallback_path == REVIEW_ROUTE
    assert get_route(REVIEW_CARDS_ROUTE).fallback_path == REVIEW_ROUTE
    assert get_route(REVIEW_STATS_ROUTE).fallback_path == REVIEW_ROUTE


def test_daily_review_tile_visible_on_home_only():
    _seed_sets()
    AppSession.set_page(SimpleNamespace(update=lambda: None))
    home = TilesContainer()
    export = TilesContainer(export_mode=True)

    assert isinstance(home.list_view.controls[0], DailyReviewTile)
    assert home.list_view.controls[0].title_text.value == "Daily review"
    assert home.list_view.controls[0].count_badge.visible is True
    assert home.list_view.controls[0].count_badge_text.value == "2 cards"
    assert not any(isinstance(c, DailyReviewTile) for c in export.list_view.controls)

    home.searching = True
    home.reset_indications()
    assert not any(isinstance(c, DailyReviewTile) for c in home.list_view.controls)
    home.turn_off_searching_mode()
    assert isinstance(home.list_view.controls[0], DailyReviewTile)


def test_set_settings_include_in_reviews_independent_of_use_app_settings():
    _seed_sets()
    menu = SetSettingsMenu("Defs_definitions.csv")
    assert menu.use_app_settings_switch.value is True
    assert menu.include_in_reviews_switch.disabled is False
    assert menu.include_in_reviews_switch.value is True

    # Toggle off while Use app settings is ON
    menu.on_include_in_reviews_change(SimpleNamespace(control=SimpleNamespace(value=False)))
    assert get_learning_set_include_in_reviews("Defs_definitions.csv") is False
    assert menu.use_app_settings_switch.value is True

    # Toggling Use app settings off/on must not reset include_in_reviews
    menu.on_use_app_settings_change(SimpleNamespace(control=SimpleNamespace(value=False)))
    assert get_learning_set_include_in_reviews("Defs_definitions.csv") is False
    menu.on_use_app_settings_change(SimpleNamespace(control=SimpleNamespace(value=True)))
    assert get_learning_set_include_in_reviews("Defs_definitions.csv") is False


def test_review_session_flow_requeue_undo_and_keyboard():
    from learning_app.ui.app_chrome import AppChrome

    _seed_sets()
    prev_appbar = AppChrome._appbar
    prev_bottom = AppChrome._bottom_appbar
    AppChrome._appbar = ft.AppBar()
    AppChrome._bottom_appbar = ft.BottomAppBar()
    page = SimpleNamespace(
        on_keyboard_event=None,
        update=lambda: None,
        show_dialog=lambda d: None,
        width=800,
        height=600,
        window=SimpleNamespace(width=800, height=600),
        platform=None,
        route=REVIEW_SESSION_ROUTE,
        padding=None,
        views=[],
    )
    AppSession.set_page(page)

    try:
        session = ReviewSessionControl(page=page, width=360)
        assert session.initial_count == 2
        assert session.controls == [
            session.top_bar,
            session.progress_label,
            session.progress_bar,
            session.centered_stage,
        ]
        assert session.centered_stage.expand is True
        assert session.centered_stage.alignment == ft.Alignment.CENTER
        assert session.stage_column.controls == [session.stage_balance]
        assert session.stage_balance.content is session.card_stage
        assert session.stage_balance.padding.bottom > 0
        assert session.card_stage.controls == [
            session.card_container,
            session.show_answer_button,
            session.rating_row,
            session.summary_container,
        ]
        assert session.card_container.min_height == pytest.approx(600 * 0.3)
        assert session.card_container.height is None
        assert session.card_container.alignment == ft.Alignment.CENTER

        # Resizing viewport updates card min_height dynamically while keeping height unbounded
        page.height = 900
        session.apply_layout()
        assert session.card_container.min_height == pytest.approx(900 * 0.3)
        assert session.card_container.height is None
        assert session.revealed is False
        assert session.show_answer_button.visible is True
        assert session.rating_row.visible is False

        # Mount shortcuts and reveal via Space
        session.did_mount()
        page.on_keyboard_event(SimpleNamespace(key=" ", ctrl=False, meta=False, alt=False, page=page))
        assert session.revealed is True
        assert set(session.rating_buttons.keys()) == set(ReviewRating)

        first_card_id = session._current_item.card_id
        # Rate "1" (Again) via keyboard -> requeued in session, not yet completed
        page.on_keyboard_event(SimpleNamespace(key="1", ctrl=False, meta=False, alt=False, page=page))
        assert first_card_id not in session.completed_card_ids
        assert any(item.card_id == first_card_id for item in session.queue)
        assert session.undo_button.disabled is False

        # Undo restores the exact card back as current
        session.on_undo_click()
        assert session._current_item.card_id == first_card_id
        assert session.revealed is False

        # Complete both cards with Good ("3")
        for _ in range(2):
            session.on_show_answer_click()
            session.grade_current_card(ReviewRating.GOOD)

        assert session._current_item is None
        assert session.summary_container.visible is True
        assert len(session.completed_card_ids) == 2

        session.will_unmount()
    finally:
        AppChrome._appbar = prev_appbar
        AppChrome._bottom_appbar = prev_bottom


def test_review_hub_remove_restore_and_sets_screen():
    _seed_sets()
    AppSession.set_page(SimpleNamespace(update=lambda: None))

    hub = ReviewHubControl()
    assert "2 cards ready today" in hub.summary_title.value
    assert "2 in reviews · 0 removed" in hub.cards_summary_text.value
    assert not hasattr(hub, "cards_column")

    # ReviewCardsControl uses ListView with pinned header and removes/restores cards
    cards_screen = ReviewCardsControl()
    assert cards_screen.scroll is None
    assert isinstance(cards_screen.cards_list_view, ft.ListView)
    assert cards_screen.cards_list_view.expand is True
    assert len(cards_screen.cards_list_view.controls) == 2
    assert cards_screen.subtitle.value == "2 flashcards"

    # Remove first card from reviews
    first_tile = cards_screen.cards_list_view.controls[0].content
    first_tile.trailing.on_click(SimpleNamespace())
    assert len(cards_screen.cards_list_view.controls) == 1
    assert cards_screen.subtitle.value == "1 flashcard"

    hub.refresh_content()
    assert "1 card ready today" in hub.summary_title.value
    assert "1 in reviews · 1 removed" in hub.cards_summary_text.value

    # Switch to Removed filter and restore
    cards_screen.filter_chips["excluded"].on_select(SimpleNamespace())
    assert len(cards_screen.cards_list_view.controls) == 1
    cards_screen.cards_list_view.controls[0].content.trailing.on_click(SimpleNamespace())
    assert cards_screen.subtitle.value == "0 flashcards"

    cards_screen.filter_chips["active"].on_select(SimpleNamespace())
    assert len(cards_screen.cards_list_view.controls) == 2
    hub.refresh_content()
    assert "2 cards ready today" in hub.summary_title.value
    assert "2 in reviews · 0 removed" in hub.cards_summary_text.value

    # ReviewSetsControl uses ListView with pinned header and toggles all sets off and back on
    sets_screen = ReviewSetsControl()
    assert sets_screen.scroll is None
    assert isinstance(sets_screen.sets_list_view, ft.ListView)
    assert sets_screen.sets_list_view.expand is True
    assert len(sets_screen.sets_list_view.controls) == 2
    assert "2 of 2 sets included" in sets_screen.subtitle.value
    sets_screen.on_exclude_all_click()
    assert "0 of 2 sets included" in sets_screen.subtitle.value
    assert get_learning_set_include_in_reviews("Defs_definitions.csv") is False
    assert get_learning_set_include_in_reviews("Words_words.csv") is False

    sets_screen.on_include_all_click()
    assert "2 of 2 sets included" in sets_screen.subtitle.value
    assert get_learning_set_include_in_reviews("Defs_definitions.csv") is True


def test_review_cards_pagination_in_memory_search_and_in_place_removal(monkeypatch):
    from learning_app.ui.screens import review_cards_control as cards_mod

    rows = [
        {
            WordDefinitions.DEFINITION.value: f"definition {i:02d}",
            WordDefinitions.WORD.value: f"alpha{i:02d}" if i < 60 else f"special{i:02d}",
            EXAMPLE_SENTENCE_COLUMN: "",
            StatsColumns.CORRECT_ANSWERS.value: 2,
            StatsColumns.GOOD_ANSWER.value: True,
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
            StatsColumns.WORD_TO_LEARN.value: False,
            CHECKS_COLUMN: 2,
        }
        for i in range(65)
    ]
    save_set(pd.DataFrame(rows), "Large_definitions.csv")
    add_new_file("Large_definitions.csv", "Large", "")
    AppSession.set_page(SimpleNamespace(update=lambda: None))

    real_list_review_cards = cards_mod.list_review_cards
    query_calls = 0

    def counting_list_review_cards(*args, **kwargs):
        nonlocal query_calls
        query_calls += 1
        return real_list_review_cards(*args, **kwargs)

    monkeypatch.setattr(cards_mod, "list_review_cards", counting_list_review_cards)

    screen = ReviewCardsControl()
    assert query_calls == 1
    assert screen.subtitle.value == "65 flashcards"
    # 50 cards + Show more button
    assert len(screen.cards_list_view.controls) == 51
    assert screen.show_more_button is not None
    assert "15 cards remaining" in screen.show_more_button.content

    # Clicking Show more appends remaining cards without rebuilding earlier tiles or hitting DB
    first_card_control = screen.cards_list_view.controls[0]
    screen.on_show_more_click()
    assert query_calls == 1
    assert screen.show_more_button is None
    assert len(screen.cards_list_view.controls) == 65
    assert screen.cards_list_view.controls[0] is first_card_control

    # Search filters cached tab list in memory without querying DB again
    screen.on_search_change(SimpleNamespace(control=SimpleNamespace(value="special")))
    assert query_calls == 1
    assert screen.subtitle.value == "5 of 65 matching"
    assert len(screen.cards_list_view.controls) == 5

    # Removing one matching card updates controls in place without querying DB or rebuilding siblings
    second_matching_control = screen.cards_list_view.controls[1]
    screen.cards_list_view.controls[0].content.trailing.on_click(SimpleNamespace())
    assert query_calls == 1
    assert screen.subtitle.value == "4 of 64 matching"
    assert len(screen.cards_list_view.controls) == 4
    assert screen.cards_list_view.controls[0] is second_matching_control


def test_review_session_hard_requeues_later_than_again_and_shows_status_labels():
    from learning_app.ui.app_chrome import AppChrome

    today = local_review_day()
    rows = [
        {
            WordDefinitions.DEFINITION.value: f"definition {i}",
            WordDefinitions.WORD.value: f"word{i}",
            EXAMPLE_SENTENCE_COLUMN: "",
            StatsColumns.CORRECT_ANSWERS.value: 2,
            StatsColumns.GOOD_ANSWER.value: True,
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
            StatsColumns.WORD_TO_LEARN.value: False,
            CHECKS_COLUMN: 2,
        }
        for i in range(12)
    ]
    save_set(pd.DataFrame(rows), "Order_definitions.csv")
    add_new_file("Order_definitions.csv", "Order", "")
    frame = load_set("Order_definitions.csv")

    # Card 0: overdue by 2 days (reviewed 3 days ago with 1d interval -> due 2 days ago)
    overdue_id = str(frame.loc[0, CARD_ID_COLUMN])
    record_review_grade(
        overdue_id,
        ReviewRating.GOOD,
        today=today - timedelta(days=3),
        is_new_enrollment=True,
    )
    # Card 1: due today (reviewed yesterday with 1d interval -> due today)
    due_today_id = str(frame.loc[1, CARD_ID_COLUMN])
    record_review_grade(
        due_today_id,
        ReviewRating.GOOD,
        today=today - timedelta(days=1),
        is_new_enrollment=True,
    )

    prev_appbar = AppChrome._appbar
    prev_bottom = AppChrome._bottom_appbar
    AppChrome._appbar = ft.AppBar()
    AppChrome._bottom_appbar = ft.BottomAppBar()
    page = SimpleNamespace(
        on_keyboard_event=None,
        update=lambda: None,
        show_dialog=lambda d: None,
        width=800,
        height=600,
        window=SimpleNamespace(width=800, height=600),
        platform=None,
        route=REVIEW_SESSION_ROUTE,
        padding=None,
        views=[],
    )
    AppSession.set_page(page)

    try:
        session = ReviewSessionControl(page=page, width=360)
        assert session.initial_count == 12

        # Card 0 is overdue by 2 days
        assert session._current_item.card_id == overdue_id
        assert session.current_card_status_label == "Overdue · 2d"
        session.on_show_answer_click()
        session.grade_current_card(ReviewRating.GOOD)

        # Card 1 is due today
        assert session._current_item.card_id == due_today_id
        assert session.current_card_status_label == "Due"
        session.on_show_answer_click()
        session.grade_current_card(ReviewRating.GOOD)

        # Card 2 is new (reps == 0); rate HARD -> requeued later (offset 7)
        hard_card_id = session._current_item.card_id
        assert session.current_card_status_label == "New"
        session.on_show_answer_click()
        session.grade_current_card(ReviewRating.HARD)
        assert hard_card_id not in session.completed_card_ids
        hard_pos = [item.card_id for item in session.queue].index(hard_card_id)

        # Card 3 is new (reps == 0); rate AGAIN -> requeued sooner (offset 3)
        again_card_id = session._current_item.card_id
        assert session.current_card_status_label == "New"
        session.on_show_answer_click()
        session.grade_current_card(ReviewRating.AGAIN)
        assert again_card_id not in session.completed_card_ids
        again_pos = [item.card_id for item in session.queue].index(again_card_id)
        hard_pos_after = [item.card_id for item in session.queue].index(hard_card_id)
        assert again_pos == AGAIN_REQUEUE_OFFSET - 1
        assert hard_pos == HARD_REQUEUE_OFFSET - 1
        assert again_pos < hard_pos_after

        # Advance until the AGAIN-requeued card appears -> status shows Retry
        while session._current_item.card_id != again_card_id:
            session.on_show_answer_click()
            session.grade_current_card(ReviewRating.GOOD)
        assert session.current_card_status_label == "Retry"
    finally:
        AppChrome._appbar = prev_appbar
        AppChrome._bottom_appbar = prev_bottom


def test_review_hub_and_session_summary_split_extra_buttons_and_tomorrow_warning():
    from learning_app.ui.app_chrome import AppChrome

    today = local_review_day()
    yesterday = today - timedelta(days=1)
    ReviewPreferences.daily_new_limit = 5
    ReviewPreferences.daily_review_limit = 10

    rows = [
        {
            WordDefinitions.DEFINITION.value: f"def {i}",
            WordDefinitions.WORD.value: f"term{i}",
            EXAMPLE_SENTENCE_COLUMN: "",
            StatsColumns.CORRECT_ANSWERS.value: 2,
            StatsColumns.GOOD_ANSWER.value: True,
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
            StatsColumns.WORD_TO_LEARN.value: False,
            CHECKS_COLUMN: 2,
        }
        for i in range(25)
    ]
    save_set(pd.DataFrame(rows), "CapSplit_definitions.csv")
    add_new_file("CapSplit_definitions.csv", "CapSplit", "")
    frame = load_set("CapSplit_definitions.csv")

    # 15 cards enrolled yesterday (all due today), 10 cards remain unenrolled Known
    for i in range(15):
        card_id = str(frame.loc[i, CARD_ID_COLUMN])
        record_review_grade(card_id, ReviewRating.GOOD, today=yesterday, is_new_enrollment=True)

    # Complete 10 cards today with AGAIN then GOOD -> due tomorrow, hitting daily_review_limit=10
    for i in range(10):
        card_id = str(frame.loc[i, CARD_ID_COLUMN])
        record_review_grade(card_id, ReviewRating.AGAIN, today=today, is_new_enrollment=False)
        record_review_grade(card_id, ReviewRating.GOOD, today=today, is_new_enrollment=False)

    # Now: 5 due cards waiting + 10 new cards waiting; tomorrow has 10 (graded today) + 5 (unreviewed due) = 15 > 10 limit
    prev_appbar = AppChrome._appbar
    prev_bottom = AppChrome._bottom_appbar
    AppChrome._appbar = ft.AppBar()
    AppChrome._bottom_appbar = ft.BottomAppBar()
    page = SimpleNamespace(
        on_keyboard_event=None,
        update=lambda: None,
        show_dialog=lambda d: None,
        width=800,
        height=600,
        window=SimpleNamespace(width=800, height=600),
        platform=None,
        route=REVIEW_SESSION_ROUTE,
        padding=None,
        views=[],
    )
    AppSession.set_page(page)

    try:
        hub = ReviewHubControl(page=page)
        assert hub.summary_title.value == "Daily goal reached"
        assert hub.tomorrow_forecast_text.visible is True
        assert "15 / 10" in hub.tomorrow_forecast_text.value
        assert "over cap" in hub.tomorrow_forecast_text.value
        assert hub.review_more_due_button.visible is True
        assert "5 more due" in hub.review_more_due_button.content
        assert hub.review_more_new_button.visible is True
        assert "5 more new" in hub.review_more_new_button.content
        assert hub.extra_new_warning_text.visible is True

        tile = DailyReviewTile()
        assert "5 due, 10 new waiting" in tile.subtitle_text.value

        # Session opened with normal cap lands on summary with both split buttons & warning
        session = ReviewSessionControl(page=page, width=360)
        assert session.summary_container.visible is True
        assert session.tomorrow_forecast_text is not None
        assert "15 / 10" in session.tomorrow_forecast_text.value
        assert session.review_more_due_button is not None
        assert session.review_more_new_button is not None
        assert session.extra_new_warning_text is not None

        # Clicking "Review more due" loads only the 5 due cards
        session.on_review_more_due_click()
        assert session.initial_count == 5
        assert session._current_item is not None
        assert session._current_item.has_existing_review is True

        # Route factory parses extra="new" and loads only the new batch (capped at daily_new_limit=5)
        route = get_route(REVIEW_SESSION_ROUTE)
        controls = route.build_factory(page, {"extra": "new"})
        assert controls is not None
        new_session = controls[0]
        assert new_session.extra_mode == "new"
        assert new_session.initial_count == 5
        assert new_session._current_item is not None
        assert new_session._current_item.is_new_enrollment is True
    finally:
        AppChrome._appbar = prev_appbar
        AppChrome._bottom_appbar = prev_bottom


def test_review_hub_progress_card_mode_toggle_and_stats_screen(monkeypatch):
    from learning_app.ui.screens import review_hub_control as hub_mod

    AppSession.set_page(SimpleNamespace(update=lambda: None))

    # Empty state: ReviewHubControl and ReviewStatsControl both render cleanly
    empty_hub = ReviewHubControl(width=340)
    assert empty_hub.progress_card in empty_hub.controls
    assert empty_hub.weekly_chart.mode == WeeklyReviewBarChart.MODE_RATINGS
    assert empty_hub.weekly_chart.empty_hint.visible is True

    empty_stats = ReviewStatsControl(width=340)
    assert empty_stats.current_streak_value.value == "0d"
    assert empty_stats.active_days_value.value == "0 / 30"

    # Seed activity and verify hub progress card + mode switch + navigation to /review/stats
    _seed_sets()
    today = local_review_day()
    frame = load_set("Defs_definitions.csv")
    card_id = str(frame.loc[0, CARD_ID_COLUMN])
    record_review_grade(card_id, ReviewRating.AGAIN, today=today, is_new_enrollment=True)
    record_review_grade(card_id, ReviewRating.GOOD, today=today, is_new_enrollment=False)

    hub = ReviewHubControl(width=360)
    assert "Streak: 1 day" in hub.streak_summary_text.value
    assert hub.weekly_chart.empty_hint.visible is False
    assert hub.weekly_chart.mode == WeeklyReviewBarChart.MODE_RATINGS
    assert len(hub.weekly_chart.legend_row.controls) == 5

    # Toggle to New / Review mode via chip handler
    hub.weekly_chart.mode_chips[WeeklyReviewBarChart.MODE_TYPE].on_select(SimpleNamespace())
    assert hub.weekly_chart.mode == WeeklyReviewBarChart.MODE_TYPE
    assert len(hub.weekly_chart.legend_row.controls) == 3

    # Clicking Stats navigates to REVIEW_STATS_ROUTE
    pushed: list[str] = []
    monkeypatch.setattr(hub_mod, "push_view", lambda page, route, **kw: pushed.append(route))
    hub.on_view_stats_click(SimpleNamespace(page=SimpleNamespace()))
    assert pushed == [REVIEW_STATS_ROUTE]

    # ReviewStatsControl renders populated stats and handles apply_layout resizing
    stats_screen = ReviewStatsControl(width=360)
    assert stats_screen.current_streak_value.value == "1d"
    assert stats_screen.longest_streak_value.value == "1d"
    assert stats_screen.active_days_value.value == "1 / 30"
    assert "2 active flashcards" in stats_screen.subtitle.value

    from learning_app.ui.layout_metrics import LayoutMetrics

    resized = LayoutMetrics(
        viewport_width=900,
        viewport_height=700,
        body_width=720,
        form_width=640,
        settings_width=600,
        content_height=620,
        breakpoint="wide",
    )
    hub.apply_layout(resized)
    assert hub.progress_card.width == 600
    assert hub.weekly_chart.width == 600 - 28
    assert hub.weekly_chart.plot_holder.content.alignment == ft.Alignment.CENTER
    assert hub.weekly_chart.plot_holder.content.content.width == WeeklyReviewBarChart._MAX_PLOT_WIDTH

    stats_screen.apply_layout(resized)
    assert stats_screen.consistency_card.width == 640
    assert stats_screen.maturity_card.width == 640
    assert stats_screen.retention_card.width == 640
    assert stats_screen.forecast_card.width == 640
    # Wide viewport constrains and centers maturity row, forecast plot, and compact heatmap tiles
    maturity_wrapper = stats_screen.maturity_chart._body.content.controls[0]
    assert maturity_wrapper.alignment == ft.Alignment.CENTER
    assert maturity_wrapper.content.width == stats_screen.maturity_chart._MAX_CONTENT_WIDTH
    forecast_wrapper = stats_screen.forecast_chart._body.content.controls[0]
    assert forecast_wrapper.alignment == ft.Alignment.CENTER
    assert forecast_wrapper.content.width == stats_screen.forecast_chart._MAX_PLOT_WIDTH
    heatmap_first_cell = stats_screen.heatmap_chart._body.content.content.controls[1].controls[1]
    assert heatmap_first_cell.width <= 16.0
    assert heatmap_first_cell.height <= 16.0

    # Consistency heatmap scales in 3-week steps (12, 15, 18, ..., 36) as width changes
    assert ActivityHeatmap.weeks_for_width(260) == 12
    assert ActivityHeatmap.weeks_for_width(315) == 15
    assert ActivityHeatmap.weeks_for_width(375) == 18
    assert ActivityHeatmap.weeks_for_width(612) == 30

    assert stats_screen.heatmap_chart.visible_weeks == 30
    assert stats_screen.consistency_title.value == "Consistency (30 weeks)"
    # Row 1 (Monday) has 1 day-label container + 30 week cells
    assert len(stats_screen.heatmap_chart._body.content.content.controls[1].controls) == 31

    narrow = LayoutMetrics(
        viewport_width=390,
        viewport_height=844,
        body_width=339,
        form_width=323,
        settings_width=312,
        content_height=760,
        breakpoint="compact",
    )
    stats_screen.apply_layout(narrow)
    assert stats_screen.heatmap_chart.visible_weeks == 12
    assert stats_screen.consistency_title.value == "Consistency (12 weeks)"
    assert len(stats_screen.heatmap_chart._body.content.content.controls[1].controls) == 13

    medium = LayoutMetrics(
        viewport_width=520,
        viewport_height=800,
        body_width=452,
        form_width=430,
        settings_width=416,
        content_height=720,
        breakpoint="compact",
    )
    stats_screen.apply_layout(medium)
    assert stats_screen.heatmap_chart.visible_weeks == 18
    assert stats_screen.consistency_title.value == "Consistency (18 weeks)"
    assert len(stats_screen.heatmap_chart._body.content.content.controls[1].controls) == 19


def test_daily_review_tile_and_hub_show_capped_queue_and_waiting_counts():
    today = local_review_day()
    yesterday = today - timedelta(days=1)

    rows = [
        {
            WordDefinitions.DEFINITION.value: f"def {i}",
            WordDefinitions.WORD.value: f"term{i}",
            EXAMPLE_SENTENCE_COLUMN: "",
            StatsColumns.CORRECT_ANSWERS.value: 2,
            StatsColumns.GOOD_ANSWER.value: True,
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
            StatsColumns.WORD_TO_LEARN.value: False,
            CHECKS_COLUMN: 2,
        }
        for i in range(22)
    ]
    save_set(pd.DataFrame(rows), "Subtitles_definitions.csv")
    add_new_file("Subtitles_definitions.csv", "Subtitles", "")
    frame = load_set("Subtitles_definitions.csv")

    # 12 due reviews + 10 new Known cards
    for i in range(12):
        card_id = str(frame.loc[i, CARD_ID_COLUMN])
        record_review_grade(card_id, ReviewRating.GOOD, today=yesterday, is_new_enrollment=True)

    AppSession.set_page(SimpleNamespace(update=lambda: None))

    # Daily cap 10 -> 10 due + 0 new in today's queue, 2 due + 10 new waiting
    ReviewPreferences.daily_new_limit = 5
    ReviewPreferences.daily_review_limit = 10

    tile = DailyReviewTile()
    assert tile.title_text.value == "Daily review"
    assert tile.count_badge.visible is True
    assert tile.count_badge_text.value == "10 cards"
    assert "10 due" in tile.subtitle_text.value
    assert "12 more waiting" in tile.subtitle_text.value
    assert "10 new" not in tile.subtitle_text.value

    hub = ReviewHubControl()
    assert hub.summary_title.value == "10 cards ready today"
    assert "10 due · 0 new in today's queue" in hub.summary_subtitle.value
    assert "2 due, 10 new waiting beyond your daily cap" in hub.summary_subtitle.value

    # Daily cap 20, new cap 5 -> 12 due + 5 new in today's queue, 5 new waiting
    ReviewPreferences.daily_review_limit = 20
    tile_mixed = DailyReviewTile()
    assert tile_mixed.title_text.value == "Daily review"
    assert tile_mixed.count_badge.visible is True
    assert tile_mixed.count_badge_text.value == "17 cards"
    assert "12 due · 5 new · 5 more waiting" in tile_mixed.subtitle_text.value

    # Narrow mobile width omits the multi-line breakdown and shows fitting pills beside count;
    # medium width where title + count fit on row 1 avoids wrapping an orphan pill;
    # wide width restores the single-line subtitle breakdown and hides extra pills
    tile_mixed.apply_width(320)
    assert tile_mixed.subtitle_text.value == "Tap to start flashcards"
    assert tile_mixed.new_badge.visible is True
    assert tile_mixed.new_badge_text.value == "5 new"
    tile_mixed.apply_width(345)
    assert tile_mixed.subtitle_text.value == "Tap to start flashcards"
    assert tile_mixed.new_badge.visible is False
    tile_mixed.apply_width(720)
    assert "12 due · 5 new · 5 more waiting" in tile_mixed.subtitle_text.value
    assert tile_mixed.new_badge.visible is False
    assert tile_mixed.extra_badge.visible is False

    hub.refresh_content()
    assert hub.summary_title.value == "17 cards ready today"
    assert "12 due · 5 new in today's queue" in hub.summary_subtitle.value
    assert "5 new waiting beyond your daily cap" in hub.summary_subtitle.value


def test_review_hub_and_session_tomorrow_forecast_and_empty_buffer_hints(monkeypatch):
    from learning_app.data.review_service import (
        ReviewDashboardSummary,
        set_learning_set_include_in_reviews,
    )
    from learning_app.ui.app_chrome import AppChrome
    from learning_app.ui.route_paths import HOME_ROUTE, REVIEW_SETS_ROUTE
    from learning_app.ui.screens import review_hub_control as hub_mod
    from learning_app.ui.screens.review_hub_control import format_tomorrow_forecast

    def _summary(**overrides) -> ReviewDashboardSummary:
        base = {
            "due_today_total": 0,
            "new_known_available": 0,
            "reviewed_today": 0,
            "new_enrolled_today": 0,
            "today_queue_count": 0,
            "extra_available_count": 0,
            "total_in_reviews": 10,
            "total_excluded": 0,
            "included_sets_count": 1,
            "total_sets_count": 1,
        }
        base.update(overrides)
        return ReviewDashboardSummary(**base)

    # 1. Tomorrow forecast formatting across all variants
    msg_over, over = format_tomorrow_forecast(
        _summary(
            due_tomorrow_total=12,
            daily_review_limit=10,
            daily_new_limit=5,
            planned_new_tomorrow=0,
            upcoming_new_total=4,
        )
    )
    assert over is True
    assert "Due tomorrow: 12 / 10 daily limit — over cap; extra cards will roll over" == msg_over

    msg_capped, over = format_tomorrow_forecast(
        _summary(
            due_tomorrow_total=8,
            daily_review_limit=10,
            daily_new_limit=5,
            planned_new_tomorrow=2,
            upcoming_new_total=9,
        )
    )
    assert over is False
    assert msg_capped == "Tomorrow: 8 due + 2 new (10 / 10 daily limit) · new cards capped by daily limit"

    msg_buffered, over = format_tomorrow_forecast(
        _summary(
            due_tomorrow_total=3,
            daily_review_limit=10,
            daily_new_limit=5,
            planned_new_tomorrow=5,
            upcoming_new_total=12,
        )
    )
    assert over is False
    assert msg_buffered == "Tomorrow: 3 due + 5 new (8 / 10 daily limit) · 12 new queued"

    msg_exact, over = format_tomorrow_forecast(
        _summary(
            due_tomorrow_total=4,
            daily_review_limit=10,
            daily_new_limit=5,
            planned_new_tomorrow=3,
            upcoming_new_total=3,
        )
    )
    assert over is False
    assert msg_exact == "Tomorrow: 4 due + 3 new (7 / 10 daily limit)"

    msg_due_only, over = format_tomorrow_forecast(
        _summary(
            due_tomorrow_total=4,
            daily_review_limit=10,
            daily_new_limit=5,
            planned_new_tomorrow=0,
            upcoming_new_total=0,
        )
    )
    assert over is False
    assert msg_due_only == "Due tomorrow: 4 / 10 daily limit"

    # 2. Contextual empty-new-buffer hints in ReviewHubControl and ReviewSessionControl
    today = local_review_day()
    rows = [
        {
            WordDefinitions.DEFINITION.value: "def known",
            WordDefinitions.WORD.value: "known0",
            EXAMPLE_SENTENCE_COLUMN: "",
            StatsColumns.CORRECT_ANSWERS.value: 2,
            StatsColumns.GOOD_ANSWER.value: True,
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
            StatsColumns.WORD_TO_LEARN.value: False,
            CHECKS_COLUMN: 2,
        },
        {
            WordDefinitions.DEFINITION.value: "def unlearned",
            WordDefinitions.WORD.value: "unlearned0",
            EXAMPLE_SENTENCE_COLUMN: "",
            StatsColumns.CORRECT_ANSWERS.value: 0,
            StatsColumns.GOOD_ANSWER.value: False,
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: False,
            StatsColumns.WORD_TO_LEARN.value: True,
            CHECKS_COLUMN: 0,
        },
    ]
    save_set(pd.DataFrame(rows), "HintInc_definitions.csv")
    add_new_file("HintInc_definitions.csv", "HintInc", "")
    frame = load_set("HintInc_definitions.csv")
    # Grade the single Known card today so today's queue and upcoming new pool are both 0
    record_review_grade(
        str(frame.loc[0, CARD_ID_COLUMN]),
        ReviewRating.GOOD,
        today=today,
        is_new_enrollment=True,
    )

    prev_appbar = AppChrome._appbar
    prev_bottom = AppChrome._bottom_appbar
    AppChrome._appbar = ft.AppBar()
    AppChrome._bottom_appbar = ft.BottomAppBar()
    page = SimpleNamespace(
        on_keyboard_event=None,
        update=lambda: None,
        show_dialog=lambda d: None,
        width=800,
        height=600,
        window=SimpleNamespace(width=800, height=600),
        platform=None,
        route=REVIEW_SESSION_ROUTE,
        padding=None,
        views=[],
    )
    AppSession.set_page(page)

    navigated: list[str] = []
    pushed: list[str] = []
    monkeypatch.setattr(hub_mod, "navigate_to", lambda p, route: navigated.append(route))
    monkeypatch.setattr(hub_mod, "push_view", lambda p, route, **kw: pushed.append(route))

    try:
        # State A: unlearned words in included set -> Learning sets CTA
        hub = ReviewHubControl(page=page)
        assert hub.no_new_cards_hint_row.visible is True
        assert "Practice a learning set" in hub.no_new_cards_hint_text.value
        assert hub.no_new_cards_action_button.visible is True
        assert hub.no_new_cards_action_button.content == "Learning sets"
        hub.on_no_new_cards_action_click(SimpleNamespace(page=page))
        assert navigated == [HOME_ROUTE]

        session_a = ReviewSessionControl(page=page, width=360)
        assert session_a.summary_container.visible is True
        assert session_a.no_new_cards_hint_text is not None
        assert "practice a learning set" in session_a.no_new_cards_hint_text.value

        # State B: all words in included set are in SRS, excluded set has unlearned/new -> Choose sets CTA
        record_review_grade(
            str(frame.loc[1, CARD_ID_COLUMN]),
            ReviewRating.GOOD,
            today=today,
            is_new_enrollment=True,
        )
        excl_rows = [
            {
                WordDefinitions.DEFINITION.value: "def exc",
                WordDefinitions.WORD.value: "exc0",
                EXAMPLE_SENTENCE_COLUMN: "",
                StatsColumns.CORRECT_ANSWERS.value: 0,
                StatsColumns.GOOD_ANSWER.value: False,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: False,
                StatsColumns.WORD_TO_LEARN.value: True,
                CHECKS_COLUMN: 0,
            }
        ]
        save_set(pd.DataFrame(excl_rows), "HintExc_definitions.csv")
        add_new_file("HintExc_definitions.csv", "HintExc", "")
        set_learning_set_include_in_reviews("HintExc_definitions.csv", False)

        hub.refresh_content()
        assert hub.no_new_cards_hint_row.visible is True
        assert "Enable more sets" in hub.no_new_cards_hint_text.value
        assert hub.no_new_cards_action_button.visible is True
        assert hub.no_new_cards_action_button.content == "Choose sets"
        hub.on_no_new_cards_action_click(SimpleNamespace(page=page))
        assert pushed == [REVIEW_SETS_ROUTE]

        session_b = ReviewSessionControl(page=page, width=360)
        assert session_b.no_new_cards_hint_text is not None
        assert "enable more sets" in session_b.no_new_cards_hint_text.value

        # State C: include excluded set and enroll its card -> all words in SRS -> positive note, no button
        set_learning_set_include_in_reviews("HintExc_definitions.csv", True)
        exc_frame = load_set("HintExc_definitions.csv")
        record_review_grade(
            str(exc_frame.loc[0, CARD_ID_COLUMN]),
            ReviewRating.GOOD,
            today=today,
            is_new_enrollment=True,
        )
        hub.refresh_content()
        assert hub.no_new_cards_hint_row.visible is True
        assert "All words from your sets are already in daily reviews." in hub.no_new_cards_hint_text.value
        assert hub.no_new_cards_action_button.visible is False

        session_c = ReviewSessionControl(page=page, width=360)
        assert session_c.no_new_cards_hint_text is not None
        assert "All words from your sets are already in daily reviews." in session_c.no_new_cards_hint_text.value

        # State D: adding a new Known card hides the empty-buffer hint
        extra_rows = [
            {
                WordDefinitions.DEFINITION.value: "def fresh",
                WordDefinitions.WORD.value: "fresh0",
                EXAMPLE_SENTENCE_COLUMN: "",
                StatsColumns.CORRECT_ANSWERS.value: 2,
                StatsColumns.GOOD_ANSWER.value: True,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
                StatsColumns.WORD_TO_LEARN.value: False,
                CHECKS_COLUMN: 2,
            }
        ]
        save_set(pd.DataFrame(extra_rows), "HintFresh_definitions.csv")
        add_new_file("HintFresh_definitions.csv", "HintFresh", "")
        hub.refresh_content()
        assert hub.no_new_cards_hint_row.visible is False
    finally:
        AppChrome._appbar = prev_appbar
        AppChrome._bottom_appbar = prev_bottom


def test_review_charts_stacked_due_and_planned_new_bars_and_legends():
    from datetime import date

    from learning_app.data.review_service import DailyActivityPoint, ForecastDay
    from learning_app.ui.components.review_charts import ForecastBarChart, _palette

    day0 = date(2026, 12, 18)
    colors = _palette()

    # WeeklyReviewBarChart with planned new on Tomorrow
    bars_with_new = (
        DailyActivityPoint(day=day0 - timedelta(days=1), good_count=3, review_cards=3),
        DailyActivityPoint(day=day0, is_today=True, good_count=2, new_cards=1, review_cards=1),
        DailyActivityPoint(
            day=day0 + timedelta(days=1),
            is_tomorrow=True,
            due_forecast=4,
            new_forecast=6,
        ),
    )
    weekly = WeeklyReviewBarChart(bars_with_new, daily_review_limit=10, width=340)
    assert weekly._bar_value(bars_with_new[-1]) == 10
    tip = weekly._bar_tooltip(bars_with_new[-1])
    assert "Due: 4 · Planned new: 6 (Total: 10 / 10 daily limit)" in tip
    # Ratings mode: 4 ratings + Due tomorrow + Planned new = 6 legend items
    assert len(weekly.legend_row.controls) == 6
    # Type mode: New + Review + Due tomorrow + Planned new = 4 legend items
    weekly.set_mode(WeeklyReviewBarChart.MODE_TYPE)
    assert len(weekly.legend_row.controls) == 4
    # Tomorrow bar is a 2-segment stacked Column and NOT colored with warn (due=4 <= limit=10)
    plot_col = weekly.plot_holder.content.content
    bar_stack = plot_col.controls[0]
    bars_row = bar_stack.controls[-1]
    tomorrow_col = bars_row.controls[-1].content
    tomorrow_label = tomorrow_col.controls[0]
    tomorrow_bar = tomorrow_col.controls[1]
    assert tomorrow_label.value == "10"
    assert tomorrow_label.color != colors["warn"]
    assert isinstance(tomorrow_bar, ft.Column)
    assert len(tomorrow_bar.controls) == 2

    # When Tomorrow has no planned new cards, legend omits Planned new
    bars_due_only = (
        bars_with_new[0],
        bars_with_new[1],
        DailyActivityPoint(
            day=day0 + timedelta(days=1),
            is_tomorrow=True,
            due_forecast=12,
            new_forecast=0,
        ),
    )
    weekly.set_data(bars_due_only, daily_review_limit=10)
    assert len(weekly.legend_row.controls) == 3  # Type mode without Planned new
    tomorrow_col_over = weekly.plot_holder.content.content.controls[0].controls[-1].controls[-1].content
    assert tomorrow_col_over.controls[0].color == colors["warn"]

    # ForecastBarChart with stacked bars, over-cap day, and buffer beyond 14 days
    forecast_days = tuple(
        ForecastDay(
            day=day0 + timedelta(days=offset),
            due_count=12 if offset == 1 else (4 if offset == 2 else 0),
            planned_new_count=0 if offset == 1 else (6 if offset == 2 else (5 if offset == 3 else 0)),
        )
        for offset in range(1, 15)
    )
    chart = ForecastBarChart(
        forecast_days,
        daily_review_limit=10,
        upcoming_new_total=15,
        width=360,
    )
    # Body has: plot wrapper + legend row + caption text
    body_col = chart._body.content
    assert len(body_col.controls) == 3
    caption_text = body_col.controls[-1].value
    assert "16 due · 11 planned new (+4 later) over 14 days" in caption_text

    forecast_bars_row = body_col.controls[0].content.controls[0].controls[-1]
    day1_cell = forecast_bars_row.controls[0]
    day2_cell = forecast_bars_row.controls[1]
    day3_cell = forecast_bars_row.controls[2]

    # Day 1: due=12 > 10 -> over cap warning
    assert "over 10 cap" in day1_cell.tooltip
    assert day1_cell.content.controls[0].color == colors["warn"]

    # Day 2: due=4 + planned_new=6 = 10 == limit -> stacked Column, NOT over cap
    assert "4 due · 6 planned new (Total: 10)" in day2_cell.tooltip
    assert "over 10 cap" not in day2_cell.tooltip
    assert day2_cell.content.controls[0].color != colors["warn"]
    assert isinstance(day2_cell.content.controls[1], ft.Column)
    assert len(day2_cell.content.controls[1].controls) == 2

    # Day 3: due=0 + planned_new=5 -> single container segment with tooltip
    assert "0 due · 5 planned new (Total: 5)" in day3_cell.tooltip
    assert isinstance(day3_cell.content.controls[1], ft.Container)

    # ForecastBarChart without planned new cards omits legend row
    due_only_days = tuple(
        ForecastDay(day=day0 + timedelta(days=offset), due_count=2 if offset == 1 else 0)
        for offset in range(1, 15)
    )
    chart.set_data(due_only_days, daily_review_limit=10, upcoming_new_total=0)
    assert len(chart._body.content.controls) == 2
    assert "2 cards due over 14 days" in chart._body.content.controls[-1].value


def test_review_hub_and_tile_show_new_cards_paused_when_daily_new_limit_is_zero():
    _seed_sets()
    ReviewPreferences.daily_new_limit = 0
    ReviewPreferences.daily_review_limit = 50
    page = SimpleNamespace(update=lambda: None)
    AppSession.set_page(page)

    hub = ReviewHubControl(page=page, width=360)
    assert hub.summary_title.value == "New cards paused"
    assert "Daily new cards limit is 0" in hub.summary_subtitle.value
    assert "2 new available" in hub.summary_subtitle.value
    assert hub.start_review_button.disabled is True
    assert hub.review_more_new_button.visible is True
    assert "Add 2 more new cards" in hub.review_more_new_button.content

    tile = DailyReviewTile()
    assert tile.title_text.value == "Daily review"
    assert tile.count_badge.visible is False
    assert tile.subtitle_text.value == "New cards paused · 2 new available"


def test_review_session_exclude_and_ctrl_z_undo_and_retry_preview():
    from learning_app.data.review_service import build_review_queue, list_review_cards
    from learning_app.ui.app_chrome import AppChrome

    _seed_sets()
    prev_appbar = AppChrome._appbar
    prev_bottom = AppChrome._bottom_appbar
    AppChrome._appbar = ft.AppBar()
    AppChrome._bottom_appbar = ft.BottomAppBar()
    dialogs = []
    page = SimpleNamespace(
        on_keyboard_event=None,
        update=lambda: None,
        show_dialog=dialogs.append,
        width=800,
        height=600,
        window=SimpleNamespace(width=800, height=600),
        platform=None,
        route=REVIEW_SESSION_ROUTE,
        padding=None,
        views=[],
    )
    AppSession.set_page(page)

    try:
        session = ReviewSessionControl(page=page, width=360)
        session.did_mount()
        assert session.initial_count == 2
        assert session.exclude_button.disabled is False
        assert "Ctrl+Z" in session.undo_button.tooltip

        first_id = session._current_item.card_id

        # Exclude first card from inside the session
        session.on_exclude_click()
        assert session.initial_count == 1
        assert session._current_item is not None
        assert session._current_item.card_id != first_id
        assert any(c.card_id == first_id for c in list_review_cards(status="excluded"))
        assert len(dialogs) == 1

        # Undo via Ctrl+Z restores excluded card back into session and DB
        page.on_keyboard_event(SimpleNamespace(key="z", ctrl=True, meta=False, alt=False, page=page))
        assert session.initial_count == 2
        assert session._current_item.card_id == first_id
        assert list_review_cards(status="excluded") == []

        # Grade first card AGAIN, advance to second, grade GOOD, then inspect Retry preview
        session.on_show_answer_click()
        session.grade_current_card(ReviewRating.AGAIN)
        # Undo via Ctrl+Z also reverts grades
        page.on_keyboard_event(SimpleNamespace(key="Z", ctrl=True, meta=False, alt=False, page=page))
        assert session._current_item.card_id == first_id
        assert session.rating_counts[ReviewRating.AGAIN] == 0

        # Re-grade AGAIN and move to the second card
        session.on_show_answer_click()
        session.grade_current_card(ReviewRating.AGAIN)
        first_miss_ef = session.queue[-1].srs_state.ease_factor
        first_miss_lapses = session.queue[-1].srs_state.lapses

        # Complete second card so the Retry card becomes current
        session.on_show_answer_click()
        session.grade_current_card(ReviewRating.GOOD)
        assert session._current_item.card_id == first_id
        assert session.current_card_status_label == "Retry"

        # Retry previews show Soon / Later / 1d / 2d
        session.on_show_answer_click()
        easy_col = session.rating_buttons[ReviewRating.EASY].content
        assert easy_col.controls[1].value == "2d"

        # Pressing AGAIN again on Retry does not stack EF or lapse penalties
        session.grade_current_card(ReviewRating.AGAIN)
        assert session._current_item.card_id == first_id
        assert session._current_item.srs_state.ease_factor == first_miss_ef
        assert session._current_item.srs_state.lapses == first_miss_lapses

        # Excluding the very last card transitions to summary and disables exclude_button
        session.on_exclude_click()
        assert session._current_item is None
        assert session.summary_container.visible is True
        assert session.exclude_button.disabled is True
        assert build_review_queue() == []

        # Ctrl+Z from summary brings the excluded card back
        page.on_keyboard_event(SimpleNamespace(key="z", ctrl=True, meta=False, alt=False, page=page))
        assert session._current_item is not None
        assert session._current_item.card_id == first_id
        assert session.summary_container.visible is False
        assert session.exclude_button.disabled is False

        session.will_unmount()
    finally:
        AppChrome._appbar = prev_appbar
        AppChrome._bottom_appbar = prev_bottom


def test_weekly_chart_cap_line_only_in_new_review_mode_and_extends_without_overlap():
    from datetime import date, timedelta

    from learning_app.data.review_service import DailyActivityPoint

    day0 = date(2026, 12, 25)
    bars = (
        DailyActivityPoint(day=day0 - timedelta(days=5), good_count=10, review_cards=10),
        DailyActivityPoint(day=day0 - timedelta(days=4), good_count=8, review_cards=8),
        DailyActivityPoint(day=day0 - timedelta(days=3), good_count=20, review_cards=20),
        DailyActivityPoint(day=day0 - timedelta(days=2), good_count=15, review_cards=15),
        DailyActivityPoint(day=day0 - timedelta(days=1), good_count=12, review_cards=12),
        DailyActivityPoint(
            day=day0,
            is_today=True,
            again_count=25,
            good_count=45,
            new_cards=10,
            review_cards=32,
        ),
        DailyActivityPoint(
            day=day0 + timedelta(days=1),
            is_tomorrow=True,
            due_forecast=38,
            new_forecast=12,
        ),
    )

    # 1. Ratings mode: never shows the Cap line (even when Today/Tomorrow reach or exceed Cap 50)
    chart = WeeklyReviewBarChart(
        bars,
        daily_review_limit=50,
        mode=WeeklyReviewBarChart.MODE_RATINGS,
        width=600,
    )
    ratings_stack = chart.plot_holder.content.content.controls[0]
    assert len(ratings_stack.controls) == 1
    assert isinstance(ratings_stack.controls[0], ft.Row)
    assert ratings_stack.width == WeeklyReviewBarChart._MAX_PLOT_WIDTH

    # 2. New / Review mode on desktop (600px): shows Cap 50 extended past the right bar
    #    with equal symmetric left margin so the bar area stays centered.
    chart.set_mode(WeeklyReviewBarChart.MODE_TYPE)
    wide_stack = chart.plot_holder.content.content.controls[0]
    assert len(wide_stack.controls) == 3
    cap_line, cap_label_box, bars_row = wide_stack.controls
    assert cap_label_box.content.value == "Cap 50"
    assert cap_label_box.right == 0
    assert bars_row.width == WeeklyReviewBarChart._MAX_PLOT_WIDTH
    assert bars_row.left > 0
    assert wide_stack.width == pytest.approx(bars_row.width + 2 * bars_row.left)
    assert cap_line.left == 0
    assert cap_line.right == 0

    # 3. Medium width with room for symmetric margins (380px): keeps equal left/right margins
    chart.set_width(380)
    med_stack = chart.plot_holder.content.content.controls[0]
    cap_line_m, cap_label_m, bars_row_m = med_stack.controls
    assert med_stack.width == pytest.approx(380)
    assert bars_row_m.left > 0
    assert bars_row_m.width == pytest.approx(380 - 2 * bars_row_m.left)
    assert cap_label_m.right == 0
    assert cap_line_m.left == 0
    assert cap_line_m.right == 0

    # 4. Phone width without room for symmetric margins (284px = 390px viewport, and 228px = 320px):
    #    falls back to full-width bars and moves Cap 50 to the clear left side to avoid overlap.
    for narrow_width in (284, 228):
        chart.set_width(narrow_width)
        narrow_stack = chart.plot_holder.content.content.controls[0]
        _, cap_label_n, bars_row_n = narrow_stack.controls
        assert narrow_stack.width == narrow_width
        assert bars_row_n.width == narrow_width
        assert bars_row_n.left == 0
        assert cap_label_n.left == 0
        assert cap_label_n.right is None


def test_review_cards_distinguishes_set_excluded_cards():
    from learning_app.data.review_service import set_learning_set_include_in_reviews

    _seed_sets()
    set_learning_set_include_in_reviews("Words_words.csv", False)

    screen = ReviewCardsControl()

    # Excluded sets are hidden by default
    assert screen.hide_excluded_sets is True
    assert screen.hide_excluded_sets_switch.value is True
    assert screen.excluded_sets_row.visible is True
    assert screen.hide_excluded_sets_label.value == "Hide excluded sets (1)"
    assert len(screen._filtered_cards) == 1
    assert all(item.set_included for item in screen._filtered_cards)
    assert screen.subtitle.value == "1 flashcard"

    # Due today tab hides the toggle row since excluded sets are never due
    screen.filter_chips["due"].on_select(SimpleNamespace())
    assert screen.excluded_sets_row.visible is False

    # Back to In reviews, turning Hide excluded sets OFF reveals the excluded-set cards
    screen.filter_chips["active"].on_select(SimpleNamespace())
    assert screen.excluded_sets_row.visible is True
    screen.hide_excluded_sets_switch.value = False
    screen.on_hide_excluded_sets_change(
        SimpleNamespace(control=screen.hide_excluded_sets_switch)
    )
    assert screen.hide_excluded_sets is False
    assert screen.subtitle.value == "2 flashcards"

    by_set_included: dict[bool, list[ft.Card]] = {True: [], False: []}
    for card_ctrl, item in zip(screen.cards_list_view.controls, screen._filtered_cards):
        by_set_included[item.set_included].append(card_ctrl)

    assert by_set_included[True], "Expected at least one card from an included set"
    assert by_set_included[False], "Expected at least one card from an excluded set"

    included_card = by_set_included[True][0]
    excluded_card = by_set_included[False][0]

    # Included card stays standard elevated card with plain Text title
    assert included_card.shape is None
    assert included_card.bgcolor is None
    assert isinstance(included_card.content.title, ft.Text)

    # Set-excluded card is flat, outlined, tinted, dimmed, and shows a clear Set excluded badge
    assert excluded_card.elevation == 0
    assert excluded_card.bgcolor is not None
    assert isinstance(excluded_card.shape, ft.RoundedRectangleBorder)
    assert isinstance(excluded_card.content.title, ft.Column)
    header_row = excluded_card.content.title.controls[0]
    badge_row = header_row.controls[0].content
    assert any(
        isinstance(ctrl, ft.Text) and ctrl.value == "Set excluded"
        for ctrl in badge_row.controls
    )
    assert any(
        isinstance(ctrl, ft.Text) and ctrl.value == "Not in reviews"
        for ctrl in header_row.controls
    )
    assert excluded_card.content.subtitle.color is not None
    assert excluded_card.content.trailing.icon_color is not None

    # Excluding all sets while Hide excluded sets is ON shows a clear empty-state message
    set_learning_set_include_in_reviews("Defs_definitions.csv", False)
    screen.on_excluded_sets_row_click()
    assert screen.hide_excluded_sets is True
    screen.refresh_content()
    assert screen._filtered_cards == []
    assert screen.cards_list_view.controls[0].content.value == (
        "All flashcards in this view belong to excluded sets."
    )


def test_review_session_shortcuts_ignore_background_views_shift_and_focused_buttons():
    from learning_app.ui.app_chrome import AppChrome
    from learning_app.ui.keyboard_shortcuts import install_keyboard_shortcuts

    _seed_sets()
    prev_appbar = AppChrome._appbar
    prev_bottom = AppChrome._bottom_appbar
    AppChrome._appbar = ft.AppBar()
    AppChrome._bottom_appbar = ft.BottomAppBar()
    page = SimpleNamespace(
        width=400,
        height=700,
        window=SimpleNamespace(width=400, height=700),
        platform=None,
        padding=None,
        route="/review/session",
        on_keyboard_event=None,
        views=[],
        dialogs=[],
        show_dialog=lambda d: page.dialogs.append(d),
        update=lambda: None,
        run_task=lambda fn, *args: None,
    )
    install_keyboard_shortcuts(page)
    AppSession.set_page(page)

    session = None
    try:
        session = ReviewSessionControl(page=page)
        session_view = ft.View(route="/review/session", controls=[session])
        page.views = [session_view]
        session.did_mount()

        # 1. Stacked deep route above session blocks Space, 1-4, Ctrl+Enter, Ctrl+Z
        top_view = ft.View(route="/review/cards", controls=[ft.Column()])
        page.views.append(top_view)
        page.on_keyboard_event(
            SimpleNamespace(key=" ", ctrl=False, meta=False, alt=False, shift=False, page=page)
        )
        page.on_keyboard_event(
            SimpleNamespace(key="Enter", ctrl=True, meta=False, alt=False, shift=False, page=page)
        )
        assert session.revealed is False
        assert session.completed_card_ids == set()

        # 2. Pop top view -> session is active again
        page.views.pop()

        # Shift+Space must NOT reveal
        page.on_keyboard_event(
            SimpleNamespace(key=" ", ctrl=False, meta=False, alt=False, shift=True, page=page)
        )
        assert session.revealed is False

        # Space while a top-bar button is focused must NOT reveal
        session.exclude_button.on_focus(SimpleNamespace())
        page.on_keyboard_event(
            SimpleNamespace(key=" ", ctrl=False, meta=False, alt=False, shift=False, page=page)
        )
        assert session.revealed is False
        session.exclude_button.on_blur(SimpleNamespace())

        # Normal Space reveals
        page.on_keyboard_event(
            SimpleNamespace(key=" ", ctrl=False, meta=False, alt=False, shift=False, page=page)
        )
        assert session.revealed is True

        # Shift+3 must NOT grade
        page.on_keyboard_event(
            SimpleNamespace(key="3", ctrl=False, meta=False, alt=False, shift=True, page=page)
        )
        assert session.completed_card_ids == set()

        # Plain 3 grades the card
        page.on_keyboard_event(
            SimpleNamespace(key="3", ctrl=False, meta=False, alt=False, shift=False, page=page)
        )
        assert len(session.completed_card_ids) == 1

        # Ctrl+Shift+Z (Redo) must NOT undo
        page.on_keyboard_event(
            SimpleNamespace(key="Z", ctrl=True, meta=False, alt=False, shift=True, page=page)
        )
        assert len(session.completed_card_ids) == 1

        # Plain Ctrl+Z DOES undo
        page.on_keyboard_event(
            SimpleNamespace(key="Z", ctrl=True, meta=False, alt=False, shift=False, page=page)
        )
        assert len(session.completed_card_ids) == 0
    finally:
        if session is not None:
            session.will_unmount()
        AppChrome._appbar = prev_appbar
        AppChrome._bottom_appbar = prev_bottom


def test_review_session_double_click_exclude_guards_next_card_and_preserves_undo():
    from learning_app.ui.app_chrome import AppChrome

    _seed_sets()
    prev_appbar = AppChrome._appbar
    prev_bottom = AppChrome._bottom_appbar
    AppChrome._appbar = ft.AppBar()
    AppChrome._bottom_appbar = ft.BottomAppBar()
    page = SimpleNamespace(
        width=400,
        height=700,
        window=SimpleNamespace(width=400, height=700),
        platform=None,
        padding=None,
        route="/review/session",
        views=[],
        dialogs=[],
        show_dialog=lambda d: page.dialogs.append(d),
        update=lambda: None,
        run_task=lambda fn, *args: None,
    )
    AppSession.set_page(page)
    try:
        session = ReviewSessionControl(page=page)
        assert session.initial_count == 2
        first_id = session._current_item.card_id
        second_id = session.queue[0].card_id

        # Rapid double-click on Exclude only excludes the first card
        session.on_exclude_click()
        session.on_exclude_click()
        assert session._current_item is not None
        assert session._current_item.card_id == second_id
        assert session.initial_count == 1
        assert session._last_undo is not None
        assert session._last_undo.item.card_id == first_id

        # Undo restores the first card cleanly
        session.on_undo_click()
        assert session._current_item.card_id == first_id
        assert session.initial_count == 2
    finally:
        AppChrome._appbar = prev_appbar
        AppChrome._bottom_appbar = prev_bottom


async def test_review_session_invalidates_inflight_tts_on_advance_and_unmount(monkeypatch):
    import asyncio

    from learning_app.tts import TtsNetworkError
    from learning_app.ui.app_chrome import AppChrome

    _seed_sets()
    prev_appbar = AppChrome._appbar
    prev_bottom = AppChrome._bottom_appbar
    AppChrome._appbar = ft.AppBar()
    AppChrome._bottom_appbar = ft.BottomAppBar()
    started = asyncio.Event()
    release = asyncio.Event()
    canceled_calls = 0

    async def slow_speak(_text, _language):
        started.set()
        await release.wait()
        raise TtsNetworkError("offline")

    def fake_cancel():
        nonlocal canceled_calls
        canceled_calls += 1

    monkeypatch.setattr(AppSession, "speak", staticmethod(slow_speak))
    monkeypatch.setattr(AppSession, "cancel_speech", staticmethod(fake_cancel))

    dialogs: list[object] = []
    tasks: list[asyncio.Task] = []

    def run_task(fn, *args):
        task = asyncio.create_task(fn(*args))
        tasks.append(task)
        return task

    page = SimpleNamespace(
        width=400,
        height=700,
        window=SimpleNamespace(width=400, height=700),
        platform=None,
        padding=None,
        route="/review/session",
        views=[],
        dialogs=dialogs,
        show_dialog=lambda d: dialogs.append(d),
        update=lambda: None,
        run_task=run_task,
    )
    AppSession.set_page(page)
    try:
        session = ReviewSessionControl(page=page, file_name="Defs_definitions.csv")
        session.on_show_answer_click()
        session._start_speak("bridge", "en", True)
        await asyncio.wait_for(started.wait(), timeout=1)

        # Leaving the screen invalidates/cancels the in-flight TTS task; no stale error SnackBar appears
        session.will_unmount()
        release.set()
        await asyncio.gather(*tasks, return_exceptions=True)
        assert canceled_calls >= 1
        assert dialogs == []
    finally:
        AppChrome._appbar = prev_appbar
        AppChrome._bottom_appbar = prev_bottom


def test_review_hub_and_tile_keep_new_cards_paused_after_due_review_below_cap():
    from datetime import timedelta

    from learning_app.data.app_data import load_set
    from learning_app.data.constants import CARD_ID_COLUMN
    from learning_app.data.review_service import (
        ReviewDashboardSummary,
        get_review_dashboard_summary,
        record_review_grade,
    )
    from learning_app.data.srs import ReviewRating, local_review_day
    from learning_app.ui.screens.review_hub_control import format_tomorrow_forecast

    today = local_review_day()
    yesterday = today - timedelta(days=1)

    df = pd.DataFrame(
        [
            {
                WordDefinitions.DEFINITION.value: f"def {i}",
                WordDefinitions.WORD.value: f"word{i}",
                EXAMPLE_SENTENCE_COLUMN: "",
                StatsColumns.CORRECT_ANSWERS.value: 2,
                StatsColumns.GOOD_ANSWER.value: True,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
                StatsColumns.WORD_TO_LEARN.value: False,
                CHECKS_COLUMN: 2,
            }
            for i in range(4)
        ]
    )
    save_set(df, "PausedDue_definitions.csv")
    add_new_file("PausedDue_definitions.csv", "PausedDue", "")
    loaded = load_set("PausedDue_definitions.csv")
    due_id = str(loaded.loc[0, CARD_ID_COLUMN])

    # Grade 1 card yesterday (due today), then finish it today with daily_new_limit=0, daily_review_limit=50
    record_review_grade(due_id, ReviewRating.GOOD, today=yesterday, is_new_enrollment=True)
    record_review_grade(due_id, ReviewRating.GOOD, today=today, is_new_enrollment=False)

    ReviewPreferences.daily_new_limit = 0
    ReviewPreferences.daily_review_limit = 50
    summary = get_review_dashboard_summary(today=today, daily_new_limit=0, daily_review_limit=50)
    assert summary.reviewed_today == 1
    assert summary.today_queue_count == 0
    assert summary.extra_new_available == 3

    tile = DailyReviewTile(summary=summary, body_width=640)
    assert "New cards paused" in tile.subtitle_text.value
    assert "1 done" in tile.subtitle_text.value
    assert "Daily goal reached" not in tile.subtitle_text.value

    hub = ReviewHubControl(width=640)
    assert hub.summary_title.value == "New cards paused"
    assert "1 reviewed today" in hub.summary_subtitle.value

    # Once reviewed_today reaches daily_review_limit, Daily goal reached IS shown
    at_cap = ReviewDashboardSummary(
        due_today_total=0,
        new_known_available=3,
        reviewed_today=50,
        new_enrolled_today=0,
        today_queue_count=0,
        extra_available_count=3,
        total_in_reviews=4,
        total_excluded=0,
        included_sets_count=1,
        total_sets_count=1,
        extra_due_available=0,
        extra_new_available=3,
        due_tomorrow_total=50,
        daily_new_limit=0,
        daily_review_limit=50,
    )
    tile_at_cap = DailyReviewTile(summary=at_cap, body_width=640)
    assert "Daily goal reached" in tile_at_cap.subtitle_text.value

    # format_tomorrow_forecast exact-cap & queued-new edge cases
    exact_cap_summary = ReviewDashboardSummary(
        due_today_total=0,
        new_known_available=0,
        reviewed_today=0,
        new_enrolled_today=0,
        today_queue_count=0,
        extra_available_count=0,
        total_in_reviews=60,
        total_excluded=0,
        included_sets_count=1,
        total_sets_count=1,
        due_tomorrow_total=50,
        daily_new_limit=15,
        daily_review_limit=50,
        planned_new_tomorrow=0,
        upcoming_new_total=8,
    )
    msg_exact, over_cap = format_tomorrow_forecast(exact_cap_summary)
    assert over_cap is False
    assert "new cards capped by daily limit" in msg_exact

    future_only_summary = ReviewDashboardSummary(
        due_today_total=0,
        new_known_available=0,
        reviewed_today=0,
        new_enrolled_today=0,
        today_queue_count=0,
        extra_available_count=0,
        total_in_reviews=10,
        total_excluded=0,
        included_sets_count=1,
        total_sets_count=1,
        due_tomorrow_total=5,
        daily_new_limit=15,
        daily_review_limit=50,
        planned_new_tomorrow=0,
        upcoming_new_total=4,
    )
    msg_future, over_cap_future = format_tomorrow_forecast(future_only_summary)
    assert over_cap_future is False
    assert "4 new queued" in msg_future


def test_scale_segment_heights_preserves_target_total_cap_bounds_and_monotonicity():
    from learning_app.ui.components.review_charts import _scale_segment_heights

    cap_y = (50 / 60) * 82.0

    # 49-card stacked bar (48 due + 1 new) must stay strictly below Cap 50 and below a 50-card bar
    s49 = _scale_segment_heights([(1, "new"), (48, "due")], 60, 82.0, min_segment_height=4.0)
    s50_split = _scale_segment_heights([(1, "new"), (49, "due")], 60, 82.0, min_segment_height=4.0)
    s50_single = _scale_segment_heights([(50, "due")], 60, 82.0, min_segment_height=4.0)

    assert s49[0][0] >= 4.0
    assert sum(h for h, _ in s49) == pytest.approx((49 / 60) * 82.0)
    assert sum(h for h, _ in s49) < cap_y
    assert sum(h for h, _ in s50_split) == pytest.approx(cap_y)
    assert sum(h for h, _ in s50_single) == pytest.approx(cap_y)

    # Multi-pass water-filling: 3 segments where reclaiming from 1 pushes 6 below floor on pass 1
    s_multi = _scale_segment_heights([(1, "a"), (6, "b"), (50, "c")], 100, 52.6316, min_segment_height=3.0)
    assert all(h >= 3.0 - 1e-9 for h, _ in s_multi)
    assert sum(h for h, _ in s_multi) == pytest.approx((57 / 100) * 52.6316)

    # 4-segment Ratings bar under Cap 50
    s48_ratings = _scale_segment_heights(
        [(1, "a"), (1, "h"), (1, "g"), (45, "e")], 60, 88.0, min_segment_height=3.0
    )
    assert all(h >= 3.0 - 1e-9 for h, _ in s48_ratings)
    assert sum(h for h, _ in s48_ratings) == pytest.approx((48 / 60) * 88.0)
    assert sum(h for h, _ in s48_ratings) < (50 / 60) * 88.0

    # Boundary cases: empty, zero scale_max, tiny max_height
    assert _scale_segment_heights([(0, "a")], 60, 82.0) == []
    assert _scale_segment_heights([(10, "a")], 0, 82.0) == []
    s_tiny = _scale_segment_heights([(1, "a"), (1, "b"), (1, "c")], 10, 6.0, min_segment_height=4.0)
    assert sum(h for h, _ in s_tiny) == pytest.approx(6.0)


def test_activity_heatmap_month_labels_never_invent_future_month_or_clip_right_edge():
    from datetime import date, timedelta

    from learning_app.data.review_service import HeatmapDay
    from learning_app.ui.components.review_charts import ActivityHeatmap

    def _build_days(last_day: date, weeks: int = 12) -> tuple[HeatmapDay, ...]:
        monday = last_day - timedelta(days=last_day.weekday())
        start = monday - timedelta(weeks=weeks - 1)
        return tuple(
            HeatmapDay(day=start + timedelta(days=i), count=1)
            for i in range((last_day - start).days + 1)
        )

    # Mon Jun 29 & Tue Jun 30 (zero July dates exist) must never show "Jul"
    for june_end in (date(2026, 6, 29), date(2026, 6, 30)):
        hm = ActivityHeatmap(days=_build_days(june_end), width=260)
        header_stack = hm._body.content.content.controls[0]
        assert header_stack.clip_behavior == ft.ClipBehavior.NONE
        labels = [c.content.value for c in header_stack.controls]
        assert "Jul" not in labels
        assert all(c.content.max_lines == 1 and c.content.no_wrap is True for c in header_stack.controls)

    # Wed Jul 1 & Thu Jul 2 legitimately have July cells -> "Jul" right-aligned at right=0, never clipped
    for july_start in (date(2026, 7, 1), date(2026, 7, 2)):
        hm = ActivityHeatmap(days=_build_days(july_start), width=260)
        header_stack = hm._body.content.content.controls[0]
        assert header_stack.clip_behavior == ft.ClipBehavior.NONE
        jul_boxes = [c for c in header_stack.controls if c.content.value == "Jul"]
        assert len(jul_boxes) == 1
        assert jul_boxes[0].right == 0
        assert jul_boxes[0].left is None


def test_forecast_bar_chart_single_line_labels_and_cap_collision_avoidance():
    from datetime import date, timedelta

    from learning_app.data.review_service import ForecastDay
    from learning_app.ui.components.review_charts import ForecastBarChart

    base = date(2026, 4, 28)
    # Tail days (days[-2], days[-1]) reach Cap 50; early days are low
    days = tuple(
        ForecastDay(
            day=base + timedelta(days=i),
            due_count=50 if i >= 12 else 5,
            planned_new_count=0,
        )
        for i in range(14)
    )

    # 1. Desktop (612px): extends Cap line symmetrically and places Cap 50 in right tail
    chart = ForecastBarChart(days, daily_review_limit=50, width=612)
    plot_col = chart._body.content.controls[0].content
    stack = plot_col.controls[0]
    assert len(stack.controls) == 3
    cap_line, cap_label_box, bars_row = stack.controls
    assert cap_line.left == 0 and cap_line.right == 0
    assert cap_label_box.right == 0
    assert cap_label_box.content.max_lines == 1 and cap_label_box.content.no_wrap is True
    assert bars_row.left > 0
    assert stack.width == pytest.approx(bars_row.width + 2 * bars_row.left)

    # 2. Narrow phone (260px): no room for tail; detects collision on days[-2..-1] and moves Cap left
    chart.set_width(260)
    narrow_plot_col = chart._body.content.controls[0].content
    narrow_stack = narrow_plot_col.controls[0]
    _, cap_label_n, bars_row_n = narrow_stack.controls
    assert bars_row_n.left == 0
    assert cap_label_n.left == 0
    assert cap_label_n.right is None

    # All bar counters and x-axis labels must enforce single-line no_wrap
    for col_box in bars_row_n.controls:
        count_txt = col_box.content.controls[0]
        assert count_txt.max_lines == 1
        assert count_txt.no_wrap is True
    x_row = narrow_plot_col.controls[1]
    for lbl_box in x_row.controls:
        assert lbl_box.content.max_lines == 1
        assert lbl_box.content.no_wrap is True

    # 3. Both ends tall with clear interior -> moves Cap into clear interior slot
    both_ends_days = tuple(
        ForecastDay(
            day=base + timedelta(days=i),
            due_count=50 if (i <= 2 or i >= 11) else 2,
            planned_new_count=0,
        )
        for i in range(14)
    )
    chart.set_data(both_ends_days, daily_review_limit=50)
    mid_stack = chart._body.content.controls[0].content.controls[0]
    _, cap_label_mid, _ = mid_stack.controls
    assert cap_label_mid.left is not None and cap_label_mid.left > 0
    assert cap_label_mid.right is None


async def test_review_cards_debounce_race_invalidates_stale_search_on_toggle_and_remove():
    import asyncio

    from learning_app.data.review_service import set_learning_set_include_in_reviews

    _seed_sets()
    set_learning_set_include_in_reviews("Words_words.csv", False)

    tasks: list[asyncio.Task] = []

    def run_task(fn, *args):
        task = asyncio.create_task(fn(*args))
        tasks.append(task)
        return task

    page = SimpleNamespace(update=lambda: None, run_task=run_task)
    screen = ReviewCardsControl(page=page)
    screen.SEARCH_DEBOUNCE_SECONDS = 0.02

    # Pretend screen is mounted on page so debounce schedules async task
    monkey_orig = screen._get_page
    screen._get_page = lambda: page
    screen.on_search_change(SimpleNamespace(control=SimpleNamespace(value="nonexistent")))
    # Immediately toggle excluded sets BEFORE debounce fires
    screen.on_excluded_sets_row_click()
    assert screen._search_pending is False
    await asyncio.gather(*tasks, return_exceptions=True)
    # Stale debounce must not have overridden current state
    assert screen.hide_excluded_sets is False
    assert screen._filtered_cards == []

    # Now search matches "bridge", then remove locally while pending -> flushes search cleanly
    screen.on_search_change(SimpleNamespace(control=SimpleNamespace(value="")))
    screen._search_pending = True
    screen.search_query = "bridge"
    card_id = screen._tab_cards[0].card_id
    screen._remove_card_locally(card_id)
    assert screen._search_pending is False
    screen._get_page = monkey_orig

