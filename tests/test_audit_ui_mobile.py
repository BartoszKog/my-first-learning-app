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

    chart.set_width(271)
    assert isinstance(chart._body.content.controls[0].content, ft.Column)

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
