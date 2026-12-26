"""Tests for close-typo detection, orange field state, and Count as correct override."""

from fractions import Fraction
from types import SimpleNamespace

import flet as ft
import pandas as pd
import pytest

from learning_app.data.answer_diff import (
    damerau_levenshtein_distance,
    is_close_typo,
    max_typo_distance,
)
from learning_app.data.app_data import generate_empty_files_data, load_set, save_set
from learning_app.data.constants import (
    CHECKS_COLUMN,
    EXAMPLE_SENTENCE_COLUMN,
    PartsOfSpeech,
    StatsColumns,
    WordDefinitions,
)
from learning_app.data.example_sentence import closest_gap_typo
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.components.controls import WordField, close_border_color
from learning_app.ui.learn_preferences import LearnPreferences
from learning_app.ui.tts_preferences import TtsPreferences


@pytest.fixture
def silent_flet_updates(monkeypatch):
    monkeypatch.setattr("flet.Control.update", lambda self: None, raising=False)


@pytest.fixture
def restore_flags():
    retry = LearnPreferences.retry_until_correct
    example_mode = LearnPreferences.example_mode
    auto_speak = TtsPreferences.auto_speak_definitions
    theme = AppTheme.theme_mode
    yield
    LearnPreferences.retry_until_correct = retry
    LearnPreferences.example_mode = example_mode
    TtsPreferences.auto_speak_definitions = auto_speak
    AppTheme.theme_mode = theme


def _stats_row(file_name: str, row_index: int = 0) -> pd.Series:
    return load_set(file_name).loc[row_index]


def _border_color(field: WordField):
    border = field.border
    if isinstance(border, dict):
        border = border.get(ft.ControlState.DEFAULT)
    return getattr(getattr(border, "side", None), "color", None)


def _feedback_text(field: WordField) -> str:
    if field.feedback.spans:
        return "".join(span.text for span in field.feedback.spans)
    return field.feedback.value or ""


def _save_definition_set(
    file_name: str = "close_definitions.csv",
    *,
    word: str = "receive",
    definition: str = "to get something",
    example: str | None = None,
) -> str:
    generate_empty_files_data()
    data = {
        WordDefinitions.DEFINITION.value: [definition],
        WordDefinitions.WORD.value: [word],
        StatsColumns.CORRECT_ANSWERS.value: [0],
        StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [False],
        StatsColumns.GOOD_ANSWER.value: [False],
        StatsColumns.WORD_TO_LEARN.value: [False],
    }
    if example is not None:
        data[EXAMPLE_SENTENCE_COLUMN] = [example]
    save_set(pd.DataFrame(data), file_name)
    return file_name


def _fake_page():
    return SimpleNamespace(run_task=lambda *args: None)


def _start_definition_session(
    file_name: str,
    *,
    retry: bool = True,
    example_mode: str = "hint",
):
    from learning_app.ui.components.word_definition_field import WordDefinitionField

    LearnPreferences.retry_until_correct = retry
    LearnPreferences.example_mode = example_mode
    TtsPreferences.auto_speak_definitions = False
    screen = WordDefinitionField(file_name, page=_fake_page(), session=True)
    screen.start()
    return screen


def _save_words_set(
    file_name: str = "close_words.csv",
    *,
    adverb: str | None = None,
) -> str:
    generate_empty_files_data()
    save_set(
        pd.DataFrame(
            {
                PartsOfSpeech.VERB.value: ["receive"],
                PartsOfSpeech.PERSON.value: ["receiver"],
                PartsOfSpeech.THING.value: ["reception"],
                PartsOfSpeech.ADJECTIVE.value: ["receptive"],
                PartsOfSpeech.ADVERB.value: [adverb],
                StatsColumns.CORRECT_ANSWERS.value: [0],
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [False],
                StatsColumns.GOOD_ANSWER.value: [False],
                StatsColumns.WORD_TO_LEARN.value: [False],
            }
        ),
        file_name,
    )
    return file_name


def _start_words_session(file_name: str, *, retry: bool = True):
    from learning_app.ui.components.word_fields import WordFields

    LearnPreferences.retry_until_correct = retry
    TtsPreferences.auto_speak_definitions = False
    screen = WordFields(file_name, page=_fake_page(), session=True)
    screen.start()
    return screen


# --- Pure typo-distance tests ---


def test_damerau_levenshtein_counts_adjacent_transposition_as_one():
    assert damerau_levenshtein_distance("receive", "receive") == 0
    assert damerau_levenshtein_distance("recieve", "receive") == 1
    assert damerau_levenshtein_distance("freind", "friend") == 1
    assert damerau_levenshtein_distance("aple", "apple") == 1
    assert damerau_levenshtein_distance("tommorow", "tomorrow") == 2


def test_max_typo_distance_scales_with_target_length():
    assert max_typo_distance("go") == 0
    assert max_typo_distance("cat") == 0
    assert max_typo_distance("word") == 1
    assert max_typo_distance("friend") == 1
    assert max_typo_distance("receive") == 2
    assert max_typo_distance("receptive123") == 2
    assert max_typo_distance("accommodation") == 3


def test_is_close_typo_rules_and_slash_alternatives():
    assert is_close_typo("receive", "receive") is False
    assert is_close_typo("  ", "receive") is False
    # 1-3 character words do not tolerate typos.
    assert is_close_typo("on", "in") is False
    assert is_close_typo("car", "cat") is False
    # 4-6 character words allow 1 edit.
    assert is_close_typo("aple", "apple") is True
    assert is_close_typo("freind", "friend") is True
    assert is_close_typo("frnd", "friend") is False
    # 7-12 character words allow up to 2 edits.
    assert is_close_typo("recieve", "receive") is True
    assert is_close_typo("tommorow", "tomorrow") is True
    assert is_close_typo("banana", "receive") is False
    # 13+ character phrases allow up to 3 edits.
    assert is_close_typo("acomodation", "accommodation") is True
    # Slash alternatives.
    assert is_close_typo("gose", "go / goes / went") is True
    assert is_close_typo("go / gose", "go / goes / went") is True
    assert is_close_typo("gose / wnt", "go / goes / went") is True
    assert is_close_typo("go / went", "go / goes / went") is False
    assert is_close_typo("go / banana", "go / goes / went") is False
    assert is_close_typo("go / ", "go / goes / went") is False


def test_closest_gap_typo_detects_near_miss_and_ignores_exact():
    example = "I {keep/keeps} him {in line}."
    assert closest_gap_typo("kep in line", example) == "keep in line"
    assert closest_gap_typo("keeps, in lin", example) == "keeps in line"
    assert closest_gap_typo("keep in line", example) is None
    assert closest_gap_typo("banana", example) is None
    assert closest_gap_typo("   ", example) is None


# --- WordField visual state tests ---


def test_word_field_close_answer_uses_theme_orange_border(restore_flags, silent_flet_updates):
    AppTheme.theme_mode = ft.ThemeMode.LIGHT
    light_field = WordField(label="Answer", read_only=False)
    light_field.value = "recieve"
    light_field.indicate_close_answer("receive")
    assert _border_color(light_field) == ft.Colors.ORANGE_700
    assert _border_color(light_field) == close_border_color()
    assert light_field.is_indicated_close() is True
    assert light_field.is_indicated_correct() is False
    assert light_field.feedback.visible is True
    assert "Your answer: " in _feedback_text(light_field)

    AppTheme.theme_mode = ft.ThemeMode.DARK
    dark_field = WordField(label="Answer", read_only=False)
    dark_field.value = "recieve"
    dark_field.indicate_close_answer("receive")
    assert _border_color(dark_field) == ft.Colors.AMBER_400
    assert _border_color(dark_field) == close_border_color()

    dark_field.reset()
    assert dark_field.is_indicated_close() is False
    assert dark_field.feedback.visible is False


# --- WordDefinitionField session tests ---


def test_definition_close_typo_accept_marks_card_correct(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    AppTheme.theme_mode = ft.ThemeMode.LIGHT
    file_name = _save_definition_set(word="receive")
    screen = _start_definition_session(file_name, retry=True)

    screen.word.value = "recieve"
    screen.on_check_click(SimpleNamespace())

    assert screen._get_check_button_text() == "Next"
    assert screen.accept_button.visible is True
    assert screen.word.is_indicated_close() is True
    assert _border_color(screen.word) == ft.Colors.ORANGE_700
    assert screen._speak_unlocked is True
    # Grading is deferred until the user chooses Next or Count as correct.
    assert screen.pb.current_qty == 0
    stats = _stats_row(file_name)
    assert int(stats[CHECKS_COLUMN]) == 0
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 0

    screen.on_accept_close_click(SimpleNamespace())

    assert screen.accept_button.visible is False
    assert screen.pb.current_qty == 1
    assert screen.words.it_is_not_last_index_of_group() is False
    stats = _stats_row(file_name)
    assert int(stats[CHECKS_COLUMN]) == 1
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 1
    assert bool(stats[StatsColumns.GOOD_ANSWER.value]) is True
    assert bool(stats[StatsColumns.WORD_TO_LEARN.value]) is False


def test_definition_close_typo_next_counts_wrong_and_requeues(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set(word="receive")
    screen = _start_definition_session(file_name, retry=True)

    screen.word.value = "recieve"
    screen.on_check_click(SimpleNamespace())
    assert screen.accept_button.visible is True
    assert int(_stats_row(file_name)[CHECKS_COLUMN]) == 0

    # Clicking Next (or Ctrl+Enter) rejects the close typo as a mistake.
    screen.on_check_click(SimpleNamespace())

    assert screen._get_check_button_text() == "Check"
    assert screen.accept_button.visible is False
    assert screen.pb.current_qty == 0
    assert screen.word.value == ""
    stats = _stats_row(file_name)
    assert int(stats[CHECKS_COLUMN]) == 1
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 0
    assert bool(stats[StatsColumns.WORD_TO_LEARN.value]) is True


def test_definition_leaving_before_deciding_does_not_write_stats(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set(word="receive")
    screen = _start_definition_session(file_name, retry=True)

    screen.word.value = "recieve"
    screen.on_check_click(SimpleNamespace())
    assert screen.accept_button.visible is True

    screen.will_unmount()

    assert screen.accept_button.visible is False
    assert int(_stats_row(file_name)[CHECKS_COLUMN]) == 0


def test_definition_deferred_retry_close_typo_does_not_overwrite_stats(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set(word="receive")
    screen = _start_definition_session(file_name, retry=True)

    # First attempt: clearly wrong -> graded immediately and re-queued.
    screen.word.value = "banana"
    screen.on_check_click(SimpleNamespace())
    assert screen.accept_button.visible is False
    assert int(_stats_row(file_name)[CHECKS_COLUMN]) == 1
    assert int(_stats_row(file_name)[StatsColumns.CORRECT_ANSWERS.value]) == 0

    screen.on_check_click(SimpleNamespace())
    # Retry attempt: close typo -> Count as correct finishes the card without changing DB stats.
    screen.word.value = "recieve"
    screen.on_check_click(SimpleNamespace())
    assert screen.accept_button.visible is True
    screen.on_accept_close_click(SimpleNamespace())

    assert screen.pb.current_qty == 1
    stats = _stats_row(file_name)
    assert int(stats[CHECKS_COLUMN]) == 1
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 0
    assert bool(stats[StatsColumns.WORD_TO_LEARN.value]) is True


def test_definition_hint_gap_close_typo_diffs_against_gap_and_can_be_accepted(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set(
        "gap_close_definitions.csv",
        word="keep SB in line",
        definition="control someone",
        example="I {keep/keeps} him {in line}.",
    )
    screen = _start_definition_session(file_name, retry=True, example_mode="hint")

    screen.word.value = "kep in line"
    screen.on_check_click(SimpleNamespace())

    assert screen.word.is_indicated_close() is True
    assert screen.word.value == "keep SB in line"
    assert screen.accept_button.visible is True
    assert "SB" not in _feedback_text(screen.word)

    screen.on_accept_close_click(SimpleNamespace())
    assert screen.pb.current_qty == 1
    assert int(_stats_row(file_name)[StatsColumns.CORRECT_ANSWERS.value]) == 1


def test_definition_after_check_does_not_treat_gap_typo_as_close(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set(
        "gap_after_check_definitions.csv",
        word="keep SB in line",
        definition="control someone",
        example="I {keep/keeps} him {in line}.",
    )
    screen = _start_definition_session(file_name, retry=True, example_mode="after_check")

    screen.word.value = "kep in line"
    screen.on_check_click(SimpleNamespace())

    assert screen.word.is_indicated_close() is False
    assert screen.accept_button.visible is False
    assert int(_stats_row(file_name)[CHECKS_COLUMN]) == 1


# --- WordFields whole-card session tests ---


def test_words_whole_card_close_typo_accept_completes_card(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_words_set("accept_words.csv")
    screen = _start_words_session(file_name, retry=True)

    screen.verbWord.value = "receive"
    screen.nounPersonWord.value = "reciever"  # close typo
    screen.nounThingWord.value = "reception"
    screen.adjWord.value = "receptive"
    screen.on_check_click(SimpleNamespace())

    assert screen.accept_button.visible is True
    assert screen.verbWord.is_indicated_correct() is True
    assert screen.nounPersonWord.is_indicated_close() is True
    assert screen.pb.current_qty == 0
    assert int(_stats_row(file_name)[CHECKS_COLUMN]) == 0

    screen.on_accept_close_click(SimpleNamespace())

    assert screen.accept_button.visible is False
    assert screen.pb.current_qty == 1
    stats = _stats_row(file_name)
    assert int(stats[CHECKS_COLUMN]) == 1
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 1
    assert bool(stats[StatsColumns.GOOD_ANSWER.value]) is True


def test_words_whole_card_close_typo_next_requeues_only_close_fields(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_words_set("reject_words.csv")
    screen = _start_words_session(file_name, retry=True)

    screen.verbWord.value = "receive"
    screen.nounPersonWord.value = "reciever"  # close typo
    screen.nounThingWord.value = "reception"
    screen.adjWord.value = "receptive"
    screen.on_check_click(SimpleNamespace())
    assert screen.accept_button.visible is True

    # Clicking Next rejects the close typo -> 3/4 credited, card re-queued with 3 green fields locked.
    screen.on_check_click(SimpleNamespace())

    assert screen._get_check_button_text() == "Check"
    assert screen.accept_button.visible is False
    assert screen.pb.current_qty == Fraction(3, 4)
    assert screen.verbWord.is_indicated_correct() is True
    assert screen.nounThingWord.is_indicated_correct() is True
    assert screen.adjWord.is_indicated_correct() is True
    assert screen.nounPersonWord.value == ""
    assert screen.nounPersonWord.read_only is False
    stats = _stats_row(file_name)
    assert int(stats[CHECKS_COLUMN]) == 1
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 0

    # On retry, making a close typo again and clicking Count as correct finishes the final 1/4.
    screen.nounPersonWord.value = "reciever"
    screen.on_check_click(SimpleNamespace())
    assert screen.accept_button.visible is True
    screen.on_accept_close_click(SimpleNamespace())

    assert screen.pb.current_qty == 1
    assert int(_stats_row(file_name)[CHECKS_COLUMN]) == 1
    assert int(_stats_row(file_name)[StatsColumns.CORRECT_ANSWERS.value]) == 0


def test_words_with_any_wrong_field_does_not_offer_close_override(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_words_set("mixed_wrong_words.csv")
    screen = _start_words_session(file_name, retry=True)

    screen.verbWord.value = "receive"
    screen.nounPersonWord.value = "reciever"  # close typo
    screen.nounThingWord.value = ""  # wrong (blank)
    screen.adjWord.value = "receptive"
    screen.on_check_click(SimpleNamespace())

    assert screen.accept_button.visible is False
    assert screen.nounPersonWord.is_indicated_close() is False
    assert _border_color(screen.nounPersonWord) == ft.Colors.RED
    assert screen.pb.current_qty == Fraction(2, 4)
    assert int(_stats_row(file_name)[CHECKS_COLUMN]) == 1


def test_words_close_typo_with_retry_off_advances_full_progress(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_words_set("retry_off_words.csv")
    screen = _start_words_session(file_name, retry=False)

    screen.verbWord.value = "receive"
    screen.nounPersonWord.value = "reciever"
    screen.nounThingWord.value = "reception"
    screen.adjWord.value = "receptive"
    screen.on_check_click(SimpleNamespace())
    assert screen.accept_button.visible is True

    screen.on_check_click(SimpleNamespace())
    assert screen.pb.current_qty == 1
    stats = _stats_row(file_name)
    assert int(stats[CHECKS_COLUMN]) == 1
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 0


def test_ctrl_shift_enter_accepts_close_typo_and_toggles_footer_hint(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    from learning_app.ui.components.word_definition_field import WordDefinitionField
    from learning_app.ui.keyboard_shortcuts import reset_ctrl_enter_actions_for_tests

    generate_empty_files_data()
    file_name = "shortcut_close_definitions.csv"
    save_set(
        pd.DataFrame(
            {
                WordDefinitions.DEFINITION.value: ["to get something", "to keep safe"],
                WordDefinitions.WORD.value: ["receive", "protect"],
                StatsColumns.CORRECT_ANSWERS.value: [0, 0],
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [False, False],
                StatsColumns.GOOD_ANSWER.value: [False, False],
                StatsColumns.WORD_TO_LEARN.value: [False, False],
            }
        ),
        file_name,
    )
    LearnPreferences.retry_until_correct = True
    TtsPreferences.auto_speak_definitions = False
    focused = []
    page = SimpleNamespace(
        platform=ft.PagePlatform.WINDOWS,
        on_keyboard_event=None,
        run_task=lambda fn, *args: focused.append(fn),
    )
    screen = WordDefinitionField(file_name, page=page, session=True)
    screen.did_mount()

    try:
        assert screen.accept_button.tooltip == "Ctrl+Shift+Enter"
        assert screen._accept_hint.visible is False
        # No-op before Check.
        page.on_keyboard_event(
            SimpleNamespace(key="Enter", ctrl=True, meta=False, shift=True, alt=False, page=page)
        )
        assert screen._get_check_button_text() == "Check"

        first_idx = screen.words.current_word_index
        expected = screen.words.get_current_row()[WordDefinitions.WORD.value]
        typo = "recieve" if expected == "receive" else "protct"
        screen.word.value = typo
        screen.on_check_click(SimpleNamespace())

        assert screen.accept_button.visible is True
        assert screen._accept_hint.visible is True

        page.on_keyboard_event(
            SimpleNamespace(key="Enter", ctrl=True, meta=False, shift=True, alt=False, page=page)
        )

        assert screen._get_check_button_text() == "Check"
        assert screen.accept_button.visible is False
        assert screen._accept_hint.visible is False
        assert screen.pb.current_qty == 1
        assert int(_stats_row(file_name, row_index=first_idx)[StatsColumns.CORRECT_ANSWERS.value]) == 1
        assert focused and focused[-1] == screen.word.focus
    finally:
        screen.will_unmount()
        reset_ctrl_enter_actions_for_tests()


def test_mobile_hides_accept_shortcut_hint_and_tooltip(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    from learning_app.ui.components.word_definition_field import WordDefinitionField

    file_name = _save_definition_set("mobile_close_definitions.csv", word="receive")
    LearnPreferences.retry_until_correct = True
    TtsPreferences.auto_speak_definitions = False
    page = SimpleNamespace(
        platform=ft.PagePlatform.ANDROID,
        on_keyboard_event=None,
        run_task=lambda *args: None,
    )
    screen = WordDefinitionField(file_name, page=page, session=True)
    screen.start()
    screen.word.value = "recieve"
    screen.on_check_click(SimpleNamespace())

    assert screen.accept_button.visible is True
    assert screen.accept_button.tooltip is None
    assert screen._accept_hint.visible is False


def test_definition_close_typo_prefers_closer_gap_target_for_diff(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set(
        "closer_gap_definitions.csv",
        word="keep in line",
        definition="control someone",
        example="She {keeps} him {in line}.",
    )
    screen = _start_definition_session(file_name, retry=True, example_mode="hint")

    # "keps in line" is 1 edit from gap "keeps in line" and 2 edits from word "keep in line".
    screen.word.value = "keps in line"
    screen.on_check_click(SimpleNamespace())

    assert screen.word.is_indicated_close() is True
    assert _feedback_text(screen.word) == "Your answer: keeps in line"


