"""Theme border width is chosen when a control is created, not on a later mount."""

import flet as ft
import pandas as pd
import pytest

from learning_app.data.constants import StatsColumns, WordDefinitions
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.components.controls import WordField
from learning_app.ui.components.learning_charts import (
    RETRY_COLOR_DARK,
    RETRY_COLOR_LIGHT,
)
from learning_app.ui.screens.word_list_menu import BORDERS, WordContainer


@pytest.fixture
def restore_theme_mode():
    theme_mode = AppTheme.theme_mode
    yield
    AppTheme.theme_mode = theme_mode


def _row(*, good: bool, in_a_row: bool, to_learn: bool = False) -> pd.Series:
    return pd.Series(
        {
            WordDefinitions.DEFINITION.value: "control someone",
            WordDefinitions.WORD.value: "keep SB in line",
            StatsColumns.CORRECT_ANSWERS.value: 0,
            StatsColumns.GOOD_ANSWER.value: good,
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: in_a_row,
            StatsColumns.WORD_TO_LEARN.value: to_learn,
        }
    )


def _widths(border: ft.Border) -> set[float]:
    return {border.top.width, border.bottom.width, border.left.width, border.right.width}


def test_word_card_uses_the_new_theme_width_on_the_first_build(restore_theme_mode):
    AppTheme.theme_mode = ft.ThemeMode.DARK
    dark_card = WordContainer(_row(good=False, in_a_row=False), 250)
    assert _widths(dark_card.border) == {1.5}
    assert dark_card.border.top.color == ft.Colors.BLUE_GREY_700
    assert dark_card.border is not BORDERS["To learn"]

    AppTheme.theme_mode = ft.ThemeMode.LIGHT
    light_card = WordContainer(_row(good=False, in_a_row=False), 250)
    assert _widths(light_card.border) == {3}
    assert _widths(dark_card.border) == {1.5}
    assert _widths(BORDERS["To learn"]) == {1.5}

    AppTheme.theme_mode = ft.ThemeMode.DARK
    next_dark_card = WordContainer(_row(good=True, in_a_row=True), 250)
    assert _widths(next_dark_card.border) == {1.5}
    assert next_dark_card.border.top.color == ft.Colors.GREEN_ACCENT_700
    assert _widths(light_card.border) == {3}


def test_five_state_cards_share_orange_for_learning_and_one_step_left(restore_theme_mode):
    AppTheme.theme_mode = ft.ThemeMode.LIGHT
    one_step = WordContainer(_row(good=True, in_a_row=False, to_learn=False), 250)
    learning = WordContainer(_row(good=True, in_a_row=False, to_learn=True), 250)
    retry = WordContainer(_row(good=False, in_a_row=False, to_learn=True), 250)
    known = WordContainer(_row(good=True, in_a_row=True, to_learn=False), 250)
    to_learn = WordContainer(_row(good=False, in_a_row=False, to_learn=False), 250)

    for card in (one_step, learning, retry, known, to_learn):
        assert _widths(card.border) == {3}

    # 1 step left shares the orange Learning border so users cannot peek at 1-step cards.
    assert one_step.border.top.color == ft.Colors.ORANGE_700
    assert learning.border.top.color == ft.Colors.ORANGE_700
    assert retry.border.top.color == RETRY_COLOR_LIGHT
    assert known.border.top.color == ft.Colors.GREEN_ACCENT_700
    assert to_learn.border.top.color == ft.Colors.BLUE_GREY_500
    assert len({c.border.top.color for c in (one_step, learning, retry, known, to_learn)}) == 4
    assert learning.border is not BORDERS["Learning"]
    assert one_step.border is not BORDERS["1 step left"]

    AppTheme.theme_mode = ft.ThemeMode.DARK
    dark_one_step = WordContainer(_row(good=True, in_a_row=False, to_learn=False), 250)
    dark_learning = WordContainer(_row(good=True, in_a_row=False, to_learn=True), 250)
    dark_retry = WordContainer(_row(good=False, in_a_row=False, to_learn=True), 250)
    assert dark_one_step.border.top.color == ft.Colors.ORANGE_400
    assert dark_learning.border.top.color == ft.Colors.ORANGE_400
    assert dark_retry.border.top.color == RETRY_COLOR_DARK


def test_answer_border_width_follows_the_theme_before_mount(restore_theme_mode):
    AppTheme.theme_mode = ft.ThemeMode.LIGHT
    light_field = WordField(label="Verb")
    light_field.update = lambda: None
    assert light_field.width_border_indicator == 3
    light_field.set_green_border()
    green = light_field.border[ft.ControlState.DEFAULT]
    assert green.side.width == 3
    assert green.side.color == ft.Colors.GREEN

    AppTheme.theme_mode = ft.ThemeMode.DARK
    dark_field = WordField(label="Verb")
    dark_field.update = lambda: None
    assert dark_field.width_border_indicator == 1
    assert light_field.width_border_indicator == 3
    dark_field.set_red_border()
    red = dark_field.border[ft.ControlState.DEFAULT]
    assert red.side.width == 1
    assert red.side.color == ft.Colors.RED
    assert light_field.border[ft.ControlState.FOCUSED].side.width == 3


def test_app_theme_hides_scrollbars_only_on_mobile_platforms():
    from types import SimpleNamespace

    from learning_app.app import build_app_theme

    for mobile_platform in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS):
        theme = build_app_theme(SimpleNamespace(platform=mobile_platform))
        assert theme.scrollbar_theme is not None
        assert theme.scrollbar_theme.thickness == 0
        assert theme.scrollbar_theme.thumb_visibility is False
        assert theme.scrollbar_theme.track_visibility is False
        assert theme.scrollbar_theme.thumb_color == ft.Colors.TRANSPARENT
        assert theme.scrollbar_theme.interactive is False

    for desktop_platform in (
        ft.PagePlatform.WINDOWS,
        ft.PagePlatform.LINUX,
        ft.PagePlatform.MACOS,
        None,
    ):
        theme = build_app_theme(SimpleNamespace(platform=desktop_platform))
        assert theme.scrollbar_theme is None
