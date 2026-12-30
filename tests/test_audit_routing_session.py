"""Regression tests for routing back-stack visits, shortcut scoping, and search refresh."""

from pathlib import Path
from types import SimpleNamespace

import flet as ft
import pandas as pd
import pytest

from learning_app.data import repository
from learning_app.data.app_data import (
    add_new_file,
    delate_set,
    record_set_use,
    save_set,
)
from learning_app.data.constants import PartsOfSpeech, StatsColumns, WordDefinitions
from learning_app.data.file_path_manager import FilePathManager
from learning_app.data.repository import count_visits, current_visit_id
from learning_app.ui import router
from learning_app.ui.app_chrome import AppChrome
from learning_app.ui.app_session import AppSession
from learning_app.ui.components.tiles_container import TilesContainer
from learning_app.ui.inplace_search import (
    ensure_inplace_search,
    is_inplace_search_active,
)
from learning_app.ui.keyboard_shortcuts import (
    install_keyboard_shortcuts,
    reset_ctrl_enter_actions_for_tests,
)
from learning_app.ui.route_paths import (
    HOME_ROUTE,
    SET_EDIT_ROUTE,
    SET_LEARN_ROUTE,
    SET_SETTINGS_ROUTE,
)
from learning_app.ui.route_url import build_route
from learning_app.ui.screens.edit_set_menu import EditSetMenu
from learning_app.ui.screens.word_list_menu import WordListMenu


def _setup_temp_storage(tmp_path: Path, monkeypatch) -> Path:
    data_dir = tmp_path / "app_data"
    data_dir.mkdir()
    monkeypatch.setattr(FilePathManager, "_data_dir", str(data_dir))
    monkeypatch.setattr(FilePathManager, "_temp_dir", str(tmp_path / "temp"))
    monkeypatch.setattr(FilePathManager, "_initialized", False)
    repository.reset_storage()
    FilePathManager.initialize()
    return data_dir


def _def_row(word: str, definition: str) -> dict:
    return {
        WordDefinitions.DEFINITION.value: definition,
        WordDefinitions.WORD.value: word,
        StatsColumns.CORRECT_ANSWERS.value: 0,
        StatsColumns.GOOD_ANSWER.value: False,
        StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: False,
        StatsColumns.WORD_TO_LEARN.value: False,
    }


def _words_row() -> dict:
    return {
        PartsOfSpeech.VERB.value: "go",
        PartsOfSpeech.PERSON.value: "walker",
        PartsOfSpeech.THING.value: "path",
        PartsOfSpeech.ADJECTIVE.value: "quick",
        PartsOfSpeech.ADVERB.value: "",
        StatsColumns.CORRECT_ANSWERS.value: 0,
        StatsColumns.GOOD_ANSWER.value: False,
        StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: False,
        StatsColumns.WORD_TO_LEARN.value: False,
    }


@pytest.mark.asyncio
async def test_pop_route_view_forgets_open_visit_id(tmp_path, monkeypatch):
    """Popping /set/learn via in-app Back (pop_route_view) must clear the open visit id."""
    _setup_temp_storage(tmp_path, monkeypatch)
    save_set(pd.DataFrame([_words_row()]), "kept_words.csv")
    add_new_file("kept_words.csv", "Kept")
    record_set_use("kept_words.csv")
    assert current_visit_id("kept_words.csv") is not None
    assert count_visits("kept_words.csv") == 1

    monkeypatch.setattr(router.LayoutMetricsStore, "refresh", lambda page: None)
    monkeypatch.setattr(router.AppTheme, "apply_to_page", staticmethod(lambda page: None))
    monkeypatch.setattr(router, "_restore_active_view_state", lambda page, route: None)

    class _StackPage:
        def __init__(self, *routes: str):
            self.views = [SimpleNamespace(route=route) for route in routes]
            self.route = routes[-1]

        async def push_route(self, route: str) -> None:
            self.route = route

        def update(self) -> None:
            return None

    page = _StackPage(HOME_ROUTE, build_route(SET_LEARN_ROUTE, file="kept_words.csv"))
    await router.pop_route_view(page)

    assert [v.route for v in page.views] == [HOME_ROUTE]
    assert current_visit_id("kept_words.csv") is None


def test_hidden_screens_do_not_intercept_keyboard_shortcuts(tmp_path, monkeypatch):
    """Shortcuts registered by a view underneath the active view must not fire."""
    _setup_temp_storage(tmp_path, monkeypatch)
    reset_ctrl_enter_actions_for_tests()
    try:
        save_set(pd.DataFrame([_def_row("apple", "a fruit")]), "alpha_definitions.csv")
        add_new_file("alpha_definitions.csv", "Alpha")

        page = SimpleNamespace(
            on_keyboard_event=None,
            views=[],
            route=SET_SETTINGS_ROUTE,
            width=800,
            height=600,
            padding=None,
            window=SimpleNamespace(width=800, height=600),
            platform=ft.PagePlatform.LINUX,
            update=lambda: None,
            run_task=lambda *a, **k: None,
        )
        install_keyboard_shortcuts(page)

        # 1. WordListMenu underneath /set/settings must not handle Ctrl+Enter.
        word_list = WordListMenu("alpha_definitions.csv", width=300)
        word_list.apply_layout = lambda metrics=None: None
        word_list.update = lambda: None
        word_list.bp.update = lambda: None
        monkeypatch.setattr(type(word_list), "page", property(lambda self: page))

        learn_started = []
        word_list.start_learning = lambda p=None: learn_started.append(p)
        word_list.did_mount()

        # 2. EditSetMenu underneath another view must not handle Ctrl+S.
        edit_menu = EditSetMenu("alpha_definitions.csv", width=300)
        edit_menu.apply_layout = lambda metrics=None: None
        edit_menu.update = lambda: None
        monkeypatch.setattr(type(edit_menu), "page", property(lambda self: page))
        save_called = []
        edit_menu.on_save_click = lambda e: save_called.append(e)
        edit_menu.did_mount()

        # Active view is a different top view (e.g. /set/settings).
        top_placeholder = ft.Container()
        page.views = [
            ft.View(route=build_route(SET_LEARN_ROUTE, file="alpha_definitions.csv"), controls=[word_list]),
            ft.View(route=build_route(SET_EDIT_ROUTE, file="alpha_definitions.csv"), controls=[edit_menu]),
            ft.View(route=build_route(SET_SETTINGS_ROUTE, file="alpha_definitions.csv"), controls=[top_placeholder]),
        ]

        page.on_keyboard_event(
            SimpleNamespace(key="Enter", ctrl=True, meta=False, shift=False, alt=False, page=page)
        )
        page.on_keyboard_event(
            SimpleNamespace(key="S", ctrl=True, meta=False, shift=False, alt=False, page=page)
        )

        assert learn_started == [], "Hidden WordListMenu intercepted Ctrl+Enter!"
        assert save_called == [], "Hidden EditSetMenu intercepted Ctrl+S!"

        word_list.will_unmount()
        edit_menu.will_unmount()
    finally:
        reset_ctrl_enter_actions_for_tests()


def test_tiles_container_refresh_during_search_avoids_stale_tile_crash(tmp_path, monkeypatch):
    """Deleting a set while in-place search is active must keep search navigation valid."""
    _setup_temp_storage(tmp_path, monkeypatch)
    save_set(pd.DataFrame([_def_row("apple", "a fruit")]), "alpha_definitions.csv")
    add_new_file("alpha_definitions.csv", "Demo Alpha")
    save_set(pd.DataFrame([_def_row("banana", "yellow fruit")]), "beta_definitions.csv")
    add_new_file("beta_definitions.csv", "Demo Beta")

    page = SimpleNamespace(
        route=HOME_ROUTE,
        views=[],
        width=800,
        height=600,
        padding=None,
        window=SimpleNamespace(width=800, height=600),
        platform=ft.PagePlatform.LINUX,
        update=lambda: None,
        run_task=lambda *a, **k: None,
        appbar=ft.AppBar(title=ft.Text("Hello")),
        bottom_appbar=ft.BottomAppBar(content=ft.Row([])),
        floating_action_button=ft.FloatingActionButton(icon=ft.Icons.ADD),
        floating_action_button_location=ft.FloatingActionButtonLocation.CENTER_DOCKED,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        vertical_alignment=ft.MainAxisAlignment.CENTER,
    )
    prev_page = AppSession._page
    prev_chrome = (
        AppChrome._appbar,
        AppChrome._bottom_appbar,
        AppChrome._floating_action_button,
        AppChrome._floating_action_button_location,
        AppChrome._horizontal_alignment,
        AppChrome._vertical_alignment,
        AppChrome._appbar_menu_button,
        AppChrome._search_button,
    )
    AppSession.set_page(page)
    AppChrome.register(
        appbar=page.appbar,
        bottom_appbar=page.bottom_appbar,
        floating_action_button=page.floating_action_button,
        floating_action_button_location=page.floating_action_button_location,
        horizontal_alignment=page.horizontal_alignment,
        vertical_alignment=page.vertical_alignment,
        appbar_menu_button=ft.IconButton(icon=ft.Icons.MENU),
        search_button=ft.IconButton(icon=ft.Icons.SEARCH),
    )
    try:
        container = TilesContainer(page)
        container.update = lambda: None
        monkeypatch.setattr(type(container), "page", property(lambda self: page))
        ensure_inplace_search(page, container)
        assert is_inplace_search_active(page) is True

        container.indicate_patterns_and_scroll_to_first("Demo")
        assert len(container.tiles_with_patterns) == 2

        # Delete the second matching set and refresh while search stays open.
        delate_set("beta_definitions.csv")
        container.refresh_content()

        # Clicking Next must not crash with IndexError on the deleted tile.
        container.scroll_to_next()
        assert len(container.tiles_with_patterns) == 1

        # Deleting the final set while searching must close in-place search so Home isn't stuck.
        delate_set("alpha_definitions.csv")
        container.refresh_content()
        assert is_inplace_search_active(page) is False
    finally:
        AppSession._page = prev_page
        (
            AppChrome._appbar,
            AppChrome._bottom_appbar,
            AppChrome._floating_action_button,
            AppChrome._floating_action_button_location,
            AppChrome._horizontal_alignment,
            AppChrome._vertical_alignment,
            AppChrome._appbar_menu_button,
            AppChrome._search_button,
        ) = prev_chrome


def test_hidden_review_settings_and_learn_screens_do_not_intercept_shortcuts(
    tmp_path, monkeypatch
):
    """Remaining screens registering owner=self must stay inert when covered by another view."""
    from learning_app.ui.components.word_definition_field import WordDefinitionField
    from learning_app.ui.route_paths import (
        REVIEW_SETS_ROUTE,
        REVIEW_STATS_ROUTE,
        SET_LEARN_SESSION_ROUTE,
    )
    from learning_app.ui.screens.review_sets_control import ReviewSetsControl
    from learning_app.ui.screens.review_stats_control import ReviewStatsControl
    from learning_app.ui.screens.set_settings_menu import SetSettingsMenu

    _setup_temp_storage(tmp_path, monkeypatch)
    reset_ctrl_enter_actions_for_tests()
    prev_page = AppSession._page
    page = SimpleNamespace(
        on_keyboard_event=None,
        views=[],
        route=SET_SETTINGS_ROUTE,
        width=800,
        height=600,
        padding=None,
        window=SimpleNamespace(width=800, height=600),
        platform=ft.PagePlatform.LINUX,
        update=lambda: None,
        run_task=lambda *a, **k: None,
    )
    AppSession.set_page(page)
    install_keyboard_shortcuts(page)
    try:
        save_set(pd.DataFrame([_def_row("apple", "a fruit")]), "alpha_definitions.csv")
        add_new_file("alpha_definitions.csv", "Alpha")

        called: list[str] = []

        review_sets = ReviewSetsControl(page=page, width=340)
        review_sets.apply_layout = lambda metrics=None: None
        review_sets.on_back_click = lambda e=None: called.append("review_sets_back")
        review_sets.did_mount()

        review_stats = ReviewStatsControl(page=page, width=340)
        review_stats.apply_layout = lambda metrics=None: None
        review_stats.on_back_click = lambda e=None: called.append("review_stats_back")
        review_stats.did_mount()

        set_settings = SetSettingsMenu("alpha_definitions.csv", width=340)
        set_settings.apply_layout = lambda metrics=None: None
        monkeypatch.setattr(type(set_settings), "page", property(lambda self: page))
        set_settings.on_back_click = lambda e=None: called.append("set_settings_back")
        set_settings.did_mount()

        learn_field = WordDefinitionField("alpha_definitions.csv", page=page, session=True)
        learn_field.apply_layout = lambda metrics=None: None
        learn_field.update = lambda: None
        learn_field._session_active = True
        learn_field._speak_unlocked = True
        learn_field.speakButton.disabled = False
        learn_field._on_ctrl_enter = lambda e=None: called.append("learn_ctrl_enter")
        learn_field._on_ctrl_shift_enter = lambda e=None: called.append("learn_ctrl_shift_enter")
        learn_field._on_ctrl_s = lambda e=None: called.append("learn_ctrl_s")
        learn_field._register_ctrl_enter()

        # Cover all four hidden screens with a separate active top view.
        page.views = [
            ft.View(route=REVIEW_SETS_ROUTE, controls=[review_sets]),
            ft.View(route=REVIEW_STATS_ROUTE, controls=[review_stats]),
            ft.View(
                route=build_route(SET_SETTINGS_ROUTE, file="alpha_definitions.csv"),
                controls=[set_settings],
            ),
            ft.View(
                route=build_route(SET_LEARN_SESSION_ROUTE, file="alpha_definitions.csv"),
                controls=[learn_field],
            ),
            ft.View(route=HOME_ROUTE, controls=[ft.Container()]),
        ]

        # Stub go_back so Ctrl+B fallback doesn't schedule real navigation.
        monkeypatch.setattr("learning_app.ui.navigation.go_back", lambda _p: called.append("fallback_back"))

        page.on_keyboard_event(
            SimpleNamespace(key="B", ctrl=True, meta=False, shift=False, alt=False, page=page)
        )
        page.on_keyboard_event(
            SimpleNamespace(key="Enter", ctrl=True, meta=False, shift=False, alt=False, page=page)
        )
        page.on_keyboard_event(
            SimpleNamespace(key="Enter", ctrl=True, meta=False, shift=True, alt=False, page=page)
        )
        page.on_keyboard_event(
            SimpleNamespace(key="S", ctrl=True, meta=False, shift=False, alt=False, page=page)
        )

        assert called == ["fallback_back"], f"Hidden screen intercepted shortcut: {called}"

        review_sets.will_unmount()
        review_stats.will_unmount()
        set_settings.will_unmount()
        learn_field.will_unmount()
    finally:
        AppSession._page = prev_page
        reset_ctrl_enter_actions_for_tests()
