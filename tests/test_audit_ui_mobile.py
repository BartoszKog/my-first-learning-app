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
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.screens.edit_set_menu import EditSetMenu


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
