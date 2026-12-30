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

    for bad_name in ("..", ".", "", str(csv_dir / "..")):
        with pytest.raises(ValueError, match="Invalid CSV file name"):
            FilePathManager.get_csv_path(bad_name)

    outside_dir = tmp_path / "outside_dir"
    outside_dir.mkdir()
    symlink_dir = csv_dir / "linked_out"
    symlink_dir.symlink_to(outside_dir, target_is_directory=True)
    escaped = str(symlink_dir / "Secret_words.csv")
    assert Path(FilePathManager.get_csv_path(escaped)).resolve() == (csv_dir / "Secret_words.csv").resolve()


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


def test_record_review_grade_returns_none_for_deleted_card(tmp_path, monkeypatch):
    """Grading a card_id that no longer exists must return None instead of raising IntegrityError."""
    from learning_app.data.review_service import record_review_grade
    from learning_app.data.srs import ReviewRating

    _setup_temp_storage(tmp_path, monkeypatch)
    assert record_review_grade("missing-card-id", ReviewRating.GOOD) is None


def test_review_session_skips_deleted_card_on_grade_and_exclude(tmp_path, monkeypatch):
    """If the active card is deleted externally, grading or excluding skips it and advances cleanly."""
    from types import SimpleNamespace

    import flet as ft

    from learning_app.data.app_data import add_new_file
    from learning_app.data.srs import ReviewRating
    from learning_app.ui.app_chrome import AppChrome
    from learning_app.ui.app_session import AppSession
    from learning_app.ui.route_paths import REVIEW_SESSION_ROUTE
    from learning_app.ui.screens.review_session_control import ReviewSessionControl

    _setup_temp_storage(tmp_path, monkeypatch)

    for fname, title, word in (
        ("SetA_definitions.csv", "Set A", "alpha"),
        ("SetB_definitions.csv", "Set B", "beta"),
    ):
        df = create_empty_set("definitions")
        df.loc[0] = [f"definition of {word}", word, "", 2, True, True, False, 2]
        save_set(df, fname)
        add_new_file(fname, title, "")

    prev_page = AppSession._page
    prev_appbar = AppChrome._appbar
    prev_bottom = AppChrome._bottom_appbar
    AppChrome._appbar = ft.AppBar()
    AppChrome._bottom_appbar = ft.BottomAppBar()
    page = SimpleNamespace(
        on_keyboard_event=None,
        update=lambda: None,
        show_dialog=lambda _d: None,
        width=800,
        height=700,
        window=SimpleNamespace(width=800, height=700),
        platform=None,
        route=REVIEW_SESSION_ROUTE,
        padding=None,
        views=[],
    )
    AppSession.set_page(page)
    try:
        session = ReviewSessionControl(page=page, width=360)
        assert session.initial_count == 2
        first_item = session._current_item
        assert first_item is not None

        # Delete the set owning the currently displayed card before the user grades it
        repository.delete_set(first_item.set_file_name)
        session.on_show_answer_click()
        session.grade_current_card(ReviewRating.GOOD)

        assert session.initial_count == 1
        assert session.rating_counts[ReviewRating.GOOD] == 0
        assert session._current_item is not None
        assert session._current_item.card_id != first_item.card_id

        # Delete the second set too and test clicking Exclude skips it and finishes session
        second_item = session._current_item
        repository.delete_set(second_item.set_file_name)
        session.on_exclude_click()

        assert session.initial_count == 0
        assert session._current_item is None
        assert session.summary_container.visible is True
    finally:
        AppSession.set_page(prev_page)
        AppChrome._appbar = prev_appbar
        AppChrome._bottom_appbar = prev_bottom


