"""Reproducing regression tests for visual mobile/desktop UI audit bugs."""

from __future__ import annotations

import flet as ft
import pandas as pd

from learning_app.data.app_data import add_new_file, save_set
from learning_app.data.constants import (
    CHECKS_COLUMN,
    EXAMPLE_SENTENCE_COLUMN,
    StatsColumns,
    WordDefinitions,
)
from learning_app.data.review_service import CardMaturityStats
from learning_app.ui.app_session import AppSession
from learning_app.ui.components.review_charts import MaturityDonutChart
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.screens.edit_set_menu import EditSetMenu
from learning_app.ui.screens.review_stats_control import ReviewStatsControl


def _seed_definitions_set(file_name: str = "UiAudit_definitions.csv") -> None:
    df = pd.DataFrame(
        [
            {
                WordDefinitions.DEFINITION.value: "a concise test definition",
                WordDefinitions.WORD.value: "concise",
                EXAMPLE_SENTENCE_COLUMN: "Keep it {concise}.",
                StatsColumns.CORRECT_ANSWERS.value: 0,
                StatsColumns.GOOD_ANSWER.value: False,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: False,
                StatsColumns.WORD_TO_LEARN.value: False,
                CHECKS_COLUMN: 0,
            }
        ]
    )
    save_set(df, file_name)
    add_new_file(file_name, "UI Audit", "")


def test_edit_set_menu_buttons_row_wraps_within_form_width():
    """EditSetMenu action row must wrap and track form_width so Swap all never clips on 320/360px."""
    _seed_definitions_set()
    menu = EditSetMenu("UiAudit_definitions.csv", width=265)

    assert menu.buttons_row.wrap is True
    assert menu.buttons_row.width == 265
    assert menu.buttons_row.run_alignment == ft.MainAxisAlignment.CENTER

    metrics = LayoutMetrics(
        viewport_width=360,
        viewport_height=800,
        body_width=313.2,
        form_width=298.8,
        settings_width=288.0,
        content_height=748.0,
        breakpoint="compact",
    )
    menu.apply_layout(metrics)
    assert menu.buttons_row.width == 298.8


def test_maturity_donut_chart_stacks_legend_below_donut_on_narrow_widths():
    """Narrow cards (< 280px inner) must stack donut above legend so labels never break mid-word."""
    maturity = CardMaturityStats(mature_count=1, young_count=1, new_count=0)
    chart = MaturityDonutChart(maturity, width=238)

    wrapper = chart._body.content.controls[0]
    assert wrapper.alignment == ft.Alignment.CENTER
    assert isinstance(wrapper.content, ft.Column), (
        "Expected stacked Column layout on narrow width to avoid mid-word breaks"
    )
    assert wrapper.content.controls[1].width == MaturityDonutChart._MAX_STACKED_LEGEND_WIDTH

    chart.set_width(271)
    stacked_360 = chart._body.content.controls[0].content
    assert isinstance(stacked_360, ft.Column)
    assert stacked_360.controls[1].width == MaturityDonutChart._MAX_STACKED_LEGEND_WIDTH

    # Standard 390px phone (inner ~296px) and desktop stay side-by-side Row
    chart.set_width(296)
    wide_wrapper = chart._body.content.controls[0]
    assert isinstance(wide_wrapper.content, ft.Row)
    assert wide_wrapper.content.width == 296

    chart.set_width(640)
    desktop_wrapper = chart._body.content.controls[0]
    assert isinstance(desktop_wrapper.content, ft.Row)
    assert desktop_wrapper.content.width == MaturityDonutChart._MAX_CONTENT_WIDTH


def test_review_stats_consistency_tiles_keep_equal_height_on_compact_widths():
    """On 360px phones where 2 labels wrap and 1 fits on 1 line, all 3 metric tiles must match height."""
    from types import SimpleNamespace

    prev_page = AppSession._page
    AppSession.set_page(SimpleNamespace(update=lambda: None))
    try:
        stats = ReviewStatsControl(width=298.8)
        compact = LayoutMetrics(
            viewport_width=360,
            viewport_height=800,
            body_width=313.2,
            form_width=298.8,
            settings_width=288.0,
            content_height=748.0,
            breakpoint="compact",
        )
        stats.apply_layout(compact)
        tiles = stats.consistency_tiles_row.controls
        heights = [tile.height for tile in tiles]
        assert all(h is not None and h > 0 for h in heights), f"Expected uniform height on compact, got {heights}"
        assert len(set(heights)) == 1

        standard = LayoutMetrics(
            viewport_width=390,
            viewport_height=844,
            body_width=339.3,
            form_width=323.7,
            settings_width=312.0,
            content_height=792.0,
            breakpoint="compact",
        )
        stats.apply_layout(standard)
        assert all(tile.height is None for tile in stats.consistency_tiles_row.controls)
    finally:
        AppSession.set_page(prev_page)


def test_review_session_reduces_bottom_balance_padding_on_short_screens():
    """Short viewports (< 640px height, e.g. 320x568) must use smaller bottom balance padding."""
    from types import SimpleNamespace

    from learning_app.ui.app_chrome import AppChrome
    from learning_app.ui.route_paths import REVIEW_SESSION_ROUTE
    from learning_app.ui.screens.review_session_control import (
        _HEADER_BALANCE_HEIGHT,
        ReviewSessionControl,
    )

    prev_page = AppSession._page
    prev_appbar = AppChrome._appbar
    prev_bottom = AppChrome._bottom_appbar
    AppChrome._appbar = ft.AppBar()
    AppChrome._bottom_appbar = ft.BottomAppBar()
    page = SimpleNamespace(
        on_keyboard_event=None,
        update=lambda: None,
        show_dialog=lambda _d: None,
        width=320,
        height=568,
        window=SimpleNamespace(width=320, height=568),
        platform=None,
        route=REVIEW_SESSION_ROUTE,
        padding=None,
        views=[],
    )
    AppSession.set_page(page)
    try:
        session = ReviewSessionControl(page=page, width=265.6)
        short = LayoutMetrics(
            viewport_width=320,
            viewport_height=568,
            body_width=278.4,
            form_width=265.6,
            settings_width=256.0,
            content_height=516.0,
            breakpoint="compact",
        )
        session.apply_layout(short)
        assert 0 < session.stage_balance.padding.bottom < 32

        tall = LayoutMetrics(
            viewport_width=360,
            viewport_height=800,
            body_width=313.2,
            form_width=298.8,
            settings_width=288.0,
            content_height=748.0,
            breakpoint="compact",
        )
        session.apply_layout(tall)
        assert session.stage_balance.padding.bottom == _HEADER_BALANCE_HEIGHT
    finally:
        AppSession.set_page(prev_page)
        AppChrome._appbar = prev_appbar
        AppChrome._bottom_appbar = prev_bottom


def test_edit_set_menu_scales_card_fields_on_wide_screens_via_tokens():
    """EditCard fields stay 250px on narrow phones and scale to 2/3 of form_width on wide screens."""
    from types import SimpleNamespace

    import pytest

    from learning_app.ui.components.edit_cards import EditCardDefinitions
    from learning_app.ui.layout_tokens import (
        EDIT_CARD_FIELD_MIN_WIDTH,
        EDIT_CARD_FIELD_WIDTH_RATIO,
    )

    _seed_definitions_set("UiAuditWideFields_definitions.csv")
    menu = EditSetMenu("UiAuditWideFields_definitions.csv", width=298.8)

    card = menu.lv.controls[0]
    assert isinstance(card, EditCardDefinitions)
    assert card.dict_word_fields[WordDefinitions.WORD.value].width == EDIT_CARD_FIELD_MIN_WIDTH
    assert card.example_field.width == EDIT_CARD_FIELD_MIN_WIDTH

    wide = LayoutMetrics(
        viewport_width=1280,
        viewport_height=800,
        body_width=720.0,
        form_width=686.9,
        settings_width=662.1,
        content_height=748.0,
        breakpoint="wide",
    )
    menu.apply_layout(wide)
    expected_wide = pytest.approx(686.9 * EDIT_CARD_FIELD_WIDTH_RATIO)
    assert card.dict_word_fields[WordDefinitions.WORD.value].width == expected_wide
    assert card.dict_word_fields[WordDefinitions.DEFINITION.value].width == expected_wide
    assert card.example_field.width == expected_wide
    assert card.example_help.width == expected_wide
    assert card.example_preview.width == expected_wide

    # Newly added cards via '+' inherit the active responsive field width
    menu.update = lambda: None
    menu.on_add_click(SimpleNamespace(page=SimpleNamespace(show_dialog=lambda _d: None)))
    added_card = menu.lv.controls[-2]
    assert isinstance(added_card, EditCardDefinitions)
    assert added_card.dict_word_fields[WordDefinitions.WORD.value].width == expected_wide

    # Resizing back to 360px phone restores EDIT_CARD_FIELD_MIN_WIDTH
    narrow = LayoutMetrics(
        viewport_width=360,
        viewport_height=800,
        body_width=313.2,
        form_width=298.8,
        settings_width=288.0,
        content_height=748.0,
        breakpoint="compact",
    )
    menu.apply_layout(narrow)
    assert card.dict_word_fields[WordDefinitions.WORD.value].width == EDIT_CARD_FIELD_MIN_WIDTH
    assert added_card.example_field.width == EDIT_CARD_FIELD_MIN_WIDTH


def test_review_session_scales_long_definition_font_on_narrow_screens():
    """Long definitions (> 80 chars) on narrow phones (< 290px form_width) drop from TITLE_LARGE to 18px."""
    from types import SimpleNamespace

    from learning_app.ui.app_chrome import AppChrome
    from learning_app.ui.route_paths import REVIEW_SESSION_ROUTE
    from learning_app.ui.screens.review_session_control import ReviewSessionControl

    long_def = (
        "A deliberately long definition exceeding eighty characters so that narrow phone "
        "screens scale its font down to keep Show answer visible above the fold."
    )
    df = pd.DataFrame(
        [
            {
                WordDefinitions.DEFINITION.value: long_def,
                WordDefinitions.WORD.value: "succinct",
                EXAMPLE_SENTENCE_COLUMN: "",
                StatsColumns.CORRECT_ANSWERS.value: 2,
                StatsColumns.GOOD_ANSWER.value: True,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
                StatsColumns.WORD_TO_LEARN.value: False,
                CHECKS_COLUMN: 2,
            }
        ]
    )
    save_set(df, "LongDef_definitions.csv")
    add_new_file("LongDef_definitions.csv", "Long Def", "")

    prev_page = AppSession._page
    prev_appbar = AppChrome._appbar
    prev_bottom = AppChrome._bottom_appbar
    AppChrome._appbar = ft.AppBar()
    AppChrome._bottom_appbar = ft.BottomAppBar()
    page = SimpleNamespace(
        on_keyboard_event=None,
        update=lambda: None,
        show_dialog=lambda _d: None,
        width=320,
        height=568,
        window=SimpleNamespace(width=320, height=568),
        platform=None,
        route=REVIEW_SESSION_ROUTE,
        padding=None,
        views=[],
    )
    AppSession.set_page(page)
    try:
        session = ReviewSessionControl(page=page, width=265.6)
        narrow_def = session.card_body.controls[1]
        assert isinstance(narrow_def, ft.Text)
        assert narrow_def.size == 18

        wide = LayoutMetrics(
            viewport_width=390,
            viewport_height=844,
            body_width=339.3,
            form_width=323.7,
            settings_width=312.0,
            content_height=792.0,
            breakpoint="compact",
        )
        session.apply_layout(wide)
        wide_def = session.card_body.controls[1]
        assert isinstance(wide_def, ft.Text)
        assert wide_def.theme_style == ft.TextThemeStyle.TITLE_LARGE
    finally:
        AppSession.set_page(prev_page)
        AppChrome._appbar = prev_appbar
        AppChrome._bottom_appbar = prev_bottom
