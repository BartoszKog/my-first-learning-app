"""Catalog CRUD, set load/save helpers, and in-memory learning sessions.

Module-level functions address sets by their ``*_words.csv`` /
``*_definitions.csv`` basename. The rows live in SQLite through the
repository. ``AppData`` still holds one set as a DataFrame for the learn
session, draws practice groups from the statistics columns, and writes a
graded card back by its id.
"""

import os
import random as rd
from datetime import UTC, datetime, timedelta, timezone

import pandas as pd

from learning_app.data.constants import (
    CARD_ID_COLUMN,
    CHECKS_COLUMN,
    EXAMPLE_SENTENCE_COLUMN,
    LAST_CHECKED_AT_COLUMN,
    LAST_CHECKED_STEP_COLUMN,
    STREAK_COLUMN,
    FilesColumns,
    PartsOfSpeech,
    SetSortMode,
    StatsColumns,
    WordDefinitions,
)
from learning_app.data.file_path_manager import FilePathManager

_SET_OVERRIDE_COLUMNS = [
    FilesColumns.TTS_LANGUAGE.value,
    FilesColumns.TTS_AUTO_SPEAK.value,
    FilesColumns.SPEAKERS_WORD_FORMATIONS.value,
    FilesColumns.SPEAKERS_WORD.value,
    FilesColumns.SPEAKERS_DEFINITION.value,
    FilesColumns.SPEAKERS_EXAMPLE.value,
    FilesColumns.RETRY_UNTIL_CORRECT.value,
    FilesColumns.QUEUE_SIZE.value,
    FilesColumns.EXAMPLE_MODE.value,
]

_CATALOG_COLUMN_ORDER = [
    FilesColumns.FILE_NAME.value,
    FilesColumns.TITLE.value,
    FilesColumns.SUBTITLE.value,
    FilesColumns.CREATED_AT.value,
    FilesColumns.LAST_USED.value,
    FilesColumns.USE_COUNT.value,
    *_SET_OVERRIDE_COLUMNS,
]


def read_catalog_csv(path: str) -> pd.DataFrame:
    """Read ``files.csv``, treating only blank cells as missing.

    Pandas' default NA list would turn catalog text such as ``None``,
    ``null``, or ``NA`` into missing values. Empty cells still become NA
    so blank titles fail validation and blank subtitles stay empty.
    """
    return pd.read_csv(
        path,
        index_col=False,
        keep_default_na=False,
        na_values=[""],
    )


def ensure_files_catalog_columns(df: pd.DataFrame | None = None, *, persist: bool = True) -> pd.DataFrame:
    """Ensure catalog DataFrame has usage/creation columns; optionally rewrite CSV.

    Missing columns are added with defaults. Rows missing ``created_at`` get
    stable timestamps in existing row order so creation sort matches historical
    append order. Older catalogs without usage fields get empty ``last_used``
    and ``use_count`` of ``0``. Per-set setting columns are added empty so a
    set keeps using the app defaults until someone stores an override.

    Args:
        df: Catalog table to migrate. When ``None``, loads ``files.csv`` (or
            creates an empty catalog first).
        persist: When ``True`` and columns/values changed, write ``files.csv``.

    Returns:
        Catalog DataFrame with the full column set.
    """
    files_data_path = FilePathManager.get_files_data_path()

    if df is None:
        if not os.path.exists(files_data_path):
            generate_empty_files_data()
        df = read_catalog_csv(files_data_path)

    changed = False
    base_created = datetime(2000, 1, 1, tzinfo=timezone.utc)

    if FilesColumns.CREATED_AT.value not in df.columns:
        df[FilesColumns.CREATED_AT.value] = [
            (base_created + timedelta(seconds=i)).isoformat() for i in range(len(df))
        ]
        changed = True
    else:
        for position, i in enumerate(df.index):
            value = df.at[i, FilesColumns.CREATED_AT.value]
            if pd.isna(value) or str(value).strip() == "":
                df.at[i, FilesColumns.CREATED_AT.value] = (
                    base_created + timedelta(seconds=position)
                ).isoformat()
                changed = True

    if FilesColumns.LAST_USED.value not in df.columns:
        df[FilesColumns.LAST_USED.value] = ""
        changed = True
    else:
        df[FilesColumns.LAST_USED.value] = df[FilesColumns.LAST_USED.value].apply(
            lambda x: "" if pd.isna(x) else str(x)
        )

    if FilesColumns.USE_COUNT.value not in df.columns:
        df[FilesColumns.USE_COUNT.value] = 0
        changed = True
    else:
        df[FilesColumns.USE_COUNT.value] = (
            pd.to_numeric(df[FilesColumns.USE_COUNT.value], errors="coerce").fillna(0).astype(int)
        )

    for column in _SET_OVERRIDE_COLUMNS:
        if column not in df.columns:
            df[column] = ""
            changed = True

    ordered = [col for col in _CATALOG_COLUMN_ORDER if col in df.columns]
    ordered.extend(col for col in df.columns if col not in _CATALOG_COLUMN_ORDER)
    df = df.reindex(columns=ordered)

    if persist and changed:
        df.to_csv(files_data_path, index=False)

    return df


def sort_catalog_entries(entries: list[dict], sort_mode: SetSortMode) -> list[dict]:
    """Return catalog entry dicts ordered by ``sort_mode``."""
    if sort_mode is SetSortMode.LAST_USED:
        used = [e for e in entries if e.get(FilesColumns.LAST_USED.value)]
        unused = [e for e in entries if not e.get(FilesColumns.LAST_USED.value)]
        used.sort(
            key=lambda e: (
                e[FilesColumns.LAST_USED.value],
                e.get(FilesColumns.CREATED_AT.value) or "",
                (e.get(FilesColumns.TITLE.value) or "").lower(),
            ),
            reverse=True,
        )
        unused.sort(
            key=lambda e: (
                e.get(FilesColumns.CREATED_AT.value) or "",
                (e.get(FilesColumns.TITLE.value) or "").lower(),
            )
        )
        return used + unused

    if sort_mode is SetSortMode.CREATED:
        return sorted(
            entries,
            key=lambda e: (
                e.get(FilesColumns.CREATED_AT.value) or "",
                (e.get(FilesColumns.TITLE.value) or "").lower(),
            ),
            reverse=True,
        )

    if sort_mode is SetSortMode.TITLE:
        return sorted(
            entries,
            key=lambda e: (e.get(FilesColumns.TITLE.value) or "").lower(),
        )

    if sort_mode is SetSortMode.USE_COUNT:
        return sorted(
            entries,
            key=lambda e: (
                -int(e.get(FilesColumns.USE_COUNT.value) or 0),
                (e.get(FilesColumns.TITLE.value) or "").lower(),
            ),
        )

    return list(entries)


def get_kind_of_file_and_validate(file_name: str) -> str:
    """Return ``\"words\"`` or ``\"definitions\"`` from a set file name.

    Args:
        file_name: Path or basename ending in ``_words.csv`` or
            ``_definitions.csv``.

    Returns:
        ``\"words\"`` or ``\"definitions\"``.

    Raises:
        Exception: If the name does not use a supported suffix.
    """
    if file_name.endswith("_words.csv"):
        return "words"
    elif file_name.endswith("_definitions.csv"):
        return "definitions"
    else:
        raise Exception("The file_name must end with _words.csv or _definitions.csv.")


def _stringify_content_cell(value):
    """Return ``value`` as text, leaving missing cells as missing."""
    if value is None:
        return value
    try:
        if pd.isna(value):
            return value
    except (TypeError, ValueError):
        pass
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def read_set_csv(path: str, *, index_col: int | str | None = 0) -> pd.DataFrame:
    """Read a set CSV, treating only blank cells as missing.

    Pandas' default NA list would turn user text such as ``nan``, ``None``,
    or ``NA`` into missing values. Empty cells still become NA so unused
    parts-of-speech fields stay empty. Statistics columns keep inferred
    numeric/bool dtypes.

    Args:
        path: Absolute path to the set CSV.
        index_col: Passed to ``pandas.read_csv``. ``None`` reads without
            promoting a column to the index (import validation).
    """
    kwargs: dict = {"keep_default_na": False, "na_values": [""]}
    if index_col is not None:
        kwargs["index_col"] = index_col
    return pd.read_csv(path, **kwargs)


def stringify_content_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Coerce learning-content cells to strings after CSV type inference.

    Pandas reads a column of digits as ``int64``/``float64``. Edit and learn
    UIs then treat those cells as empty or call ``len``/``split`` on numbers.
    Statistics columns are left unchanged; missing content stays NA.
    """
    stats = {col.value for col in StatsColumns} | {
        CHECKS_COLUMN,
        CARD_ID_COLUMN,
        STREAK_COLUMN,
        LAST_CHECKED_STEP_COLUMN,
        LAST_CHECKED_AT_COLUMN,
    }
    for col in df.columns:
        if col in stats:
            continue
        df[col] = df[col].map(_stringify_content_cell)
    return df


def save_set(data: pd.DataFrame, file_name: str, *, prune_tts: bool = False) -> None:
    """Replace a set's cards in the local database.

    Args:
        data: Set table to persist. Row order becomes ``position``.
        file_name: Set basename (``*_words.csv`` or ``*_definitions.csv``).
        prune_tts: When ``True``, drop cached MP3s for phrases that no longer
            appear in any set. Use after editing or importing content, not
            after progress-only saves.
    """
    from learning_app.data.repository import save_set_frame

    save_set_frame(data, file_name)
    if prune_tts:
        from learning_app.tts.service import garbage_collect_tts_cache

        garbage_collect_tts_cache()


def load_set(file_name: str) -> pd.DataFrame:
    """Load a set from the local database, ordered by ``position``.

    Content columns are strings. Empty content stays missing so the learn UI
    can skip unused parts of speech. ``checks`` and ``card_id`` travel with
    the frame. Statistics columns keep numeric and bool values.

    Args:
        file_name: Set basename or path.

    Returns:
        Loaded set table.

    Raises:
        FileNotFoundError: No set is stored under that name.
    """
    from learning_app.data.repository import load_set_frame

    return load_set_frame(file_name)


def set_file_exists(file_name: str) -> bool:
    """Return whether a set with this basename is stored.

    Args:
        file_name: Set basename or path.
    """
    from learning_app.data.repository import set_exists

    return set_exists(file_name)


def sanitize_file_name(file_name: str, kind: str) -> str:
    """Build a safe set basename with the given kind suffix.

    Non-alphanumeric characters are stripped before ``_{kind}.csv`` is
    appended.

    Args:
        file_name: Raw title or stem supplied by the user.
        kind: ``\"words\"`` or ``\"definitions\"``.

    Returns:
        Basename such as ``Animals_words.csv``.
    """
    file_name = "".join([c for c in file_name if c.isalnum()]).rstrip()
    file_name = f"{file_name}_{kind}.csv"
    return file_name


def get_file_names_and_titles(sort_mode: SetSortMode = SetSortMode.LAST_USED) -> list[dict]:
    """Return stored sets with titles and metadata.

    The first database open also copies sets that are still only in
    ``files.csv``. ``use_count`` is the migrated balance plus later visits.

    Args:
        sort_mode: Ordering applied before returning entries.

    Returns:
        List of dicts with ``file_name``, ``title``, ``subtitle``,
        ``created_at``, ``last_used``, and ``use_count`` keys.
        ``file_name`` values are basenames such as ``Animals_words.csv``.
    """
    from learning_app.data.repository import list_catalog

    return sort_catalog_entries(list_catalog(), sort_mode)


def get_file_names() -> list:
    """Return basenames of stored sets.

    Returns:
        List of set basenames.
    """
    from learning_app.data.repository import list_basenames

    return list_basenames()


def generate_empty_files_data() -> None:
    """Create an empty ``files.csv`` catalog with the expected columns."""
    files_data_path = FilePathManager.get_files_data_path()

    df = pd.DataFrame(columns=_CATALOG_COLUMN_ORDER)
    df.to_csv(files_data_path, index=False)


def set_default_progress(file_name: str) -> None:
    """Reset learning statistics on an existing set without removing content.

    Card ``checks`` return to 0. Visit rows are left as they are.

    Args:
        file_name: Set basename or path.
    """
    from learning_app.data.repository import reset_card_progress

    reset_card_progress(file_name)


PROGRESS_UNITS_PER_WORD = 10


def count_progress_units(data: pd.DataFrame) -> int:
    """Return weighted progress of ``data`` in tenth-word units.

    Known ``1/1/0`` rows count as ``1`` (10 units), ``1/0/0`` and ``1/1/1``
    rows (one confirmation left to Known) count as ``0.5`` (5 units), ``1/0/1``
    rows (hard cards with one consecutive correct answer) count as ``0.3``
    (3 units), other checked rows (``0/0/1``) count as ``0.1`` (1 unit), and
    unverified ``0/0/0`` rows count as ``0``. The maximum is
    ``len(data) * PROGRESS_UNITS_PER_WORD``.

    Args:
        data: Set rows with the statistics columns.

    Returns:
        ``known * 10 + one_step_left * 5 + relearning_one * 3 + checked * 1``.
    """
    good_answer = data[StatsColumns.GOOD_ANSWER.value] == True
    in_a_row = data[StatsColumns.GOOD_ANSWERS_IN_A_ROW.value] == True
    word_to_learn = data[StatsColumns.WORD_TO_LEARN.value] == True

    known_mask = good_answer & in_a_row & ~word_to_learn
    one_step_left_mask = (good_answer & ~in_a_row & ~word_to_learn) | (
        good_answer & in_a_row & word_to_learn
    )
    relearning_one_mask = good_answer & ~in_a_row & word_to_learn
    unverified_mask = ~good_answer & ~in_a_row & ~word_to_learn

    known = int(known_mask.sum())
    one_step_left = int(one_step_left_mask.sum())
    relearning_one = int(relearning_one_mask.sum())
    checked = len(data) - known - one_step_left - relearning_one - int(unverified_mask.sum())
    return known * 10 + one_step_left * 5 + relearning_one * 3 + checked


def get_set_learn_progress(file_name: str) -> tuple[int, int]:
    """Return weighted learn progress without starting a learn session.

    Uses the same weights as the learn-menu bar (see
    ``count_progress_units``), in tenth-word units over
    ``total * PROGRESS_UNITS_PER_WORD``.

    Missing files or unreadable tables return ``(0, 0)``.

    Args:
        file_name: Set basename or path resolved by ``FilePathManager``.

    Returns:
        ``(units, max_units)`` in tenth-word weights.
    """
    try:
        data = load_set(file_name)
    except (OSError, pd.errors.EmptyDataError, pd.errors.ParserError, ValueError):
        return 0, 0

    total = len(data)
    required = (
        StatsColumns.GOOD_ANSWER.value,
        StatsColumns.GOOD_ANSWERS_IN_A_ROW.value,
        StatsColumns.WORD_TO_LEARN.value,
    )
    if total == 0 or not all(col in data.columns for col in required):
        return 0, int(total) * PROGRESS_UNITS_PER_WORD

    return count_progress_units(data), total * PROGRESS_UNITS_PER_WORD


def delate_set(file_name: str, file_not_exist: bool = False) -> None:
    """Remove a set, its cards, and its visits.

    The migration marker for a CSV that was copied in at startup stays, so
    the file is not imported again. A leftover CSV is deleted unless
    ``file_not_exist`` is set.

    Args:
        file_name: Set basename or path.
        file_not_exist: When ``True``, a CSV still on disk is left in place.
    """
    from learning_app.data.repository import delete_set

    delete_set(file_name)

    full_path = FilePathManager.get_csv_path(file_name)
    if not file_not_exist and os.path.exists(full_path):
        os.remove(full_path)

    from learning_app.tts.service import garbage_collect_tts_cache

    garbage_collect_tts_cache()


def add_new_file(file_name: str, title: str, subtitle: str = "") -> None:
    """Register a set. Overrides stay unset so the set inherits app settings.

    When the basename already exists, only the title and subtitle change.

    Args:
        file_name: Set basename or path; only the basename is stored.
        title: Display title for tiles.
        subtitle: Optional secondary text.
    """
    from learning_app.data.repository import add_set

    add_set(file_name, title, subtitle)


def update_set_metadata(file_name: str, title: str, subtitle: str = "") -> None:
    """Update the display title and subtitle of a stored set.

    Args:
        file_name: Set basename or path.
        title: New display title.
        subtitle: New secondary text (may be empty).
    """
    from learning_app.data.repository import update_metadata

    update_metadata(file_name, title, subtitle)


def record_set_use(file_name: str) -> None:
    """Mark a set as opened from its tile.

    Sets ``last_used`` and appends one visit row. ``use_count`` stays at the
    balance copied from the old catalog; the tile total adds the visit rows
    on top of that balance.

    Args:
        file_name: Set basename or path.
    """
    from learning_app.data.repository import open_visit

    open_visit(file_name)


def create_empty_set(kind: str) -> pd.DataFrame:
    """Return an empty typed DataFrame for a new words or definitions set.

    Args:
        kind: ``\"words\"`` or ``\"definitions\"``.

    Returns:
        Empty DataFrame with content and statistics columns.

    Raises:
        AssertionError: If ``kind`` is not supported.
    """
    assert kind in ["words", "definitions"], "The kind must be 'words' or 'definitions'."
    column_types_words = {
        PartsOfSpeech.VERB.value: str,
        PartsOfSpeech.PERSON.value: str,
        PartsOfSpeech.THING.value: str,
        PartsOfSpeech.ADJECTIVE.value: str,
        PartsOfSpeech.ADVERB.value: str,
        StatsColumns.CORRECT_ANSWERS.value: int,
        StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: bool,
        StatsColumns.GOOD_ANSWER.value: bool,
        StatsColumns.WORD_TO_LEARN.value: bool,
        CHECKS_COLUMN: int,
    }

    column_types_definitions = {
        WordDefinitions.DEFINITION.value: str,
        WordDefinitions.WORD.value: str,
        EXAMPLE_SENTENCE_COLUMN: str,
        StatsColumns.CORRECT_ANSWERS.value: int,
        StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: bool,
        StatsColumns.GOOD_ANSWER.value: bool,
        StatsColumns.WORD_TO_LEARN.value: bool,
        CHECKS_COLUMN: int,
    }

    if kind == "words":
        df = pd.DataFrame({
            PartsOfSpeech.VERB.value: [],
            PartsOfSpeech.PERSON.value: [],
            PartsOfSpeech.THING.value: [],
            PartsOfSpeech.ADJECTIVE.value: [],
            PartsOfSpeech.ADVERB.value: [],
            StatsColumns.CORRECT_ANSWERS.value: [],
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [],
            StatsColumns.GOOD_ANSWER.value: [],
            StatsColumns.WORD_TO_LEARN.value: [],
            CHECKS_COLUMN: [],
        }).astype(column_types_words)
        return df

    elif kind == "definitions":
        df = pd.DataFrame({
            WordDefinitions.DEFINITION.value: [],
            WordDefinitions.WORD.value: [],
            EXAMPLE_SENTENCE_COLUMN: [],
            StatsColumns.CORRECT_ANSWERS.value: [],
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [],
            StatsColumns.GOOD_ANSWER.value: [],
            StatsColumns.WORD_TO_LEARN.value: [],
            CHECKS_COLUMN: [],
        }).astype(column_types_definitions)
        return df


class AppData:
    """In-memory learning session over one set CSV.

    Loads the set, draws practice index groups from statistics columns, and
    saves progress after each answer. Catalog and empty-set helpers remain
    module-level functions outside this class.

    Attributes:
        last_group_of_indexes: Class-level list of indexes from the last drawn
            group when ``draw_index_group(save_indexes_in_class_art=True)``.
        words: Loaded set DataFrame.
        file_name: Set path or basename used for load/save.
        kind: ``\"words\"`` or ``\"definitions\"``.
    """

    last_group_of_indexes = []

    def __init__(self, file_name: str):
        """Load ``file_name`` and prepare the first practice group.

        Args:
            file_name: Set basename or path ending in ``_words.csv`` or
                ``_definitions.csv``.

        Raises:
            Exception: If the kind suffix is invalid.
            AssertionError: If required content or statistics columns are
                missing.
        """
        self.words = load_set(file_name)
        self.file_name = file_name
        self.practice_step = self._load_practice_step()
        self.current_group_of_indexes = []
        self.place_of_group_index = 0
        self.len_of_group = 0
        self.kind = get_kind_of_file_and_validate(file_name)
        self.draw_index_group()
        self.current_word_index = 0
        self.current_word_row = self.words.loc[self.current_word_index]

        self.stats_columns = [
            StatsColumns.CORRECT_ANSWERS.value,
            StatsColumns.GOOD_ANSWER.value,
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value,
            StatsColumns.WORD_TO_LEARN.value,
            CHECKS_COLUMN,
        ]

        if self.kind not in ["words", "definitions"]:
            raise Exception("The kind must be 'words' or 'definitions'.")

        if self.kind == "words":
            assert PartsOfSpeech.VERB.value in self.words.columns and \
                   PartsOfSpeech.PERSON.value in self.words.columns and \
                   PartsOfSpeech.THING.value in self.words.columns and \
                   PartsOfSpeech.ADJECTIVE.value in self.words.columns and \
                   PartsOfSpeech.ADVERB.value in self.words.columns \
                   , "The columns must be: verb, person, thing, adjective, adverb."

        elif self.kind == "definitions":
            assert WordDefinitions.DEFINITION.value in self.words.columns and \
                   WordDefinitions.WORD.value in self.words.columns \
                   , "The columns must be: definition, word."

        for col in self.stats_columns:
            assert col in self.words.columns, f"The column {col} is missing."

    def _load_practice_step(self) -> int:
        from learning_app.data.repository import get_set_practice_step

        return get_set_practice_step(self.file_name)

    def _row_int(self, index, column: str, default: int = 0) -> int:
        if column not in self.words.columns:
            return default
        value = self.words.at[index, column]
        if value is None:
            return default
        try:
            if pd.isna(value):
                return default
            return int(value)
        except (TypeError, ValueError):
            return default

    def _row_mistakes(self, index) -> int:
        checks = max(self._row_int(index, CHECKS_COLUMN, 0), 0)
        correct = max(self._row_int(index, StatsColumns.CORRECT_ANSWERS.value, 0), 0)
        return max(checks - correct, 0)

    def row_mistakes(self, index=None) -> int:
        """Return lifetime mistake count ``max(checks - correct_answers, 0)`` for a row."""
        target = self.current_word_index if index is None else index
        return self._row_mistakes(target)

    def _row_streak(self, index) -> int:
        if STREAK_COLUMN in self.words.columns:
            value = self.words.at[index, STREAK_COLUMN]
            if value is not None:
                try:
                    if not pd.isna(value):
                        return max(int(value), 0)
                except (TypeError, ValueError):
                    pass
        good = bool(self.words.at[index, StatsColumns.GOOD_ANSWER.value])
        if not good:
            return 0
        in_a_row = bool(self.words.at[index, StatsColumns.GOOD_ANSWERS_IN_A_ROW.value])
        word_to_learn = bool(self.words.at[index, StatsColumns.WORD_TO_LEARN.value])
        if in_a_row:
            if not word_to_learn and self._row_mistakes(index) >= 1:
                return 3
            return 2
        return 1

    def _ensure_scheduling_columns(self) -> None:
        if STREAK_COLUMN not in self.words.columns:
            self.words[STREAK_COLUMN] = 0
        if LAST_CHECKED_STEP_COLUMN not in self.words.columns:
            self.words[LAST_CHECKED_STEP_COLUMN] = 0
        if LAST_CHECKED_AT_COLUMN not in self.words.columns:
            self.words[LAST_CHECKED_AT_COLUMN] = None

    def draw_index_group(self, save_indexes_in_class_art: bool = False) -> int:
        """Draw row indexes for the next practice group.

        The group is capped by this set's ``queue_size`` and keeps the active
        in-progress working set bounded by ``3 * queue_size`` so new cards do
        not bury confirmations in large sets.

        Active cards respect difficulty-based cooldowns (measured in graded
        checks via ``practice_step``): failed cards (``0/0/1``) are due
        immediately, hard single-streak cards (``1/0/1``) after ``queue_size``
        checks, and easy single-streak (``1/0/0``) or hard double-streak
        (``1/1/1``) cards after ``2 * queue_size`` checks.

        Args:
            save_indexes_in_class_art: When ``True``, store the drawn unique
                indexes on ``AppData.last_group_of_indexes``.

        Returns:
            Number of indexes in the new group, or ``0`` when none are
            available.
        """
        from learning_app.data.set_settings import effective_set_settings

        limit = effective_set_settings(self.file_name).queue_size
        working_cap = 3 * limit
        current_step = self.practice_step

        unverified: list[tuple[int, int, object]] = []
        due_active: list[tuple[int, int, int, int, int, object]] = []
        waiting_active: list[tuple[int, int, int, int, int, object]] = []

        for pos, index in enumerate(self.words.index):
            good = bool(self.words.at[index, StatsColumns.GOOD_ANSWER.value])
            in_a_row = bool(self.words.at[index, StatsColumns.GOOD_ANSWERS_IN_A_ROW.value])
            word_to_learn = bool(self.words.at[index, StatsColumns.WORD_TO_LEARN.value])

            if good and in_a_row and not word_to_learn:
                continue

            correct = max(self._row_int(index, StatsColumns.CORRECT_ANSWERS.value, 0), 0)

            if not good and not in_a_row and not word_to_learn:
                unverified.append((correct, pos, index))
                continue

            mistakes = self._row_mistakes(index)
            streak = self._row_streak(index)
            last_step = max(self._row_int(index, LAST_CHECKED_STEP_COLUMN, 0), 0)
            elapsed = max(current_step - last_step, 0)

            if not good and word_to_learn:
                cooldown = 0
                priority = 0
            elif good and not in_a_row and word_to_learn:
                cooldown = limit
                priority = 1
            elif good and in_a_row and word_to_learn:
                cooldown = 2 * limit
                priority = 1
            elif good and not in_a_row and not word_to_learn:
                cooldown = 2 * limit
                priority = 2
            else:
                cooldown = 0
                priority = 0

            if elapsed >= cooldown:
                overdue = elapsed - cooldown
                due_active.append((priority, -mistakes, -overdue, correct, pos, index))
            else:
                waiting_active.append((last_step, -mistakes, streak, correct, pos, index))

        selected: list[object] = []

        due_active.sort()
        for entry in due_active[:limit]:
            selected.append(entry[-1])

        if len(selected) < limit:
            active_count = len(due_active) + len(waiting_active)
            new_slots = min(limit - len(selected), max(0, working_cap - active_count))
            if new_slots > 0 and unverified:
                unverified.sort()
                for entry in unverified[:new_slots]:
                    selected.append(entry[-1])

        if len(selected) < limit and waiting_active:
            waiting_active.sort()
            for entry in waiting_active[: limit - len(selected)]:
                selected.append(entry[-1])

        number_of_indexes = len(selected)
        if number_of_indexes == 0:
            return 0

        indexes = rd.sample(selected, number_of_indexes)
        self.current_group_of_indexes = indexes
        self.place_of_group_index = 0
        self.len_of_group = number_of_indexes

        if save_indexes_in_class_art:
            self.__class__.last_group_of_indexes = list(indexes)

        return number_of_indexes

    def requeue_current_row(self, offset: int) -> None:
        """Re-insert the current row later in the active practice group."""
        step_offset = max(int(offset), 0)
        insert_at = min(
            self.place_of_group_index + step_offset,
            len(self.current_group_of_indexes),
        )
        self.current_group_of_indexes.insert(insert_at, self.current_word_index)
        self.len_of_group = len(self.current_group_of_indexes)

    def __get_next_index(self):
        ret = self.current_group_of_indexes[self.place_of_group_index]
        self.place_of_group_index += 1

        if self.place_of_group_index == self.len_of_group:
            self.current_group_of_indexes = []
            self.place_of_group_index = 0
            self.len_of_group = 0

        return ret

    def draw_new_row(self) -> None:
        """Advance to the next index in the current practice group."""
        self.current_word_index = self.__get_next_index()
        self.current_word_row = self.words.loc[self.current_word_index]

    def _hidden_columns(self) -> set[str]:
        return set(self.stats_columns) | {
            CARD_ID_COLUMN,
            STREAK_COLUMN,
            LAST_CHECKED_STEP_COLUMN,
            LAST_CHECKED_AT_COLUMN,
        }

    def get_current_row(self) -> pd.Series:
        """Return the current content row without statistics or the card id."""
        row = self.current_word_row.dropna()
        hidden = [column for column in self._hidden_columns() if column in row.index]
        if not hidden:
            return row
        return row.drop(labels=hidden)

    def get_current_words_list(self) -> list:
        """Return the current content row values as a list."""
        return self.get_current_row().tolist()

    def colnames_in_WordFields(self) -> list:
        """Return content column names for the current row (no stats)."""
        hidden = self._hidden_columns()
        return [col for col in self.current_word_row.index if col not in hidden]

    def is_one_correct_from_known(self, index=None) -> bool:
        """Return whether one more correct answer would mark this card Known.

        Uses the same streak rule as ``good_answer_at_current_row``. A card
        with no mistakes and not on the learning path needs streak 2
        (``1/0/0``). A card with a mistake or ``word_to_learn`` needs streak 3
        (``1/1/1``). ``1/0/1`` still needs two correct answers.

        Args:
            index: Row to inspect. Defaults to the current practice row.
        """
        target = self.current_word_index if index is None else index
        mistakes = self._row_mistakes(target)
        word_to_learn = bool(self.words.at[target, StatsColumns.WORD_TO_LEARN.value])
        required_streak = 3 if (mistakes >= 1 or word_to_learn) else 2
        return self._row_streak(target) + 1 == required_streak

    def good_answer_at_current_row(self) -> None:
        """Record a correct answer, update statistics flags, and save the card."""
        idx = self.current_word_index
        mistakes = self._row_mistakes(idx)
        prev_word_to_learn = bool(self.words.at[idx, StatsColumns.WORD_TO_LEARN.value])
        required_streak = 3 if (mistakes >= 1 or prev_word_to_learn) else 2
        new_streak = self._row_streak(idx) + 1

        self.words.at[idx, StatsColumns.CORRECT_ANSWERS.value] += 1
        self.words.at[idx, StatsColumns.GOOD_ANSWER.value] = True
        self.words.at[idx, StatsColumns.GOOD_ANSWERS_IN_A_ROW.value] = new_streak >= 2
        self.words.at[idx, StatsColumns.WORD_TO_LEARN.value] = (
            required_streak == 3 and new_streak < required_streak
        )

        self._ensure_scheduling_columns()
        self.words.at[idx, STREAK_COLUMN] = new_streak
        self._increment_checks()
        self._advance_practice_step()
        self._persist_current_card(correct=True)

    def bad_answer_at_current_row(self) -> None:
        """Record an incorrect answer, mark the row to learn, and save the card."""
        idx = self.current_word_index
        self.words.at[idx, StatsColumns.GOOD_ANSWER.value] = False
        self.words.at[idx, StatsColumns.GOOD_ANSWERS_IN_A_ROW.value] = False
        self.words.at[idx, StatsColumns.WORD_TO_LEARN.value] = True

        self._ensure_scheduling_columns()
        self.words.at[idx, STREAK_COLUMN] = 0
        self._increment_checks()
        self._advance_practice_step()
        self._persist_current_card(correct=False)

    def _advance_practice_step(self) -> None:
        self.practice_step += 1
        self._ensure_scheduling_columns()
        self.words.at[self.current_word_index, LAST_CHECKED_STEP_COLUMN] = self.practice_step
        self.words.at[self.current_word_index, LAST_CHECKED_AT_COLUMN] = (
            datetime.now(UTC).replace(microsecond=0).isoformat()
        )

    def _increment_checks(self) -> None:
        index = self.current_word_index
        if CHECKS_COLUMN not in self.words.columns:
            self.words[CHECKS_COLUMN] = 0
        current = self.words.at[index, CHECKS_COLUMN]
        if pd.isna(current):
            current = 0
        self.words.at[index, CHECKS_COLUMN] = int(current) + 1

    def _persist_current_card(self, *, correct: bool) -> None:
        from learning_app.data.repository import current_visit_id, save_card_answer

        card_id = self.words.at[self.current_word_index, CARD_ID_COLUMN]
        save_card_answer(
            str(card_id),
            self.words.loc[self.current_word_index],
            correct=correct,
            visit_id=current_visit_id(self.file_name),
        )

    def it_is_not_last_index_of_group(self) -> bool:
        """Return whether the current group still has unread indexes."""
        return self.place_of_group_index != self.len_of_group

    def number_of_known_words(self) -> int:
        """Count rows in the fully learned statistics state."""
        temp_words = self.words[(self.words[StatsColumns.GOOD_ANSWER.value] == True) &
                                (self.words[StatsColumns.GOOD_ANSWERS_IN_A_ROW.value] == True) &
                                (self.words[StatsColumns.WORD_TO_LEARN.value] == False)]

        if temp_words.empty:
            return 0
        else:
            return len(temp_words)

    def number_of_learning_words(self) -> int:
        """Count rows that are actively in the learning queue."""
        temp_words = self.words[(self.words[StatsColumns.GOOD_ANSWER.value] == False) &
                                (self.words[StatsColumns.GOOD_ANSWERS_IN_A_ROW.value] == False) &
                                (self.words[StatsColumns.WORD_TO_LEARN.value] == False)]

        subtract = 0

        if not temp_words.empty:
            subtract = len(temp_words)

        return len(self.words) - self.number_of_known_words() - subtract

    def number_of_all_words(self) -> int:
        """Return the total number of rows in the loaded set."""
        return len(self.words)

    def progress_points(self) -> int:
        """Return weighted progress in tenth-word units (see ``count_progress_units``)."""
        return count_progress_units(self.words)

    def max_progress_points(self) -> int:
        """Return the progress value of a fully Known set."""
        return self.number_of_all_words() * PROGRESS_UNITS_PER_WORD

    def are_all_words_learned(self) -> bool:
        """Return whether every row is in the fully learned state."""
        if self.number_of_known_words() == self.number_of_all_words():
            return True
        else:
            return False

    def refresh(self) -> None:
        """Reload the set from the database into ``words``."""
        self.words = load_set(self.file_name)
        self.practice_step = self._load_practice_step()

    @classmethod
    def was_this_index_drawn(cls, index: int) -> bool:
        """Return whether ``index`` was in the last saved practice group.

        Args:
            index: Row index to look up in ``last_group_of_indexes``.
        """
        return index in cls.last_group_of_indexes

    @classmethod
    def delete_last_group_of_indexes(cls) -> None:
        """Clear ``last_group_of_indexes``."""
        cls.last_group_of_indexes = []

    def colnames_with_nan(self) -> list:
        """Return content column names that are empty on the current words row.

        Raises:
            Exception: If the loaded set is not a words set.
        """
        if self.kind != "words":
            raise Exception("This method is only for the 'words' kind.")

        hidden = self._hidden_columns()
        return [
            name
            for name in self.current_word_row[self.current_word_row.isnull()].index.tolist()
            if name not in hidden
        ]

    @staticmethod
    def create_data_file_words(file_name: str, title: str, subtitle: str = "") -> None:
        """Create an empty set CSV and register it in the catalog.

        Despite the historical name, ``file_name`` may be a words or
        definitions set; the kind is taken from the suffix.

        Args:
            file_name: Target basename ending in ``_words.csv`` or
                ``_definitions.csv``.
            title: Catalog title.
            subtitle: Optional catalog subtitle.
        """
        files_data_path = FilePathManager.get_files_data_path()
        if not os.path.exists(files_data_path):
            generate_empty_files_data()

        kind = get_kind_of_file_and_validate(file_name)

        df = create_empty_set(kind)
        save_set(df, file_name)

        add_new_file(file_name, title, subtitle)
