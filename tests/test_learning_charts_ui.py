"""UI and routing tests for learning charts, 5-state WordListMenu, SetStatsControl, and GlobalStatsControl."""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace

import flet as ft
import pandas as pd
import pytest

from learning_app.data.app_data import add_new_file, save_set
from learning_app.data.constants import CHECKS_COLUMN, StatsColumns, WordDefinitions
from learning_app.data.learning_stats_service import (
    SCOPE_ALL,
    SCOPE_SETS,
    SCOPE_SRS,
    CombinedDailyPoint,
    SessionActivityPoint,
    SetAccuracyStats,
    SetMasteryCounts,
)
from learning_app.ui.components.content_tile import ContentTile
from learning_app.ui.components.learning_charts import (
    CombinedWeeklyBarChart,
    RecentSessionsBarChart,
    SetAccuracyBar,
    SetMasteryBar,
    SetMasteryDonutChart,
)
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.route_paths import (
    HOME_ROUTE,
    SET_STATS_ROUTE,
    STATS_ROUTE,
)
from learning_app.ui.route_registry import (
    DEEP_ROUTES,
    DRAWER_ROUTES,
    get_route,
)
from learning_app.ui.screens.global_stats_control import GlobalStatsControl
from learning_app.ui.screens.set_stats_control import SetStatsControl
from learning_app.ui.screens.word_list_menu import WordListMenu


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


def _metrics(viewport_width: float, form_width: float, settings_width: float | None = None) -> LayoutMetrics:
    return LayoutMetrics(
        viewport_width=viewport_width,
        viewport_height=800,
        body_width=viewport_width * 0.87,
        form_width=form_width,
        settings_width=settings_width or form_width,
        content_height=680,
        breakpoint="compact" if viewport_width < 600 else "wide",
    )


def test_stats_routes_registered_in_drawer_and_deep_stack():
    assert STATS_ROUTE in DRAWER_ROUTES
    assert SET_STATS_ROUTE in DEEP_ROUTES
    stats_def = get_route(STATS_ROUTE)
    set_stats_def = get_route(SET_STATS_ROUTE)
    assert stats_def is not None
    assert stats_def.drawer_label == "Statistics"
    assert set_stats_def is not None
    assert set_stats_def.fallback_path == HOME_ROUTE


def test_mastery_bar_legend_uses_single_row_on_wide_and_balanced_3_plus_2_on_narrow():
    mastery = SetMasteryCounts(known=14, one_step_left=6, learning=2, retry=3, to_learn=5)

    wide_bar = SetMasteryBar(mastery, width=686)
    assert len(wide_bar.legend_rows) == 1
    assert len(wide_bar.legend_rows[0].controls) == 5
    assert [item.controls[1].value for item in wide_bar.legend_rows[0].controls] == [
        "Known",
        "1 step",
        "Learning",
        "Retry",
        "To learn",
    ]
    assert wide_bar.legend_font_size == 14.0
    assert wide_bar._body.border is not None
    assert wide_bar._body.border.top.color == ft.Colors.OUTLINE_VARIANT
    assert wide_bar._body.border_radius == 5

    # Phone widths (320px-390px viewports -> form_width 265px-324px) split 3 + 2 at 14px.
    narrow_bar = SetMasteryBar(mastery, width=265)
    assert len(narrow_bar.legend_rows) == 2
    assert [len(r.controls) for r in narrow_bar.legend_rows] == [3, 2]
    assert narrow_bar.legend_font_size == 14.0

    # Ultra-tight width steps down font size cleanly while preserving balanced 3 + 2 rows.
    tiny_bar = SetMasteryBar(mastery, width=210)
    assert len(tiny_bar.legend_rows) == 2
    assert [len(r.controls) for r in tiny_bar.legend_rows] == [3, 2]
    assert tiny_bar.legend_font_size < 14.0

    # Resizing live transitions cleanly between 2-row and 1-row layouts.
    narrow_bar.set_width(686)
    assert len(narrow_bar.legend_rows) == 1
    assert len(narrow_bar.legend_rows[0].controls) == 5
    assert narrow_bar.legend_font_size == 14.0


def test_mastery_bar_collapses_on_scroll_and_expands_on_tap_or_top_return():
    file_name = "ScrollCollapse_definitions.csv"
    save_set(
        _definitions_frame(
            [
                {"definition": f"d{i}", "word": f"w{i}", "good": i == 0, "in_a_row": i == 0}
                for i in range(6)
            ]
        ),
        file_name,
    )
    add_new_file(file_name, "Scroll Collapse")

    menu = WordListMenu(file_name, width=300)
    bar = menu.mastery_bar
    assert menu.lv.scroll_interval == 0
    assert bar.collapsed is False
    assert bar._bar_host.height == bar._BAR_HEIGHT
    assert bar._header_wrap.opacity == 1.0
    assert bar._legend_wrap.opacity == 1.0
    # on_click stays permanently bound and tooltip stays None so AnimatedContainer isn't recreated.
    assert bar._body.on_click is not None
    assert bar._body.tooltip is None

    # Short lists (insufficient scroll extent) never collapse to avoid scroll-bounce loops.
    menu._on_list_scroll(SimpleNamespace(pixels=150.0, max_scroll_extent=140.0))
    assert bar.collapsed is False

    # Reset baseline on a scrollable list (max_scroll_extent = 400).
    menu._reset_mastery_scroll_state()
    menu._on_list_scroll(SimpleNamespace(pixels=0.0, max_scroll_extent=400.0))

    # Small downward nudge (e.g. a single light wheel tick) stays expanded.
    menu._on_list_scroll(SimpleNamespace(pixels=80.0, max_scroll_extent=400.0))
    assert bar.collapsed is False

    # Scrolling meaningfully down (> 120 px) collapses header, legend, and border into a thin bar.
    menu._on_list_scroll(SimpleNamespace(pixels=380.0, max_scroll_extent=400.0))
    assert bar.collapsed is True
    assert bar._bar_host.height == bar._BAR_HEIGHT_COLLAPSED
    assert bar._header_wrap.height == 0
    assert bar._header_wrap.opacity == 0.0
    assert bar._legend_wrap.height == 0
    assert bar._legend_wrap.opacity == 0.0
    assert bar._body.border.top.color == ft.Colors.TRANSPARENT

    # Viewport resize clamp near the bottom (max_scroll_extent shrinks 400 -> 318 and
    # pixels clamps 380 -> 318) must NOT be mistaken for an upward scroll.
    menu._on_list_scroll(SimpleNamespace(pixels=318.0, max_scroll_extent=318.0))
    assert bar.collapsed is True

    # Scrolling UP >= 45 px anywhere in the list expands smoothly (Option B).
    menu._on_list_scroll(SimpleNamespace(pixels=295.0, max_scroll_extent=318.0))
    assert bar.collapsed is True  # only 23 px up so far
    menu._on_list_scroll(SimpleNamespace(pixels=265.0, max_scroll_extent=318.0))
    assert bar.collapsed is False  # total 53 px up -> expanded mid-list!
    assert bar._body.border.top.color == ft.Colors.OUTLINE_VARIANT

    # Re-anchor after expand shifts max_scroll_extent back 318 -> 400.
    menu._on_list_scroll(SimpleNamespace(pixels=265.0, max_scroll_extent=400.0))
    assert bar.collapsed is False

    # Scrolling back DOWN >= 45 px re-collapses smoothly.
    menu._on_list_scroll(SimpleNamespace(pixels=290.0, max_scroll_extent=400.0))
    assert bar.collapsed is False  # only 25 px down so far
    menu._on_list_scroll(SimpleNamespace(pixels=320.0, max_scroll_extent=400.0))
    assert bar.collapsed is True  # total 55 px down -> re-collapsed!

    # Returning near the top (<= 60 px) expands immediately even without hitting 0.0.
    menu._on_list_scroll(SimpleNamespace(pixels=50.0, max_scroll_extent=400.0))
    assert bar.collapsed is False

    # Collapse again, then tap the collapsed bar mid-list to expand manually.
    menu._on_list_scroll(SimpleNamespace(pixels=200.0, max_scroll_extent=400.0))
    assert bar.collapsed is True
    bar._body.on_click(SimpleNamespace())
    assert bar.collapsed is False
    assert bar._bar_host.height == bar._BAR_HEIGHT

    # Switching a filter chip resets collapsed state back to expanded.
    menu._on_list_scroll(SimpleNamespace(pixels=260.0, max_scroll_extent=400.0))
    assert bar.collapsed is True
    menu.select_filter("Known")
    assert bar.collapsed is False


def test_learning_charts_render_and_resize_across_narrow_and_wide():
    mastery = SetMasteryCounts(known=10, one_step_left=4, learning=2, retry=2, to_learn=2)
    donut = SetMasteryDonutChart(mastery, width=240)
    assert donut.width == 240
    donut.set_width(480)
    assert donut.width == 480

    clicked = []
    acc = SetAccuracyBar(
        SetAccuracyStats(total_checks=20, correct_answers=16, mistakes=4, hard_cards_count=2, accuracy_rate=0.8),
        sessions_count=3,
        width=260,
        on_show_hardest=lambda _e=None: clicked.append(True),
    )
    acc.set_width(480)
    assert acc.width == 480

    sessions = (
        SessionActivityPoint(datetime(2026, 12, 28, 10, 0, tzinfo=UTC), "Dec 28", 8, 5, 3, False),
        SessionActivityPoint(datetime(2026, 12, 30, 10, 0, tzinfo=UTC), "Today", 10, 9, 1, True),
    )
    sess_chart = RecentSessionsBarChart(sessions, width=260)
    assert sess_chart.mode == RecentSessionsBarChart.MODE_COUNTS
    sess_chart.set_mode(RecentSessionsBarChart.MODE_ACCURACY)
    assert sess_chart.mode == RecentSessionsBarChart.MODE_ACCURACY
    sess_chart.set_width(480)

    today = date(2026, 12, 30)
    weekly = (
        CombinedDailyPoint(today, is_today=True, learning_checks=12, learning_correct=10, srs_reviews=8),
    )
    comb = CombinedWeeklyBarChart(weekly, scope=SCOPE_ALL, width=260)
    comb.set_data(weekly, scope=SCOPE_SETS)
    comb.set_data(weekly, scope=SCOPE_SRS)
    comb.set_width(480)


def test_word_list_menu_responsive_action_bar_and_five_state_filters(monkeypatch: pytest.MonkeyPatch):
    file_name = "MenuUi_definitions.csv"
    save_set(
        _definitions_frame(
            [
                {"definition": "d1", "word": "known_w", "good": True, "in_a_row": True, "to_learn": False, "checks": 2, "correct": 2},
                {"definition": "d2", "word": "step_w", "good": True, "in_a_row": False, "to_learn": False, "checks": 1, "correct": 1},
                {"definition": "d3", "word": "learn_w", "good": True, "in_a_row": False, "to_learn": True, "checks": 2, "correct": 1},
                {"definition": "d4", "word": "retry_w", "good": False, "in_a_row": False, "to_learn": True, "checks": 2, "correct": 0},
                {"definition": "d5", "word": "new_w", "good": False, "in_a_row": False, "to_learn": False, "checks": 0, "correct": 0},
            ]
        ),
        file_name,
    )
    add_new_file(file_name, "Menu UI")

    menu = WordListMenu(file_name, width=265)
    # Narrow width: Back collapses to icon button while Start stays full FilledButton
    assert menu.action_row.controls == [
        menu.compact_back_button,
        menu.start_button,
        menu.stats_button,
        menu.settings_button,
    ]
    assert isinstance(menu.compact_back_button, ft.Button)
    assert isinstance(menu.start_button, ft.FilledButton)
    assert isinstance(menu.stats_button, ft.Button)

    # Wide width: Back expands back to full labeled Button
    menu.apply_layout(_metrics(1280, 680))
    assert menu.action_row.controls == [
        menu.back_button,
        menu.start_button,
        menu.stats_button,
        menu.settings_button,
    ]

    # No separate "1 step left" chip; Learning combines both Learning and 1 step left cards.
    assert "1 step left" not in menu.dict_filter_chips
    expected_counts = {"Known": 1, "Learning": 2, "Retry": 1, "To learn": 1}
    for state_key, expected_count in expected_counts.items():
        menu.select_filter(state_key)
        assert len(menu.lv.controls) == expected_count
        assert menu.dict_filter_chips[state_key].label.value == f"{state_key} ({expected_count})"
        if state_key == "Learning":
            assert {card.border.top.color for card in menu.lv.controls} == {
                menu.lv.controls[0].border.top.color
            }
        elif state_key == "Known":
            assert menu.lv.controls[0].border.top.color == ft.Colors.GREEN_ACCENT_700
            assert menu.dict_filter_chips["Known"].leading.bgcolor in {
                ft.Colors.TEAL_400,
                ft.Colors.TEAL_600,
            }

    # Stats button navigates to SET_STATS_ROUTE with file query parameter
    pushed: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        "learning_app.ui.screens.word_list_menu.push_view",
        lambda page, route, **params: pushed.append((route, params)),
    )
    menu.stats_button.on_click(SimpleNamespace(control=menu.stats_button, page=SimpleNamespace()))
    assert pushed == [(SET_STATS_ROUTE, {"file": file_name})]


def test_content_tile_renders_five_segment_progress_strip():
    file_name = "TileStrip_definitions.csv"
    save_set(
        _definitions_frame(
            [
                {"definition": "d1", "word": "w1", "good": True, "in_a_row": True, "to_learn": False},
                {"definition": "d2", "word": "w2", "good": True, "in_a_row": False, "to_learn": False},
                {"definition": "d3", "word": "w3", "good": True, "in_a_row": False, "to_learn": True},
                {"definition": "d4", "word": "w4", "good": False, "in_a_row": False, "to_learn": True},
                {"definition": "d5", "word": "w5", "good": False, "in_a_row": False, "to_learn": False},
            ]
        ),
        file_name,
    )
    add_new_file(file_name, "Tile Strip")

    tile = ContentTile(file_name, "Tile Strip")
    assert isinstance(tile.content, ft.Column)
    strip = tile.content.controls[1]
    assert isinstance(strip, ft.Container)
    assert isinstance(strip.content, ft.Row)
    assert len(strip.content.controls) == 5


def test_set_stats_and_global_stats_screens_render_switch_scopes_and_jump_hardest(
    monkeypatch: pytest.MonkeyPatch,
):
    file_name = "ScreenStats_definitions.csv"
    save_set(
        _definitions_frame(
            [
                {"definition": "d1", "word": "w1", "good": False, "in_a_row": False, "to_learn": True, "checks": 3, "correct": 1},
                {"definition": "d2", "word": "w2", "good": True, "in_a_row": True, "to_learn": False, "checks": 2, "correct": 2},
            ]
        ),
        file_name,
    )
    add_new_file(file_name, "Screen Stats")

    menu = WordListMenu(file_name, width=320)
    fake_learn_view = SimpleNamespace(controls=[menu])
    fake_stats_view = SimpleNamespace(controls=[])
    fake_page = SimpleNamespace(views=[fake_learn_view, fake_stats_view])

    went_back = []
    monkeypatch.setattr(
        "learning_app.ui.screens.set_stats_control.go_back",
        lambda page: went_back.append(page),
    )

    set_stats = SetStatsControl(file_name, page=fake_page, width=320)
    set_stats.apply_layout(_metrics(360, 298))
    assert set_stats.hard_cards_value.value == "1"
    set_stats.on_show_hardest_click(SimpleNamespace(page=fake_page))
    assert went_back == [fake_page]
    assert menu.dict_filter_chips["Hardest"].selected is True

    global_stats = GlobalStatsControl(width=320)
    assert isinstance(global_stats.scope_row, ft.Container)
    assert isinstance(global_stats.scope_row.content, ft.Row)
    assert global_stats.scope_row.content.wrap is False
    assert global_stats.scope_row.content.scroll == ft.ScrollMode.AUTO
    assert isinstance(global_stats.global_mastery_card.content.controls[0], ft.Column)
    assert global_stats.scope == SCOPE_ALL
    assert global_stats.weekly_card.visible is True
    assert global_stats.global_mastery_card.visible is True
    assert global_stats.maturity_card.visible is False

    global_stats.set_scope(SCOPE_SETS)
    assert global_stats.global_accuracy_card.visible is True
    assert global_stats.maturity_card.visible is False

    global_stats.set_scope(SCOPE_SRS)
    assert global_stats.weekly_card.visible is False
    assert global_stats.maturity_card.visible is True
    assert global_stats.retention_card.visible is True
    assert global_stats.forecast_card.visible is True

    global_stats.apply_layout(_metrics(1280, 680, settings_width=640))
    assert global_stats.consistency_card.width == 640


async def test_word_list_menu_scroll_disables_full_page_auto_update(
    monkeypatch: pytest.MonkeyPatch,
):
    from flet.controls.context import _context_page
    from flet.messaging.connection import Connection
    from flet.messaging.session import Session
    from flet.pubsub.pubsub_hub import PubSubHub

    from learning_app.ui.app_chrome import AppChrome

    class _DummyConn(Connection):
        def __init__(self) -> None:
            super().__init__()
            self.pubsubhub = PubSubHub()

        def send_message(self, message) -> None:
            pass

    file_name = "ScrollPerf_definitions.csv"
    save_set(
        _definitions_frame(
            [
                {"definition": f"def {i}", "word": f"w{i}", "to_learn": True}
                for i in range(15)
            ]
        ),
        file_name,
    )
    add_new_file(file_name, "Scroll Perf")

    monkeypatch.setattr(AppChrome, "_appbar", ft.AppBar())
    monkeypatch.setattr(AppChrome, "_bottom_appbar", ft.BottomAppBar())

    session = Session(_DummyConn())
    page = session.page
    menu = WordListMenu(file_name, width=600)
    page.views[0].controls.append(menu)
    token = _context_page.set(page)
    try:
        session.get_page_patch()

        patched_controls: list[object] = []
        orig_patch = session.patch_control

        def _spy_patch(control, *args, **kwargs):
            patched_controls.append(control)
            return orig_patch(control, *args, **kwargs)

        monkeypatch.setattr(session, "patch_control", _spy_patch)

        # No-op scroll events below collapse threshold must NOT trigger full-page auto-update.
        for px in (10.0, 20.0, 30.0, 40.0):
            await session.dispatch_event(
                menu.lv._i,
                "scroll",
                {
                    "event_type": "update",
                    "pixels": px,
                    "min_scroll_extent": 0.0,
                    "max_scroll_extent": 1200.0,
                    "viewport_dimension": 600.0,
                    "scroll_delta": 10.0,
                },
            )
        assert patched_controls == []
        assert menu.mastery_bar.collapsed is False

        # Crossing collapse threshold patches ONLY SetMasteryBar, never the whole Page.
        await session.dispatch_event(
            menu.lv._i,
            "scroll",
            {
                "event_type": "update",
                "pixels": 160.0,
                "min_scroll_extent": 0.0,
                "max_scroll_extent": 1200.0,
                "viewport_dimension": 600.0,
                "scroll_delta": 120.0,
            },
        )
        assert menu.mastery_bar.collapsed is True
        assert patched_controls == [menu.mastery_bar]

        # Global auto-update default remains enabled for all other handlers.
        assert ft.context.auto_update_enabled() is True
    finally:
        _context_page.reset(token)

