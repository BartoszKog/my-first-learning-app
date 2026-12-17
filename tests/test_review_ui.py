"""UI, preferences, keyboard shortcut, and routing tests for daily SRS reviews."""

from types import SimpleNamespace

import flet as ft
import pandas as pd
import pytest

from learning_app.data.app_data import add_new_file, save_set
from learning_app.data.constants import (
    CHECKS_COLUMN,
    EXAMPLE_SENTENCE_COLUMN,
    PartsOfSpeech,
    StatsColumns,
    WordDefinitions,
)
from learning_app.data.review_service import get_learning_set_include_in_reviews
from learning_app.data.srs import ReviewRating
from learning_app.ui.app_session import AppSession
from learning_app.ui.components.daily_review_tile import DailyReviewTile
from learning_app.ui.components.tiles_container import TilesContainer
from learning_app.ui.keyboard_shortcuts import reset_ctrl_enter_actions_for_tests
from learning_app.ui.review_preferences import (
    DAILY_NEW_LIMIT_KEY,
    DAILY_REVIEW_LIMIT_KEY,
    ReviewPreferences,
)
from learning_app.ui.route_paths import (
    REVIEW_ROUTE,
    REVIEW_SESSION_ROUTE,
    REVIEW_SETS_ROUTE,
)
from learning_app.ui.route_registry import DEEP_ROUTES, DRAWER_ROUTES, get_route
from learning_app.ui.screens.review_hub_control import ReviewHubControl
from learning_app.ui.screens.review_session_control import ReviewSessionControl
from learning_app.ui.screens.review_sets_control import ReviewSetsControl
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


def test_routes_registered_in_drawer_and_deep_stack():
    assert REVIEW_ROUTE in DRAWER_ROUTES
    assert REVIEW_SETS_ROUTE in DEEP_ROUTES
    assert REVIEW_SESSION_ROUTE in DEEP_ROUTES
    assert get_route(REVIEW_ROUTE).drawer_label == "Daily reviews"
    assert get_route(REVIEW_SETS_ROUTE).fallback_path == REVIEW_ROUTE


def test_daily_review_tile_visible_on_home_only():
    _seed_sets()
    AppSession.set_page(SimpleNamespace(update=lambda: None))
    home = TilesContainer()
    export = TilesContainer(export_mode=True)

    assert isinstance(home.list_view.controls[0], DailyReviewTile)
    assert "2 cards" in home.list_view.controls[0].title_text.value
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
    assert len(hub.cards_column.controls) == 2

    # Remove first card from reviews
    first_tile = hub.cards_column.controls[0].content
    first_tile.trailing.on_click(SimpleNamespace())
    assert "1 card ready today" in hub.summary_title.value

    # Switch to Removed filter and restore
    hub.filter_chips["excluded"].on_select(SimpleNamespace())
    assert len(hub.cards_column.controls) == 1
    hub.cards_column.controls[0].content.trailing.on_click(SimpleNamespace())
    hub.filter_chips["active"].on_select(SimpleNamespace())
    assert "2 cards ready today" in hub.summary_title.value

    # ReviewSetsControl toggles all sets off and back on
    sets_screen = ReviewSetsControl()
    assert "2 of 2 sets included" in sets_screen.subtitle.value
    sets_screen.on_exclude_all_click()
    assert "0 of 2 sets included" in sets_screen.subtitle.value
    assert get_learning_set_include_in_reviews("Defs_definitions.csv") is False
    assert get_learning_set_include_in_reviews("Words_words.csv") is False

    sets_screen.on_include_all_click()
    assert "2 of 2 sets included" in sets_screen.subtitle.value
    assert get_learning_set_include_in_reviews("Defs_definitions.csv") is True
