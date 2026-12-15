"""Per-set learning and TTS overrides stored on the ``learning_set`` row.

NULL inherits the matching app setting. A stored value is the set's own
choice, including ``false``. Columns that belong to the other set kind stay
NULL. Callers still see an empty string for NULL, the same way a blank
catalog cell used to mean "inherit".
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import pandas as pd

from learning_app.data.constants import FilesColumns

_WORDS = "words"
_DEFINITIONS = "definitions"

_ALL_OVERRIDE_COLUMNS = (
    FilesColumns.TTS_LANGUAGE.value,
    FilesColumns.TTS_AUTO_SPEAK.value,
    FilesColumns.SPEAKERS_WORD_FORMATIONS.value,
    FilesColumns.SPEAKERS_WORD.value,
    FilesColumns.SPEAKERS_DEFINITION.value,
    FilesColumns.SPEAKERS_EXAMPLE.value,
    FilesColumns.RETRY_UNTIL_CORRECT.value,
    FilesColumns.QUEUE_SIZE.value,
    FilesColumns.EXAMPLE_MODE.value,
)

_WORDS_COLUMNS = (
    FilesColumns.TTS_LANGUAGE.value,
    FilesColumns.SPEAKERS_WORD_FORMATIONS.value,
    FilesColumns.RETRY_UNTIL_CORRECT.value,
    FilesColumns.QUEUE_SIZE.value,
)

_DEFINITIONS_COLUMNS = (
    FilesColumns.TTS_LANGUAGE.value,
    FilesColumns.TTS_AUTO_SPEAK.value,
    FilesColumns.SPEAKERS_WORD.value,
    FilesColumns.SPEAKERS_DEFINITION.value,
    FilesColumns.SPEAKERS_EXAMPLE.value,
    FilesColumns.RETRY_UNTIL_CORRECT.value,
    FilesColumns.QUEUE_SIZE.value,
    FilesColumns.EXAMPLE_MODE.value,
)

_TRUE_TOKENS = {"true", "1", "on", "yes"}


@dataclass(frozen=True)
class EffectiveSetSettings:
    """Settings that apply to one set after filling blanks from the app.

    Attributes:
        kind: ``"words"`` or ``"definitions"``.
        language: gTTS language code.
        auto_speak: Pronounce the definition-card word after Check.
        speakers_word_formations: Speaker buttons on word-formation list cards.
        speakers_word: Speaker button on a definition card's word.
        speakers_definition: Speaker button on a definition card's definition.
        speakers_example: Speaker button on a definition card's example.
        retry_until_correct: Re-queue missed cards later in the session until
            typed correctly.
        queue_size: Maximum items drawn into the next practice round.
        example_mode: ``"off"``, ``"after_check"``, or ``"hint"`` for a
            definition card's example sentence.
        uses_app_defaults: Every override column for this kind is empty.
    """

    kind: str
    language: str
    auto_speak: bool
    speakers_word_formations: bool
    speakers_word: bool
    speakers_definition: bool
    speakers_example: bool
    retry_until_correct: bool
    queue_size: int
    example_mode: str
    uses_app_defaults: bool


def columns_for_kind(kind: str) -> tuple[str, ...]:
    """Return catalog columns that a set of ``kind`` may override."""
    if kind == _DEFINITIONS:
        return _DEFINITIONS_COLUMNS
    return _WORDS_COLUMNS


def read_override_cells(file_name: str) -> dict[str, str]:
    """Return stored override text for ``file_name``.

    A missing set and a NULL column are empty strings. Empty means the set
    inherits the app setting for that column.

    Args:
        file_name: Set basename or path.
    """
    from learning_app.data.repository import get_learning_set

    blank = {column: "" for column in _ALL_OVERRIDE_COLUMNS}
    learning_set = get_learning_set(file_name)
    if learning_set is None:
        return blank
    return _override_texts(learning_set)


def effective_set_settings(file_name: str) -> EffectiveSetSettings:
    """Resolve one set's settings, using app defaults for empty cells.

    Non-empty booleans are explicit (``false`` stays off). A non-empty queue
    size is clamped to the range for the set's kind; unparseable text falls
    back to the app default. An unknown language code becomes English.

    Args:
        file_name: Set basename or path ending in ``_words.csv`` or
            ``_definitions.csv``.
    """
    from learning_app.data.app_data import get_kind_of_file_and_validate
    from learning_app.ui.learn_preferences import LearnPreferences
    from learning_app.ui.tts_preferences import TtsPreferences

    kind = get_kind_of_file_and_validate(file_name)
    cells = read_override_cells(file_name)
    applicable = columns_for_kind(kind)

    language_cell = cells[FilesColumns.TTS_LANGUAGE.value]
    language = (
        TtsPreferences.normalize_language(language_cell)
        if language_cell
        else TtsPreferences.language
    )

    if kind == _DEFINITIONS:
        queue_default = LearnPreferences.definitions_queue_size
        auto_speak = _bool_or_default(
            cells[FilesColumns.TTS_AUTO_SPEAK.value],
            TtsPreferences.auto_speak_definitions,
        )
        speakers_word = _bool_or_default(
            cells[FilesColumns.SPEAKERS_WORD.value],
            TtsPreferences.speakers_word,
        )
        speakers_definition = _bool_or_default(
            cells[FilesColumns.SPEAKERS_DEFINITION.value],
            TtsPreferences.speakers_definition,
        )
        speakers_example = _bool_or_default(
            cells[FilesColumns.SPEAKERS_EXAMPLE.value],
            TtsPreferences.speakers_example,
        )
        speakers_word_formations = TtsPreferences.speakers_word_formations
        example_cell = cells[FilesColumns.EXAMPLE_MODE.value]
        example_mode = (
            LearnPreferences.parse_example_mode(example_cell)
            if example_cell
            else LearnPreferences.example_mode
        )
    else:
        example_mode = LearnPreferences.example_mode
        queue_default = LearnPreferences.word_formations_queue_size
        auto_speak = TtsPreferences.auto_speak_definitions
        speakers_word = TtsPreferences.speakers_word
        speakers_definition = TtsPreferences.speakers_definition
        speakers_example = TtsPreferences.speakers_example
        speakers_word_formations = _bool_or_default(
            cells[FilesColumns.SPEAKERS_WORD_FORMATIONS.value],
            TtsPreferences.speakers_word_formations,
        )
    queue_size = _queue_or_default(
        cells[FilesColumns.QUEUE_SIZE.value],
        kind=kind,
        default=queue_default,
    )

    return EffectiveSetSettings(
        kind=kind,
        language=language,
        auto_speak=auto_speak,
        speakers_word_formations=speakers_word_formations,
        speakers_word=speakers_word,
        speakers_definition=speakers_definition,
        speakers_example=speakers_example,
        retry_until_correct=_bool_or_default(
            cells[FilesColumns.RETRY_UNTIL_CORRECT.value],
            LearnPreferences.retry_until_correct,
        ),
        queue_size=queue_size,
        example_mode=example_mode,
        uses_app_defaults=all(cells[column] == "" for column in applicable),
    )


def language_for_set_file(file_name: str) -> str:
    """Return the language used when this set's phrases are spoken."""
    return effective_set_settings(file_name).language


def catalog_title(file_name: str) -> str:
    """Return the display title for ``file_name``.

    Falls back to the basename when the set is missing or the title is blank.
    """
    from learning_app.data.repository import get_learning_set

    learning_set = get_learning_set(file_name)
    if learning_set is None:
        return os.path.basename(file_name)
    title = (learning_set.title or "").strip()
    return title or os.path.basename(file_name)


def enable_set_overrides(file_name: str) -> None:
    """Copy the current app settings into this set's override columns.

    Columns for the other kind are cleared. After this call the set no longer
    follows later changes to the app settings.

    Args:
        file_name: Set basename or path stored in the database.
    """
    from learning_app.data.app_data import get_kind_of_file_and_validate

    kind = get_kind_of_file_and_validate(file_name)
    _write_overrides(file_name, _global_values(kind), clear_others=True)


def clear_set_overrides(file_name: str) -> None:
    """Blank every override column so the set uses app settings again.

    Args:
        file_name: Set basename or path stored in the database.
    """
    _write_overrides(file_name, {}, clear_others=True)


def set_override_value(file_name: str, column: str, value: str) -> None:
    """Store one override cell when ``column`` applies to this set's kind.

    Args:
        file_name: Set basename or path stored in the database.
        column: A ``FilesColumns`` override name.
        value: Explicit stored text, such as ``"true"``, ``"pl"``, or ``"8"``.
    """
    from learning_app.data.app_data import get_kind_of_file_and_validate

    kind = get_kind_of_file_and_validate(file_name)
    if column not in columns_for_kind(kind):
        return
    _write_overrides(file_name, {column: value}, clear_others=False)


def _global_values(kind: str) -> dict[str, str]:
    from learning_app.ui.learn_preferences import LearnPreferences
    from learning_app.ui.tts_preferences import TtsPreferences

    if kind == _DEFINITIONS:
        queue = LearnPreferences.definitions_queue_size
        return {
            FilesColumns.TTS_LANGUAGE.value: TtsPreferences.language,
            FilesColumns.TTS_AUTO_SPEAK.value: _bool_text(
                TtsPreferences.auto_speak_definitions
            ),
            FilesColumns.SPEAKERS_WORD.value: _bool_text(TtsPreferences.speakers_word),
            FilesColumns.SPEAKERS_DEFINITION.value: _bool_text(
                TtsPreferences.speakers_definition
            ),
            FilesColumns.SPEAKERS_EXAMPLE.value: _bool_text(
                TtsPreferences.speakers_example
            ),
            FilesColumns.RETRY_UNTIL_CORRECT.value: _bool_text(
                LearnPreferences.retry_until_correct
            ),
            FilesColumns.QUEUE_SIZE.value: str(queue),
            FilesColumns.EXAMPLE_MODE.value: LearnPreferences.example_mode,
        }
    return {
        FilesColumns.TTS_LANGUAGE.value: TtsPreferences.language,
        FilesColumns.SPEAKERS_WORD_FORMATIONS.value: _bool_text(
            TtsPreferences.speakers_word_formations
        ),
        FilesColumns.RETRY_UNTIL_CORRECT.value: _bool_text(
            LearnPreferences.retry_until_correct
        ),
        FilesColumns.QUEUE_SIZE.value: str(LearnPreferences.word_formations_queue_size),
    }


def _write_overrides(
    file_name: str,
    values: dict[str, str],
    *,
    clear_others: bool,
) -> None:
    from learning_app.data.app_data import get_kind_of_file_and_validate
    from learning_app.data.repository import write_overrides

    kind = get_kind_of_file_and_validate(file_name)
    stored = {
        column: db_override_from_text(column, text, kind)
        for column, text in values.items()
    }
    write_overrides(file_name, stored, clear_others=clear_others)
    if clear_others or FilesColumns.TTS_LANGUAGE.value in values:
        _prune_tts_after_language_change()


def override_cell_text(value: object) -> str:
    """Return catalog text for one override cell, or ``\"\"`` when it is blank."""
    return _cell_text(value)


def db_override_from_text(column: str, text: str, kind: str):
    """Map one catalog cell to the value stored on ``learning_set``.

    A blank cell and a column that does not belong to ``kind`` become NULL.
    ``false`` stays false. An integer queue size is kept even outside the
    slider range; text that is not an integer becomes NULL. A language cell
    is stored as written, without normalizing unknown codes.
    """
    if column not in columns_for_kind(kind):
        return None
    if text == "":
        return None
    if column == FilesColumns.TTS_LANGUAGE.value:
        return text
    if column == FilesColumns.EXAMPLE_MODE.value:
        from learning_app.ui.learn_preferences import LearnPreferences

        mode = text.strip().lower()
        return mode if mode in LearnPreferences.EXAMPLE_MODES else None
    if column == FilesColumns.QUEUE_SIZE.value:
        try:
            number = float(text)
        except (TypeError, ValueError):
            return None
        if not number.is_integer():
            return None
        return int(number)
    return text.strip().lower() in _TRUE_TOKENS


def _override_texts(learning_set) -> dict[str, str]:
    def flag(value: bool | None) -> str:
        if value is None:
            return ""
        return _bool_text(value)

    queue = learning_set.queue_size
    language = learning_set.tts_language
    example_mode = learning_set.example_mode
    return {
        FilesColumns.TTS_LANGUAGE.value: "" if language is None else str(language),
        FilesColumns.TTS_AUTO_SPEAK.value: flag(learning_set.tts_auto_speak),
        FilesColumns.SPEAKERS_WORD_FORMATIONS.value: flag(learning_set.speakers_word_formations),
        FilesColumns.SPEAKERS_WORD.value: flag(learning_set.speakers_word),
        FilesColumns.SPEAKERS_DEFINITION.value: flag(learning_set.speakers_definition),
        FilesColumns.SPEAKERS_EXAMPLE.value: flag(learning_set.speakers_example),
        FilesColumns.RETRY_UNTIL_CORRECT.value: flag(learning_set.retry_until_correct),
        FilesColumns.QUEUE_SIZE.value: "" if queue is None else str(int(queue)),
        FilesColumns.EXAMPLE_MODE.value: "" if example_mode is None else str(example_mode),
    }


def _prune_tts_after_language_change() -> None:
    from learning_app.tts.service import garbage_collect_tts_cache

    garbage_collect_tts_cache()


def _cell_text(value: object) -> str:
    """Return catalog text, undoing pandas bool and integer inference.

    ``read_csv`` may turn ``false`` into a numpy bool and ``7`` beside a blank
    cell into ``7.0``. Callers still see ``"false"`` and ``"7"``.
    """
    if isinstance(value, str):
        text = value.strip()
        if text.lower() == "nan":
            return ""
        if text.lower() in {"true", "false"}:
            return text.lower()
        return text
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    item = value.item() if hasattr(value, "item") else value
    if isinstance(item, bool):
        return _bool_text(item)
    if isinstance(item, int) and not isinstance(item, bool):
        return str(item)
    if isinstance(item, float) and item.is_integer():
        return str(int(item))
    text = str(value).strip()
    if text.lower() == "nan":
        return ""
    if text.lower() in {"true", "false"}:
        return text.lower()
    return text


def _bool_text(enabled: bool) -> str:
    return "true" if enabled else "false"


def _bool_or_default(raw: str, default: bool) -> bool:
    if raw == "":
        return bool(default)
    return raw.strip().lower() in _TRUE_TOKENS


def _queue_or_default(raw: str, *, kind: str, default: int) -> int:
    from learning_app.ui.learn_preferences import LearnPreferences

    if raw == "":
        return int(default)
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return int(default)
    if not number.is_integer():
        return int(default)
    value = int(number)
    if kind == _DEFINITIONS:
        minimum = LearnPreferences.DEFINITIONS_QUEUE_MIN
        maximum = LearnPreferences.DEFINITIONS_QUEUE_MAX
    else:
        minimum = LearnPreferences.WORD_FORMATIONS_QUEUE_MIN
        maximum = LearnPreferences.WORD_FORMATIONS_QUEUE_MAX
    if value < minimum:
        return minimum
    if value > maximum:
        return maximum
    return value
