"""Known hint and desktop-only learn-session shortcut bar."""

from types import SimpleNamespace

import flet as ft
import pandas as pd
import pytest

from learning_app.data.app_data import AppData, generate_empty_files_data, save_set
from learning_app.data.constants import (
    CHECKS_COLUMN,
    STREAK_COLUMN,
    PartsOfSpeech,
    StatsColumns,
    WordDefinitions,
)
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.components.base_word_field import KNOWN_HINT_TEXT, known_hint_color
from learning_app.ui.keyboard_shortcuts import reset_ctrl_enter_actions_for_tests
from learning_app.ui.layout_metrics import is_mobile_platform
from learning_app.ui.learn_preferences import LearnPreferences
from learning_app.ui.tts_preferences import TtsPreferences


@pytest.fixture
def restore_flags():
    retry = LearnPreferences.retry_until_correct
    auto_speak = TtsPreferences.auto_speak_definitions
    theme = AppTheme.theme_mode
    yield
    LearnPreferences.retry_until_correct = retry
    TtsPreferences.auto_speak_definitions = auto_speak
    AppTheme.theme_mode = theme
    reset_ctrl_enter_actions_for_tests()


@pytest.fixture
def silent_flet_updates(monkeypatch):
    monkeypatch.setattr("flet.Control.update", lambda self: None, raising=False)


def _save_definition(file_name: str = "known_hint_definitions.csv") -> str:
    generate_empty_files_data()
    save_set(
        pd.DataFrame(
            {
                WordDefinitions.DEFINITION.value: ["to stay with a decision"],
                WordDefinitions.WORD.value: ["keep"],
                StatsColumns.CORRECT_ANSWERS.value: [0],
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [False],
                StatsColumns.GOOD_ANSWER.value: [False],
                StatsColumns.WORD_TO_LEARN.value: [False],
                CHECKS_COLUMN: [0],
            }
        ),
        file_name,
    )
    return file_name


def _mark(screen, *, good, in_a_row, to_learn, streak, checks=1, correct=1):
    idx = screen.words.words.index[0]
    frame = screen.words.words
    frame.at[idx, StatsColumns.GOOD_ANSWER.value] = good
    frame.at[idx, StatsColumns.GOOD_ANSWERS_IN_A_ROW.value] = in_a_row
    frame.at[idx, StatsColumns.WORD_TO_LEARN.value] = to_learn
    frame.at[idx, STREAK_COLUMN] = streak
    frame.at[idx, CHECKS_COLUMN] = checks
    frame.at[idx, StatsColumns.CORRECT_ANSWERS.value] = correct


def _start_definitions(file_name: str, page=None):
    from learning_app.ui.components.word_definition_field import WordDefinitionField

    TtsPreferences.auto_speak_definitions = False
    LearnPreferences.retry_until_correct = True
    screen = WordDefinitionField(file_name, page=page, session=True)
    screen.start()
    return screen


def test_is_mobile_platform_is_android_and_ios_only():
    android = SimpleNamespace(platform=ft.PagePlatform.ANDROID)
    ios = SimpleNamespace(platform=ft.PagePlatform.IOS)
    linux = SimpleNamespace(platform=ft.PagePlatform.LINUX)
    assert is_mobile_platform(android) is True
    assert is_mobile_platform(ios) is True
    assert is_mobile_platform(linux) is False
    assert is_mobile_platform(None) is False


def test_one_correct_from_known_follows_streak_rule(isolated_csv_dir, restore_flags):
    file_name = _save_definition()
    data = AppData(file_name)
    idx = data.current_word_index

    def set_state(*, good, in_a_row, to_learn, streak, checks, correct):
        data.words.at[idx, StatsColumns.GOOD_ANSWER.value] = good
        data.words.at[idx, StatsColumns.GOOD_ANSWERS_IN_A_ROW.value] = in_a_row
        data.words.at[idx, StatsColumns.WORD_TO_LEARN.value] = to_learn
        data.words.at[idx, STREAK_COLUMN] = streak
        data.words.at[idx, CHECKS_COLUMN] = checks
        data.words.at[idx, StatsColumns.CORRECT_ANSWERS.value] = correct

    set_state(good=False, in_a_row=False, to_learn=False, streak=0, checks=0, correct=0)
    assert data.is_one_correct_from_known() is False

    set_state(good=False, in_a_row=False, to_learn=True, streak=0, checks=1, correct=0)
    assert data.is_one_correct_from_known() is False

    set_state(good=True, in_a_row=False, to_learn=False, streak=1, checks=1, correct=1)
    assert data.is_one_correct_from_known() is True

    set_state(good=True, in_a_row=False, to_learn=True, streak=1, checks=2, correct=1)
    assert data.is_one_correct_from_known() is False

    set_state(good=True, in_a_row=True, to_learn=True, streak=2, checks=3, correct=2)
    assert data.is_one_correct_from_known() is True

    set_state(good=True, in_a_row=True, to_learn=False, streak=2, checks=2, correct=2)
    assert data.is_one_correct_from_known() is False


def test_known_hint_shows_before_check_and_hides_after(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    AppTheme.theme_mode = ft.ThemeMode.LIGHT
    screen = _start_definitions(_save_definition())
    _mark(screen, good=True, in_a_row=False, to_learn=False, streak=1)
    screen._refresh_session_chrome()

    assert screen._session_body.controls[0] is screen.known_hint
    assert screen.known_hint.visible is True
    assert screen.known_hint.value == KNOWN_HINT_TEXT
    assert screen.known_hint.color == ft.Colors.BLUE_700
    assert screen.known_hint.color == known_hint_color()
    assert screen._shortcut_footer in screen.controls
    assert screen._enter_hint_label.value == "Check"
    assert screen._speak_hint.visible is False

    screen.word.value = "keep"
    screen.on_check_click(SimpleNamespace())
    assert screen._get_check_button_text() == "Next"
    assert screen.known_hint.visible is False
    assert screen._enter_hint_label.value == "Next"
    assert screen._speak_hint.visible is True

    AppTheme.theme_mode = ft.ThemeMode.DARK
    screen._refresh_session_chrome()
    assert screen.known_hint.color == ft.Colors.BLUE_300


def test_known_hint_stays_hidden_when_two_answers_remain(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    screen = _start_definitions(_save_definition("relearning_definitions.csv"))
    _mark(
        screen,
        good=True,
        in_a_row=False,
        to_learn=True,
        streak=1,
        checks=2,
        correct=1,
    )
    screen._refresh_session_chrome()
    assert screen.known_hint.visible is False


def test_mobile_session_omits_shortcuts(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    page = SimpleNamespace(platform=ft.PagePlatform.ANDROID, on_keyboard_event=None)
    screen = _start_definitions(_save_definition("mobile_definitions.csv"), page=page)
    _mark(screen, good=True, in_a_row=False, to_learn=False, streak=1)
    screen._refresh_session_chrome()

    assert screen.known_hint.visible is True
    assert screen.known_hint.color == known_hint_color()
    assert screen._shortcut_footer not in screen.controls
    assert screen.checkButton.tooltip is None
    assert screen.speakButton.tooltip == "Pronounce word"

    screen.did_mount()
    assert screen._ctrl_enter_registered is False
    assert screen._ctrl_s_registered is False


def test_words_session_shows_hint_without_speak_shortcut(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    from learning_app.ui.components.word_fields import WordFields

    generate_empty_files_data()
    save_set(
        pd.DataFrame(
            {
                PartsOfSpeech.VERB.value: ["keep"],
                PartsOfSpeech.PERSON.value: ["keeper"],
                PartsOfSpeech.THING.value: ["keeping"],
                PartsOfSpeech.ADJECTIVE.value: ["kept"],
                PartsOfSpeech.ADVERB.value: ["keepingly"],
                StatsColumns.CORRECT_ANSWERS.value: [0],
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [False],
                StatsColumns.GOOD_ANSWER.value: [False],
                StatsColumns.WORD_TO_LEARN.value: [False],
                CHECKS_COLUMN: [0],
            }
        ),
        "known_hint_words.csv",
    )
    LearnPreferences.retry_until_correct = True
    page = SimpleNamespace(platform=ft.PagePlatform.WINDOWS, on_keyboard_event=None)
    screen = WordFields("known_hint_words.csv", page=page, session=True)
    _mark(screen, good=True, in_a_row=True, to_learn=True, streak=2, checks=3, correct=2)
    screen.start()

    assert screen.known_hint.visible is True
    assert screen._session_body.controls[0] is screen.known_hint
    assert screen._shortcut_footer in screen.controls
    assert screen._speak_hint.visible is False
    assert screen.checkButton.tooltip == "Ctrl+Enter"
