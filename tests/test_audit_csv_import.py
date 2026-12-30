"""Regression tests for CSV import validation and repair bugs."""

from pathlib import Path

from learning_app.data import repository
from learning_app.data.app_data import get_file_names, load_set
from learning_app.data.constants import CHECKS_COLUMN, StatsColumns, Warnings
from learning_app.data.csv_processor import CSVProcessor
from learning_app.data.file_path_manager import FilePathManager


def _setup_temp_storage(tmp_path: Path, monkeypatch) -> Path:
    data_dir = tmp_path / "app_data"
    data_dir.mkdir()
    monkeypatch.setattr(FilePathManager, "_data_dir", str(data_dir))
    monkeypatch.setattr(FilePathManager, "_temp_dir", str(tmp_path / "temp"))
    monkeypatch.setattr(FilePathManager, "_initialized", False)
    repository.reset_storage()
    FilePathManager.initialize()
    return data_dir


def test_save_set_with_specific_actions_preserves_checks_when_keeping_statistics(
    tmp_path, monkeypatch
):
    """Keeping statistics via the repair path must preserve the checks column (mistake count)."""
    _setup_temp_storage(tmp_path, monkeypatch)

    # Plain .csv filename triggers requires_specific_actions=True even with valid stats.
    csv_path = tmp_path / "exported_vocab.csv"
    csv_path.write_text(
        ",definition,word,example_sentence,correct_answers,good_answers_in_a_row,good_answer,word_to_learn,checks\n"
        "0,a fruit,apple,,1,False,True,True,5\n"
        "1,a color,blue,,2,True,True,False,2\n",
        encoding="utf-8",
    )

    result = CSVProcessor.validate_file(str(csv_path))
    assert result["is_valid"] is True
    assert result["requires_specific_actions"] is True
    assert result["has_statistics"] is True

    CSVProcessor.save_set_with_specific_actions(
        str(csv_path),
        csv_path.name,
        "Exported Vocab",
        "",
        result["data_type"],
        result["has_statistics"],
        result["warnings"],
        keep_statistics=True,
    )

    saved_names = get_file_names()
    assert len(saved_names) == 1
    loaded = load_set(saved_names[0])
    assert list(loaded[StatsColumns.CORRECT_ANSWERS.value]) == [1, 2]
    assert list(loaded[CHECKS_COLUMN]) == [5, 2]


def test_validate_file_does_not_treat_numeric_content_column_as_index(tmp_path):
    """A CSV without an index whose first required column holds unique numbers must be valid."""
    csv_path = tmp_path / "numbers_definitions.csv"
    csv_path.write_text(
        "word,definition\n"
        "1,one\n"
        "2,two\n"
        "3,three\n",
        encoding="utf-8",
    )

    result = CSVProcessor.validate_file(str(csv_path))
    assert result["is_valid"] is True, f"Unexpected errors: {result['errors']}"
    assert result["data_type"] == "definitions"
    assert Warnings.FIRST_COLUMN_NOT_INDEX.value in result["warnings"]


def test_validate_file_accepts_uppercase_csv_extension(tmp_path):
    """Uppercase .CSV filenames should be recognized as CSV files."""
    csv_path = tmp_path / "VOCAB_DEFINITIONS.CSV"
    csv_path.write_text(
        "definition,word\n"
        "a fruit,apple\n"
        "a color,blue\n",
        encoding="utf-8",
    )

    result = CSVProcessor.validate_file(str(csv_path), original_name="VOCAB_DEFINITIONS.CSV")
    assert result["is_valid"] is True, f"Unexpected errors: {result['errors']}"
    assert result["data_type"] == "definitions"


def test_validate_and_repair_treats_whitespace_only_cells_as_empty(tmp_path, monkeypatch):
    """Whitespace-only content cells must be detected as empty and dropped during repair."""
    _setup_temp_storage(tmp_path, monkeypatch)

    csv_path = tmp_path / "spaces_definitions.csv"
    csv_path.write_text(
        ",definition,word\n"
        "0,a fruit,apple\n"
        "1,   ,blank_def\n"
        "2,blank word,   \n",
        encoding="utf-8",
    )

    result = CSVProcessor.validate_file(str(csv_path))
    assert result["is_valid"] is True
    assert Warnings.INSUFFICIENT_NON_EMPTY_VALUES.value in result["warnings"]
    assert result["requires_specific_actions"] is True

    CSVProcessor.save_set_with_specific_actions(
        str(csv_path),
        csv_path.name,
        "Spaces",
        "",
        result["data_type"],
        result["has_statistics"],
        result["warnings"],
        keep_statistics=False,
    )

    saved_names = get_file_names()
    loaded = load_set(saved_names[0])
    assert len(loaded) == 1
    assert loaded.loc[0, "word"] == "apple"


def test_validate_file_does_not_treat_boolean_first_column_as_index(tmp_path):
    """A leading boolean column with unique True/False values must not be swallowed as index."""
    csv_path = tmp_path / "bool_first_definitions.csv"
    csv_path.write_text(
        "flag,definition,word\n"
        "True,a fruit,apple\n"
        "False,a color,blue\n",
        encoding="utf-8",
    )

    result = CSVProcessor.validate_file(str(csv_path))
    assert result["is_valid"] is True, f"Unexpected errors: {result['errors']}"
    assert Warnings.FIRST_COLUMN_NOT_INDEX.value in result["warnings"]
    assert Warnings.UNNECESSARY_COLUMNS.value in result["warnings"]


def test_csv_save_does_not_leave_orphan_empty_set_when_all_rows_dropped(tmp_path, monkeypatch):
    """If save_set rejects a 0-card frame during CSV import, no empty set may be left in DB."""
    import pytest

    _setup_temp_storage(tmp_path, monkeypatch)

    empty_csv = tmp_path / "all_blank_definitions.csv"
    empty_csv.write_text(
        ",definition,word\n"
        "0,   ,apple\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="no cards"):
        CSVProcessor.save_set_with_specific_actions(
            str(empty_csv),
            empty_csv.name,
            "All Blank",
            "",
            "definitions",
            False,
            [Warnings.INSUFFICIENT_NON_EMPTY_VALUES.value],
            keep_statistics=False,
        )

    assert get_file_names() == []

    header_only = tmp_path / "header_only_definitions.csv"
    header_only.write_text(",definition,word\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no cards"):
        CSVProcessor.save_set_with_no_specific_actions(
            str(header_only),
            header_only.name,
            "Header Only",
            "",
            False,
        )

    assert get_file_names() == []
