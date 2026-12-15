"""Tests for deferred retry-until-correct learn-session Check / Next loop."""

from fractions import Fraction
from types import SimpleNamespace

import pandas as pd
import pytest

from learning_app.data.app_data import generate_empty_files_data, load_set, save_set
from learning_app.data.constants import (
    CHECKS_COLUMN,
    PartsOfSpeech,
    StatsColumns,
    WordDefinitions,
)
from learning_app.ui.learn_preferences import LearnPreferences
from learning_app.ui.tts_preferences import TtsPreferences


@pytest.fixture
def restore_flags():
    retry = LearnPreferences.retry_until_correct
    auto_speak = TtsPreferences.auto_speak_definitions
    def_queue = LearnPreferences.definitions_queue_size
    words_queue = LearnPreferences.word_formations_queue_size
    yield
    LearnPreferences.retry_until_correct = retry
    TtsPreferences.auto_speak_definitions = auto_speak
    LearnPreferences.definitions_queue_size = def_queue
    LearnPreferences.word_formations_queue_size = words_queue


@pytest.fixture
def silent_flet_updates(monkeypatch):
    monkeypatch.setattr("flet.Control.update", lambda self: None, raising=False)


def _stats_row(path_name: str, row_index: int = 0) -> pd.Series:
    loaded = load_set(path_name)
    return loaded.loc[row_index]


def _save_definition_set(
    file_name: str = "retry_definitions.csv",
    count: int = 1,
    *,
    checks: list[int] | None = None,
    correct: list[int] | None = None,
) -> str:
    generate_empty_files_data()
    data = {
        WordDefinitions.DEFINITION.value: [f"def{i}" for i in range(count)],
        WordDefinitions.WORD.value: [f"word{i}" for i in range(count)],
        StatsColumns.CORRECT_ANSWERS.value: correct if correct is not None else [0] * count,
        StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [False] * count,
        StatsColumns.GOOD_ANSWER.value: [False] * count,
        StatsColumns.WORD_TO_LEARN.value: [False] * count,
    }
    if checks is not None:
        data[CHECKS_COLUMN] = checks
    save_set(pd.DataFrame(data), file_name)
    return file_name


def _save_words_set(file_name: str = "retry_words.csv", count: int = 1) -> str:
    generate_empty_files_data()
    save_set(
        pd.DataFrame(
            {
                PartsOfSpeech.VERB.value: [f"go{i}" for i in range(count)],
                PartsOfSpeech.PERSON.value: [f"walker{i}" for i in range(count)],
                PartsOfSpeech.THING.value: [f"path{i}" for i in range(count)],
                PartsOfSpeech.ADJECTIVE.value: [f"quick{i}" for i in range(count)],
                PartsOfSpeech.ADVERB.value: [f"quickly{i}" for i in range(count)],
                StatsColumns.CORRECT_ANSWERS.value: [0] * count,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [False] * count,
                StatsColumns.GOOD_ANSWER.value: [False] * count,
                StatsColumns.WORD_TO_LEARN.value: [False] * count,
            }
        ),
        file_name,
    )
    return file_name


def _start_definition_session(file_name: str):
    from learning_app.ui.components.word_definition_field import WordDefinitionField

    TtsPreferences.auto_speak_definitions = False
    screen = WordDefinitionField(file_name, session=True)
    screen.start()
    return screen


def test_wrong_check_with_retry_on_shows_next_and_requeues(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set()
    LearnPreferences.retry_until_correct = True
    screen = _start_definition_session(file_name)
    good_calls: list[bool] = []
    bad_calls: list[bool] = []
    screen.words.good_answer_at_current_row = lambda: good_calls.append(True)
    original_bad = screen.words.bad_answer_at_current_row

    def tracked_bad():
        bad_calls.append(True)
        original_bad()

    screen.words.bad_answer_at_current_row = tracked_bad
    screen.word.value = "nope"
    screen.on_check_click(SimpleNamespace())

    assert screen._get_check_button_text() == "Next"
    assert screen._answer_is_revealed() is True
    assert screen._speak_unlocked is True
    assert bad_calls == [True]
    assert good_calls == []
    assert screen.pb.current_qty == 0
    assert screen.words.it_is_not_last_index_of_group() is True
    stats = _stats_row(file_name)
    assert bool(stats[StatsColumns.GOOD_ANSWER.value]) is False
    assert bool(stats[StatsColumns.WORD_TO_LEARN.value]) is True
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 0
    assert int(stats[CHECKS_COLUMN]) == 1


def test_deferred_retry_wrong_check_does_not_change_stats(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set()
    LearnPreferences.retry_until_correct = True
    screen = _start_definition_session(file_name)
    good_calls: list[bool] = []
    bad_calls: list[bool] = []
    screen.words.good_answer_at_current_row = lambda: good_calls.append(True)
    original_bad = screen.words.bad_answer_at_current_row

    def tracked_bad():
        bad_calls.append(True)
        original_bad()

    screen.words.bad_answer_at_current_row = tracked_bad
    screen.word.value = "nope"
    screen.on_check_click(SimpleNamespace())
    screen.on_check_click(SimpleNamespace())
    assert screen._get_check_button_text() == "Check"
    assert screen.word.value == ""
    assert screen._speak_unlocked is False

    screen.word.value = "still-wrong"
    screen.on_check_click(SimpleNamespace())

    assert screen._get_check_button_text() == "Next"
    assert bad_calls == [True]
    assert good_calls == []
    assert screen.pb.current_qty == 0
    stats = _stats_row(file_name)
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 0
    assert int(stats[CHECKS_COLUMN]) == 1
    assert bool(stats[StatsColumns.GOOD_ANSWER.value]) is False
    assert bool(stats[StatsColumns.WORD_TO_LEARN.value]) is True


def test_correct_deferred_retry_increases_progress_without_good_stats(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set()
    LearnPreferences.retry_until_correct = True
    screen = _start_definition_session(file_name)
    good_calls: list[bool] = []
    screen.words.good_answer_at_current_row = lambda: good_calls.append(True)
    screen.word.value = "nope"
    screen.on_check_click(SimpleNamespace())
    assert screen.pb.current_qty == 0

    screen.on_check_click(SimpleNamespace())
    screen.word.value = "word0"
    screen.on_check_click(SimpleNamespace())

    assert screen._get_check_button_text() == "Next"
    assert screen._speak_unlocked is True
    assert screen.pb.current_qty == 1
    assert screen.words.it_is_not_last_index_of_group() is False
    assert good_calls == []
    stats = _stats_row(file_name)
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 0
    assert int(stats[CHECKS_COLUMN]) == 1
    assert bool(stats[StatsColumns.GOOD_ANSWER.value]) is False
    assert bool(stats[StatsColumns.WORD_TO_LEARN.value]) is True


def test_deferred_retry_interleaves_fresh_card_with_3_2_1_offsets(
    isolated_csv_dir, restore_flags, silent_flet_updates, monkeypatch
):
    monkeypatch.setattr("learning_app.data.app_data.rd.sample", lambda seq, k: list(seq)[:k])
    file_name = _save_definition_set("offset_definitions.csv", count=10)
    LearnPreferences.retry_until_correct = True
    LearnPreferences.definitions_queue_size = 10
    screen = _start_definition_session(file_name)

    failed_idx = screen.words.current_word_index
    assert failed_idx == 0

    # 1st miss (0 prior mistakes) -> base offset 3: 3 other cards before return
    screen.word.value = "nope"
    screen.on_check_click(SimpleNamespace())
    assert screen.pb.current_qty == 0
    screen.on_check_click(SimpleNamespace())

    seen_between_1 = []
    for _ in range(3):
        idx = screen.words.current_word_index
        seen_between_1.append(idx)
        screen.word.value = f"word{idx}"
        screen.on_check_click(SimpleNamespace())
        screen.on_check_click(SimpleNamespace())

    assert seen_between_1 == [1, 2, 3]
    assert screen.words.current_word_index == failed_idx
    assert screen.pb.current_qty == 3

    # 2nd miss in same session -> offset shrinks to 2
    screen.word.value = "still-nope"
    screen.on_check_click(SimpleNamespace())
    screen.on_check_click(SimpleNamespace())

    seen_between_2 = []
    for _ in range(2):
        idx = screen.words.current_word_index
        seen_between_2.append(idx)
        screen.word.value = f"word{idx}"
        screen.on_check_click(SimpleNamespace())
        screen.on_check_click(SimpleNamespace())

    assert seen_between_2 == [4, 5]
    assert screen.words.current_word_index == failed_idx
    assert screen.pb.current_qty == 5

    # 3rd miss in same session -> offset shrinks to 1
    screen.word.value = "nope-again"
    screen.on_check_click(SimpleNamespace())
    screen.on_check_click(SimpleNamespace())

    idx = screen.words.current_word_index
    assert idx == 6
    screen.word.value = f"word{idx}"
    screen.on_check_click(SimpleNamespace())
    screen.on_check_click(SimpleNamespace())

    assert screen.words.current_word_index == failed_idx
    screen.word.value = f"word{failed_idx}"
    screen.on_check_click(SimpleNamespace())
    assert screen.pb.current_qty == 7


def test_deferred_retry_historically_hard_card_starts_with_offset_2_then_1(
    isolated_csv_dir, restore_flags, silent_flet_updates, monkeypatch
):
    monkeypatch.setattr("learning_app.data.app_data.rd.sample", lambda seq, k: list(seq)[:k])
    # Card 0 already has 1 prior mistake (checks=1, correct=0).
    file_name = _save_definition_set(
        "hard_offset_definitions.csv",
        count=6,
        checks=[1, 0, 0, 0, 0, 0],
        correct=[0, 0, 0, 0, 0, 0],
    )
    LearnPreferences.retry_until_correct = True
    LearnPreferences.definitions_queue_size = 6
    screen = _start_definition_session(file_name)

    assert screen.words.current_word_index == 0

    # 1st miss on a card with prior mistakes -> offset 2
    screen.word.value = "nope"
    screen.on_check_click(SimpleNamespace())
    screen.on_check_click(SimpleNamespace())

    between_1 = []
    for _ in range(2):
        idx = screen.words.current_word_index
        between_1.append(idx)
        screen.word.value = f"word{idx}"
        screen.on_check_click(SimpleNamespace())
        screen.on_check_click(SimpleNamespace())

    assert between_1 == [1, 2]
    assert screen.words.current_word_index == 0

    # 2nd miss -> offset 1
    screen.word.value = "nope"
    screen.on_check_click(SimpleNamespace())
    screen.on_check_click(SimpleNamespace())

    assert screen.words.current_word_index == 3
    screen.word.value = "word3"
    screen.on_check_click(SimpleNamespace())
    screen.on_check_click(SimpleNamespace())

    assert screen.words.current_word_index == 0


def test_retry_off_still_goes_next_and_counts_progress_after_wrong(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set()
    LearnPreferences.retry_until_correct = False
    screen = _start_definition_session(file_name)
    screen.word.value = "nope"
    screen.on_check_click(SimpleNamespace())

    assert screen._get_check_button_text() == "Next"
    assert screen.pb.current_qty == 1
    assert screen.words.it_is_not_last_index_of_group() is False
    stats = _stats_row(file_name)
    assert bool(stats[StatsColumns.WORD_TO_LEARN.value]) is True


def test_first_correct_check_still_records_good_answer(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set()
    LearnPreferences.retry_until_correct = True
    screen = _start_definition_session(file_name)
    screen.word.value = "word0"
    screen.on_check_click(SimpleNamespace())

    assert screen._get_check_button_text() == "Next"
    assert screen.pb.current_qty == 1
    stats = _stats_row(file_name)
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 1
    assert bool(stats[StatsColumns.GOOD_ANSWER.value]) is True


def test_words_deferred_retry_keeps_prompt_and_cumulative_correct_fields(
    isolated_csv_dir, restore_flags, silent_flet_updates, monkeypatch
):
    from learning_app.ui.components.word_fields import WordFields

    monkeypatch.setattr("learning_app.data.app_data.rd.sample", lambda seq, k: list(seq)[:k])
    file_name = _save_words_set("cumulative_words.csv", count=5)
    LearnPreferences.retry_until_correct = True
    LearnPreferences.word_formations_queue_size = 5
    TtsPreferences.auto_speak_definitions = False
    screen = WordFields(file_name, session=True)
    screen.start()

    assert screen.words.current_word_index == 0
    prompt_0 = screen.Word.value

    def row_answers(i: int) -> dict[str, str]:
        return {
            "verb": f"go{i}",
            "person": f"walker{i}",
            "thing": f"path{i}",
            "adjective": f"quick{i}",
            "adverb": f"quickly{i}",
        }

    # Attempt 1 on card 0: only verb is correct.
    for col, field in screen.dict_word_fields.items():
        field.value = row_answers(0)[col] if col == "verb" else "wrong"
    screen.on_check_click(SimpleNamespace())
    assert screen._get_check_button_text() == "Next"
    assert screen.pb.current_qty == Fraction(1, 5)
    screen.on_check_click(SimpleNamespace())

    # Interleave 3 other cards (1, 2, 3), answering all of them correctly.
    for expected_idx in (1, 2, 3):
        assert screen.words.current_word_index == expected_idx
        for col, field in screen.dict_word_fields.items():
            field.value = row_answers(expected_idx)[col]
        screen.on_check_click(SimpleNamespace())
        screen.on_check_click(SimpleNamespace())

    # Card 0 returns: prompt and green verb field must be restored; other fields blank & editable.
    assert screen.words.current_word_index == 0
    assert screen.Word.value == prompt_0
    assert screen.verbWord.value == "go0"
    assert screen.verbWord.read_only is True
    assert screen.verbWord.is_indicated_correct() is True
    for col, field in screen.dict_word_fields.items():
        if col == "verb":
            continue
        assert field.value == ""
        assert field.read_only is False

    # Attempt 2 on card 0: get person right too, leave rest wrong.
    screen.nounPersonWord.value = "walker0"
    screen.nounThingWord.value = "wrong"
    screen.adjWord.value = "wrong"
    screen.advWord.value = "wrong"
    screen.on_check_click(SimpleNamespace())
    assert screen._get_check_button_text() == "Next"
    assert screen.pb.current_qty == Fraction(17, 5)
    screen.on_check_click(SimpleNamespace())

    # Card 4 appears (only 1 card left before card 0 returns).
    assert screen.words.current_word_index == 4
    for col, field in screen.dict_word_fields.items():
        field.value = row_answers(4)[col]
    screen.on_check_click(SimpleNamespace())
    screen.on_check_click(SimpleNamespace())

    # Card 0 returns again: BOTH verb and person stay green; remaining 3 fields editable.
    assert screen.words.current_word_index == 0
    assert screen.Word.value == prompt_0
    assert screen.verbWord.is_indicated_correct() is True
    assert screen.nounPersonWord.is_indicated_correct() is True
    for col in ("thing", "adjective", "adverb"):
        assert screen.dict_word_fields[col].value == ""
        assert screen.dict_word_fields[col].read_only is False
        screen.dict_word_fields[col].value = row_answers(0)[col]

    screen.on_check_click(SimpleNamespace())
    assert screen._get_check_button_text() == "Next"
    assert screen.pb.current_qty == 5
    assert screen.pb.text.value == "Answered: 5/5"
    stats = _stats_row(file_name, row_index=0)
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 0
    assert int(stats[CHECKS_COLUMN]) == 1
    assert bool(stats[StatsColumns.WORD_TO_LEARN.value]) is True


def test_words_one_of_four_fields_adds_quarter_session_progress(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    from learning_app.ui.components.word_fields import WordFields

    generate_empty_files_data()
    save_set(
        pd.DataFrame(
            {
                PartsOfSpeech.VERB.value: ["go0"],
                PartsOfSpeech.PERSON.value: ["walker0"],
                PartsOfSpeech.THING.value: ["path0"],
                PartsOfSpeech.ADJECTIVE.value: ["quick0"],
                PartsOfSpeech.ADVERB.value: [None],
                StatsColumns.CORRECT_ANSWERS.value: [0],
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [False],
                StatsColumns.GOOD_ANSWER.value: [False],
                StatsColumns.WORD_TO_LEARN.value: [False],
            }
        ),
        "quarter_words.csv",
    )
    LearnPreferences.retry_until_correct = True
    TtsPreferences.auto_speak_definitions = False
    screen = WordFields("quarter_words.csv", session=True)
    screen.start()

    screen.verbWord.value = "go0"
    screen.nounPersonWord.value = "wrong"
    screen.nounThingWord.value = "wrong"
    screen.adjWord.value = "wrong"
    screen.on_check_click(SimpleNamespace())

    assert screen.pb.current_qty == Fraction(1, 4)
    assert screen.pb.text.value == "Answered: 0.25/1"
    assert screen.pb.pb.value == 0.25
    stats = _stats_row("quarter_words.csv")
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 0
    assert int(stats[CHECKS_COLUMN]) == 1

    screen.on_check_click(SimpleNamespace())
    assert screen.verbWord.is_indicated_correct() is True
    screen.nounPersonWord.value = "wrong"
    screen.nounThingWord.value = "wrong"
    screen.adjWord.value = "wrong"
    screen.on_check_click(SimpleNamespace())
    assert screen.pb.current_qty == Fraction(1, 4)
    assert screen.pb.text.value == "Answered: 0.25/1"

    screen.on_check_click(SimpleNamespace())
    screen.nounPersonWord.value = "walker0"
    screen.nounThingWord.value = "path0"
    screen.adjWord.value = "quick0"
    screen.on_check_click(SimpleNamespace())

    assert screen.pb.current_qty == 1
    assert screen.pb.text.value == "Answered: 1/1"
    stats = _stats_row("quarter_words.csv")
    assert int(stats[StatsColumns.CORRECT_ANSWERS.value]) == 0
    assert int(stats[CHECKS_COLUMN]) == 1


def test_ctrl_enter_next_focuses_first_empty_field_on_return(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    from learning_app.ui.components.word_fields import WordFields

    file_name = _save_words_set("focus_words.csv", count=1)
    LearnPreferences.retry_until_correct = True
    focused = []
    screen = WordFields(file_name, session=True)
    screen._app_page = SimpleNamespace(
        run_task=lambda handler, *args: focused.append(handler) or SimpleNamespace()
    )
    screen.start()
    screen.verbWord.value = "go0"
    for col in ("person", "thing", "adjective", "adverb"):
        screen.dict_word_fields[col].value = "wrong"

    screen.on_check_click(SimpleNamespace())
    assert screen._get_check_button_text() == "Next"

    screen._on_ctrl_enter(SimpleNamespace(key="Enter", ctrl=True, meta=False))
    assert screen._get_check_button_text() == "Check"
    assert screen.verbWord.is_indicated_correct() is True
    assert focused and focused[-1] == screen.nounPersonWord.focus


def test_ctrl_s_speaks_when_word_revealed(
    isolated_csv_dir, restore_flags, silent_flet_updates
):
    file_name = _save_definition_set("speak_shortcut_definitions.csv")
    screen = _start_definition_session(file_name)
    spoke = []
    screen._app_page = SimpleNamespace(
        run_task=lambda handler, *args: spoke.append((handler, args)) or SimpleNamespace()
    )
    screen._session_active = True
    screen._on_ctrl_s(SimpleNamespace())
    assert spoke == []

    screen.word.value = "word0"
    screen.on_check_click(SimpleNamespace())
    assert screen._speak_unlocked is True
    screen._on_ctrl_s(SimpleNamespace())
    assert spoke and spoke[-1] == (screen._speak_current_word, (True,))
