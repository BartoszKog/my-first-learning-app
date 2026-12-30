"""Regression tests for data-layer storage and path-boundary bugs."""

import os
from pathlib import Path

import pandas as pd
import pytest

from learning_app.data import repository
from learning_app.data.app_data import (
    create_empty_set,
    load_set,
    save_set,
    set_file_exists,
)
from learning_app.data.constants import CARD_ID_COLUMN, StatsColumns, WordDefinitions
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


def test_save_set_frame_with_duplicate_card_ids_preserves_all_rows(tmp_path, monkeypatch):
    """Duplicate card_id entries in a saved frame must not silently drop cards."""
    _setup_temp_storage(tmp_path, monkeypatch)

    df = create_empty_set("definitions")
    df.loc[0] = ["first def", "first", "", 0, False, False, False, 0]
    save_set(df, "DupIds_definitions.csv")

    loaded = load_set("DupIds_definitions.csv")
    existing_id = loaded.loc[0, CARD_ID_COLUMN]

    dup_row = loaded.iloc[0].copy()
    dup_row[WordDefinitions.WORD.value] = "second"
    dup_row[WordDefinitions.DEFINITION.value] = "second def"
    dup_row[CARD_ID_COLUMN] = existing_id
    combined = pd.concat([loaded, pd.DataFrame([dup_row])], ignore_index=True)

    save_set(combined, "DupIds_definitions.csv")
    after = load_set("DupIds_definitions.csv")

    assert len(after) == 2
    assert list(after[WordDefinitions.WORD.value]) == ["first", "second"]
    assert after.loc[0, CARD_ID_COLUMN] == existing_id
    assert after.loc[1, CARD_ID_COLUMN] != existing_id
    assert list(after.index) == [0, 1]
    assert int(after.loc[0, StatsColumns.CORRECT_ANSWERS.value]) == 0


def test_get_csv_path_rejects_sibling_prefix_and_parent_traversal(tmp_path, monkeypatch):
    """Paths merely sharing a string prefix or traversing via '..' must stay in csv_files."""
    _setup_temp_storage(tmp_path, monkeypatch)
    csv_dir = Path(FilePathManager.get_csv_dir())

    sibling_path = str(csv_dir.parent / "csv_files_backup" / "Set_words.csv")
    resolved_sibling = FilePathManager.get_csv_path(sibling_path)
    assert Path(resolved_sibling).resolve() == (csv_dir / "Set_words.csv").resolve()

    traversal_path = os.path.join(str(csv_dir), "..", "learning.sqlite")
    resolved_traversal = FilePathManager.get_csv_path(traversal_path)
    assert Path(resolved_traversal).resolve() == (csv_dir / "learning.sqlite").resolve()

    valid_in_dir = str(csv_dir / "AlreadyHere_words.csv")
    assert Path(FilePathManager.get_csv_path(valid_in_dir)).resolve() == Path(valid_in_dir).resolve()


def test_save_set_rejects_empty_zero_card_frame(tmp_path, monkeypatch):
    """Saving a 0-card DataFrame must raise ValueError and must not persist an empty set."""
    _setup_temp_storage(tmp_path, monkeypatch)

    empty = create_empty_set("definitions")
    with pytest.raises(ValueError, match="no cards"):
        save_set(empty, "EmptyNew_definitions.csv")
    assert not set_file_exists("EmptyNew_definitions.csv")

    # Existing set with 1 card must also refuse being overwritten with 0 cards
    non_empty = create_empty_set("definitions")
    non_empty.loc[0] = ["a fruit", "apple", "", 0, False, False, False, 0]
    save_set(non_empty, "KeepMe_definitions.csv")

    with pytest.raises(ValueError, match="no cards"):
        save_set(empty, "KeepMe_definitions.csv")
    assert len(load_set("KeepMe_definitions.csv")) == 1


