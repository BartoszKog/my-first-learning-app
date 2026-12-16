"""Practice-group length follows the Settings queue-size limits."""

import pandas as pd
import pytest

from learning_app.data.app_data import AppData, save_set
from learning_app.data.constants import PartsOfSpeech, StatsColumns, WordDefinitions
from learning_app.ui.learn_preferences import LearnPreferences


@pytest.fixture
def restore_queue_sizes():
    words_queue = LearnPreferences.word_formations_queue_size
    definitions_queue = LearnPreferences.definitions_queue_size
    yield
    LearnPreferences.word_formations_queue_size = words_queue
    LearnPreferences.definitions_queue_size = definitions_queue


def _stats(count: int) -> dict:
    return {
        StatsColumns.CORRECT_ANSWERS.value: [0] * count,
        StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [False] * count,
        StatsColumns.GOOD_ANSWER.value: [False] * count,
        StatsColumns.WORD_TO_LEARN.value: [False] * count,
    }


def test_draw_index_group_respects_queue_limits(isolated_csv_dir, restore_queue_sizes):
    word_count = 12
    save_set(
        pd.DataFrame(
            {
                PartsOfSpeech.VERB.value: [f"verb{i}" for i in range(word_count)],
                PartsOfSpeech.PERSON.value: [f"person{i}" for i in range(word_count)],
                PartsOfSpeech.THING.value: [f"thing{i}" for i in range(word_count)],
                PartsOfSpeech.ADJECTIVE.value: [f"adj{i}" for i in range(word_count)],
                PartsOfSpeech.ADVERB.value: [f"adv{i}" for i in range(word_count)],
                **_stats(word_count),
            }
        ),
        "queue_words.csv",
    )
    definition_count = 16
    save_set(
        pd.DataFrame(
            {
                WordDefinitions.DEFINITION.value: [
                    f"def{i}" for i in range(definition_count)
                ],
                WordDefinitions.WORD.value: [
                    f"word{i}" for i in range(definition_count)
                ],
                **_stats(definition_count),
            }
        ),
        "queue_definitions.csv",
    )

    LearnPreferences.word_formations_queue_size = 4
    words = AppData("queue_words.csv")
    assert words.kind == "words"
    assert len(words.current_group_of_indexes) == 4
    assert words.len_of_group == 4

    drawn_group = list(words.current_group_of_indexes)
    LearnPreferences.word_formations_queue_size = 3
    assert words.current_group_of_indexes == drawn_group
    assert words.draw_index_group() == 3
    assert len(words.current_group_of_indexes) == 3

    LearnPreferences.definitions_queue_size = 15
    definitions = AppData("queue_definitions.csv")
    assert definitions.kind == "definitions"
    assert len(definitions.current_group_of_indexes) == 15
    assert definitions.len_of_group == 15
    assert definitions.draw_index_group() <= LearnPreferences.definitions_queue_size


def _save_definitions(file_name: str, count: int) -> None:
    save_set(
        pd.DataFrame(
            {
                WordDefinitions.DEFINITION.value: [f"def{i}" for i in range(count)],
                WordDefinitions.WORD.value: [f"word{i}" for i in range(count)],
                **_stats(count),
            }
        ),
        file_name,
    )


def test_working_set_cap_confirms_cards_early_on_80_card_set(
    isolated_csv_dir, restore_queue_sizes, monkeypatch
):
    monkeypatch.setattr("learning_app.data.app_data.rd.sample", lambda seq, k: list(seq)[:k])
    LearnPreferences.definitions_queue_size = 10
    _save_definitions("large_definitions.csv", 80)

    data = AppData("large_definitions.csv")

    # Round 1: cards 0..9 -> all answered right (1/0/0, active=10)
    assert data.draw_index_group() == 10
    round_1 = list(data.current_group_of_indexes)
    assert round_1 == list(range(10))
    while data.it_is_not_last_index_of_group():
        data.draw_new_row()
        data.good_answer_at_current_row()
    assert data.number_of_known_words() == 0

    # Round 2: cards 10..19 -> all answered right (active=20)
    assert data.draw_index_group() == 10
    assert data.current_group_of_indexes == list(range(10, 20))
    while data.it_is_not_last_index_of_group():
        data.draw_new_row()
        data.good_answer_at_current_row()

    # Round 3: cards 20..29 -> all answered right (active=30 == 3 * queue_size)
    assert data.draw_index_group() == 10
    assert data.current_group_of_indexes == list(range(20, 30))
    while data.it_is_not_last_index_of_group():
        data.draw_new_row()
        data.good_answer_at_current_row()

    # Round 4: Round 1 cards (0..9) have elapsed >= 2 * limit (20..29) and are confirmed
    # BEFORE introducing cards 30..79.
    assert data.draw_index_group() == 10
    assert data.current_group_of_indexes == round_1
    while data.it_is_not_last_index_of_group():
        data.draw_new_row()
        data.good_answer_at_current_row()
    assert data.number_of_known_words() == 10

    # Round 5: Round 2 cards (10..19) are now due and graduate to Known as well.
    assert data.draw_index_group() == 10
    assert data.current_group_of_indexes == list(range(10, 20))


def test_difficulty_cooldowns_and_three_streak_after_mistake(
    isolated_csv_dir, restore_queue_sizes, monkeypatch
):
    monkeypatch.setattr("learning_app.data.app_data.rd.sample", lambda seq, k: list(seq)[:k])
    LearnPreferences.definitions_queue_size = 4
    _save_definitions("cooldown_definitions.csv", 20)

    data = AppData("cooldown_definitions.csv")

    # Round 1 (steps 1..4): card 0 fails (0/0/1), cards 1..3 succeed (1/0/0)
    assert data.draw_index_group() == 4
    for _ in range(4):
        data.draw_new_row()
        if data.current_word_index == 0:
            data.bad_answer_at_current_row()
        else:
            data.good_answer_at_current_row()

    # Round 2 (steps 5..8): failed card 0 returns immediately (cooldown=0) + 3 new cards (4, 5, 6)
    assert data.draw_index_group() == 4
    assert 0 in data.current_group_of_indexes
    assert set(data.current_group_of_indexes) == {0, 4, 5, 6}
    for _ in range(4):
        data.draw_new_row()
        data.good_answer_at_current_row()

    # Card 0 is now 1/0/1 (streak 1, hard -> cooldown = limit = 4)
    assert bool(data.words.at[0, StatsColumns.GOOD_ANSWER.value]) is True
    assert bool(data.words.at[0, StatsColumns.GOOD_ANSWERS_IN_A_ROW.value]) is False
    assert bool(data.words.at[0, StatsColumns.WORD_TO_LEARN.value]) is True

    # Round 3 (steps 9..12): card 0 checked at step 5 -> elapsed=8-5=3 (<4), so not due yet;
    # cards 1..3 checked at steps 2..4 -> elapsed=4..6 (<8), so not due yet; 4 new cards enter (7..10).
    assert data.draw_index_group() == 4
    assert 0 not in data.current_group_of_indexes
    for _ in range(4):
        data.draw_new_row()
        data.good_answer_at_current_row()

    # Round 4 (steps 13..16): card 0 has elapsed=12-5=7 >= 4 (hard 1/0/1 due!) and
    # cards 1..3 have elapsed=8..10 >= 8 (easy 1/0/0 due!).
    assert data.draw_index_group() == 4
    assert set(data.current_group_of_indexes) == {0, 1, 2, 3}
    for _ in range(4):
        data.draw_new_row()
        data.good_answer_at_current_row()

    # Easy cards 1..3 are now Known (1/1/0 in 2 streaks), while hard card 0 is 1/1/1 (needs 3rd!).
    assert data.number_of_known_words() == 3
    assert bool(data.words.at[0, StatsColumns.GOOD_ANSWER.value]) is True
    assert bool(data.words.at[0, StatsColumns.GOOD_ANSWERS_IN_A_ROW.value]) is True
    assert bool(data.words.at[0, StatsColumns.WORD_TO_LEARN.value]) is True

    # Simulate passing 2 * limit = 8 steps so card 0 (1/1/1) becomes due and graduates on 3rd streak.
    data.practice_step += 8
    assert data.draw_index_group() == 4
    assert 0 in data.current_group_of_indexes
    data.current_word_index = 0
    data.good_answer_at_current_row()
    assert bool(data.words.at[0, StatsColumns.GOOD_ANSWER.value]) is True
    assert bool(data.words.at[0, StatsColumns.GOOD_ANSWERS_IN_A_ROW.value]) is True
    assert bool(data.words.at[0, StatsColumns.WORD_TO_LEARN.value]) is False
    assert data.number_of_known_words() == 4


def test_small_set_fallback_draws_oldest_waiting_cards(
    isolated_csv_dir, restore_queue_sizes, monkeypatch
):
    monkeypatch.setattr("learning_app.data.app_data.rd.sample", lambda seq, k: list(seq)[:k])
    LearnPreferences.definitions_queue_size = 4
    _save_definitions("small_definitions.csv", 3)

    data = AppData("small_definitions.csv")
    assert data.draw_index_group() == 3
    for _ in range(3):
        data.draw_new_row()
        data.good_answer_at_current_row()

    # None of the 3 cards hit their 2*limit=8 cooldown, yet fallback must still draw all 3.
    assert data.draw_index_group() == 3
    assert data.current_group_of_indexes == [0, 1, 2]


def test_requeue_does_not_mutate_last_group_of_indexes(
    isolated_csv_dir, restore_queue_sizes, monkeypatch
):
    monkeypatch.setattr("learning_app.data.app_data.rd.sample", lambda seq, k: list(seq)[:k])
    LearnPreferences.definitions_queue_size = 4
    _save_definitions("requeue_snapshot_definitions.csv", 4)

    data = AppData("requeue_snapshot_definitions.csv")
    assert data.draw_index_group(save_indexes_in_class_art=True) == 4
    snapshot = list(AppData.last_group_of_indexes)
    data.draw_new_row()
    data.requeue_current_row(offset=2)

    assert len(data.current_group_of_indexes) == 5
    assert AppData.last_group_of_indexes == snapshot
