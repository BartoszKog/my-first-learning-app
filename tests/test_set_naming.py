"""Tests for shared set naming, capitalization, export filenames, and import suggestions."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from learning_app.data.app_data import (
    add_new_file,
    get_file_names,
    get_file_names_and_titles,
    save_set,
)
from learning_app.data.app_data import (
    sanitize_file_name as app_data_sanitize_file_name,
)
from learning_app.data.constants import TITLE_MAX_LENGTH
from learning_app.data.csv_processor import CSVProcessor
from learning_app.data.set_naming import (
    build_export_file_name,
    capitalize_first,
    sanitize_file_name,
    set_suffix_for_kind,
    title_from_file_name,
)
from learning_app.ui.app_session import AppSession
from learning_app.ui.components.content_tile import ContentTile
from learning_app.ui.screens.create_set_menu import CreateSetMenu
from learning_app.ui.screens.import_export_control import ImportExportControl


def _write_definitions_csv(path: Path) -> Path:
    df = pd.DataFrame(
        {
            "definition": ["a domestic feline"],
            "word": ["cat"],
            "correct_answers": [0],
            "good_answer": [False],
            "good_answers_in_a_row": [False],
            "word_to_learn": [False],
        }
    )
    df.to_csv(path, index=True)
    return path


def _write_words_csv(path: Path) -> Path:
    df = pd.DataFrame(
        {
            "verb": ["create"],
            "person": ["creator"],
            "thing": ["creation"],
            "adjective": ["creative"],
            "adverb": ["creatively"],
        }
    )
    df.to_csv(path, index=True)
    return path


def test_capitalize_first_preserves_subsequent_casing_and_long_subtitles():
    assert capitalize_first("demo EN-PL") == "Demo EN-PL"
    assert capitalize_first("  english B2 Vocab  ") == "English B2 Vocab"
    assert capitalize_first("ćwiczenia C1") == "Ćwiczenia C1"
    assert capitalize_first("EN-PL") == "EN-PL"
    assert capitalize_first("a") == "A"
    assert capitalize_first("") == ""
    assert capitalize_first("   ") == ""
    assert capitalize_first(None) == ""

    long_subtitle = "słówka z rozdziału C1 - powtórka przed egzaminem\ndruga linia B2"
    assert len(long_subtitle) > TITLE_MAX_LENGTH
    assert capitalize_first(long_subtitle) == (
        "Słówka z rozdziału C1 - powtórka przed egzaminem\ndruga linia B2"
    )


def test_build_export_file_name_preserves_spaces_and_sanitizes_forbidden_chars():
    assert build_export_file_name("Demo Word formation", "words") == (
        "Demo Word formation_words.csv"
    )
    assert build_export_file_name("Demo EN-PL", "definitions") == (
        "Demo EN-PL_definitions.csv"
    )
    assert build_export_file_name("EN/PL: B2*C1?", "definitions") == (
        "EN PL B2 C1_definitions.csv"
    )
    assert build_export_file_name("  Moje   słówka B2... ", "words") == (
        "Moje słówka B2_words.csv"
    )
    assert build_export_file_name("???", "words") == "Set_words.csv"
    assert build_export_file_name("", "definitions") == "Set_definitions.csv"

    with pytest.raises(ValueError):
        build_export_file_name("Title", "unknown")


def test_sanitize_file_name_strips_suffixes_and_handles_empty_stem():
    assert sanitize_file_name is app_data_sanitize_file_name
    assert sanitize_file_name("Moje slowka B2", "words") == "MojeslowkaB2_words.csv"
    assert sanitize_file_name("my_vocab.csv", "words") == "myvocab_words.csv"
    assert sanitize_file_name("Animals_words.csv", "definitions") == (
        "Animals_definitions.csv"
    )
    assert sanitize_file_name("Demo EN-PL_definitions.csv", "definitions") == (
        "DemoENPL_definitions.csv"
    )
    assert sanitize_file_name("---", "words") == "set_words.csv"
    assert set_suffix_for_kind("words") == "_words.csv"
    assert set_suffix_for_kind("definitions") == "_definitions.csv"


def test_title_from_file_name_replaces_underscores_and_supports_plain_csv():
    assert title_from_file_name("Demo EN-PL_definitions.csv") == "Demo EN-PL"
    assert title_from_file_name("english_B2_vocab_words.csv") == "English B2 vocab"
    assert title_from_file_name("moje_słówka_C1.csv", allow_plain_csv=True) == (
        "Moje słówka C1"
    )
    assert title_from_file_name("moje_słówka_C1.csv", allow_plain_csv=False) == ""
    assert title_from_file_name("_words.csv", fallback="_words.csv") == "_words.csv"
    assert title_from_file_name("___ .csv", allow_plain_csv=True, fallback="X") == "X"


def test_export_import_round_trip_and_plain_csv_name_suggestion(tmp_path: Path):
    source_path = _write_definitions_csv(tmp_path / "temp_upload.csv")

    exported_name = build_export_file_name("Demo EN-PL", "definitions")
    assert exported_name == "Demo EN-PL_definitions.csv"

    round_trip = CSVProcessor.validate_file(str(source_path), original_name=exported_name)
    assert round_trip["is_valid"] is True
    assert round_trip["name_suggestion"] == "Demo EN-PL"

    underscored = CSVProcessor.validate_file(
        str(source_path),
        original_name="english_B2_EN-PL_definitions.csv",
    )
    assert underscored["is_valid"] is True
    assert underscored["name_suggestion"] == "English B2 EN-PL"

    plain_csv = CSVProcessor.validate_file(
        str(source_path),
        original_name="moje_słówka_C1.csv",
    )
    assert plain_csv["is_valid"] is True
    assert plain_csv["requires_specific_actions"] is True
    assert plain_csv["name_suggestion"] == "Moje słówka C1"


def test_save_set_with_specific_actions_strips_csv_and_mismatched_suffix(tmp_path: Path):
    words_csv = _write_words_csv(tmp_path / "my_vocab.csv")
    CSVProcessor.save_set_with_specific_actions(
        str(words_csv),
        "my_vocab.csv",
        "My Vocab B2",
        "Unit 1 - C1",
        "words",
        has_statistics=False,
        warnings=[],
    )
    assert "myvocab_words.csv" in get_file_names()
    assert "myvocabcsv_words.csv" not in get_file_names()

    defs_csv = _write_definitions_csv(tmp_path / "Animals_words.csv")
    CSVProcessor.save_set_with_specific_actions(
        str(defs_csv),
        "Animals_words.csv",
        "Animals EN",
        "",
        "definitions",
        has_statistics=True,
        warnings=[],
        keep_statistics=False,
    )
    assert "Animals_definitions.csv" in get_file_names()
    assert "Animalswordscsv_definitions.csv" not in get_file_names()


def test_create_set_menu_preserves_uppercase_and_full_subtitle(monkeypatch: pytest.MonkeyPatch):
    captured: dict[str, object] = {}

    def fake_push_view(page, route, **params):
        captured["route"] = route
        captured["params"] = params

    monkeypatch.setattr("learning_app.ui.screens.create_set_menu.push_view", fake_push_view)

    menu = CreateSetMenu()
    menu.title_field.value = "english B2 EN-PL"
    long_subtitle = "powtórka słówek C1 przed egzaminem Cambridge Advanced"
    assert len(long_subtitle) > TITLE_MAX_LENGTH
    menu.subtitle_field.value = long_subtitle
    menu.kind_dropdown.value = "Definitions"

    menu.on_create_click(SimpleNamespace(page=object()))

    assert captured["params"]["title"] == "English B2 EN-PL"
    assert captured["params"]["subtitle"] == (
        "Powtórka słówek C1 przed egzaminem Cambridge Advanced"
    )
    assert captured["params"]["file"] == "englishB2ENPL_definitions.csv"


def test_change_title_dialog_preserves_uppercase_and_long_subtitle():
    frame = pd.DataFrame(
        {
            "definition": ["a feline"],
            "word": ["cat"],
            "correct_answers": [0],
            "good_answer": [False],
            "good_answers_in_a_row": [False],
            "word_to_learn": [False],
        }
    )
    save_set(frame, "oldname_definitions.csv")
    add_new_file("oldname_definitions.csv", "Old name", "")

    shown_dialogs = []

    class FakePage:
        def show_dialog(self, dialog):
            shown_dialogs.append(dialog)

        def pop_dialog(self):
            pass

        def update(self):
            pass

    page = FakePage()
    tile = ContentTile("oldname_definitions.csv", "Old name", "")
    tile.show_change_title_dialog(SimpleNamespace(page=page))

    dialog = shown_dialogs[-1]
    title_field, subtitle_field = dialog.content.controls
    title_field.value = "english B2 EN-PL"
    long_subtitle = "długi podtytuł z wielkimi literami C1 i EN-PL bez limitu 20 znaków"
    assert len(long_subtitle) > TITLE_MAX_LENGTH
    subtitle_field.value = long_subtitle

    save_button = dialog.actions[1]
    save_button.on_click(SimpleNamespace(page=page))

    entries = {entry["file_name"]: entry for entry in get_file_names_and_titles()}
    updated = entries["oldname_definitions.csv"]
    assert updated["title"] == "English B2 EN-PL"
    assert updated["subtitle"] == (
        "Długi podtytuł z wielkimi literami C1 i EN-PL bez limitu 20 znaków"
    )


async def test_content_tile_export_uses_current_title_with_spaces(monkeypatch: pytest.MonkeyPatch):
    frame = pd.DataFrame(
        {
            "definition": ["a feline"],
            "word": ["cat"],
            "correct_answers": [0],
            "good_answer": [False],
            "good_answers_in_a_row": [False],
            "word_to_learn": [False],
        }
    )
    save_set(frame, "OldSquashed1_definitions.csv")
    add_new_file("OldSquashed1_definitions.csv", "Demo EN-PL", "")

    recorded: dict[str, object] = {}

    class FakePicker:
        async def save_file(self, **kwargs):
            recorded.update(kwargs)
            return "/tmp/Demo EN-PL_definitions.csv"

    monkeypatch.setattr(AppSession, "get_export_csv_picker", classmethod(lambda cls: FakePicker()))

    class FakePage:
        web = False

        def __init__(self):
            self.dialogs = []

        def show_dialog(self, dialog):
            self.dialogs.append(dialog)

    page = FakePage()
    tile = ContentTile("OldSquashed1_definitions.csv", "Demo EN-PL", "", export_mode=True)
    await tile._export_file(page)

    assert recorded["file_name"] == "Demo EN-PL_definitions.csv"
    assert isinstance(recorded["src_bytes"], bytes)
    assert len(page.dialogs) == 1


def test_import_export_add_set_preserves_casing_and_long_subtitle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from learning_app.ui.body_registry import BodyRegistry

    csv_path = _write_words_csv(tmp_path / "english_B2_words.csv")

    monkeypatch.setattr(AppSession, "_page", SimpleNamespace(width=800, height=600, update=lambda: None))
    monkeypatch.setattr(BodyRegistry, "_export", None)
    monkeypatch.setattr(AppSession, "is_navigation_disabled", classmethod(lambda cls: False))

    control = ImportExportControl()
    control.chosen_file = "english_B2_words.csv"
    control.chosen_file_path = str(csv_path)
    control.title_field.value = "english B2 Vocab"
    long_subtitle = "notatki do egzaminu C1 Advanced - część pierwsza"
    assert len(long_subtitle) > TITLE_MAX_LENGTH
    control.subtitle_field.value = long_subtitle
    control.validation_requires_specific_actions = False
    control.validation_has_statistics = False
    control.validation_data_type = "words"
    control.validation_warnings = []

    monkeypatch.setattr(
        control,
        "_ImportExportControl__layout_after_adding_set",
        lambda: None,
    )

    control._ImportExportControl__on_add_set_click(SimpleNamespace(page=None))

    entries = get_file_names_and_titles()
    assert len(entries) == 1
    assert entries[0]["title"] == "English B2 Vocab"
    assert entries[0]["subtitle"] == "Notatki do egzaminu C1 Advanced - część pierwsza"


async def test_import_export_pick_csv_populates_title_preserving_case_and_spaces(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from learning_app.ui.body_registry import BodyRegistry

    csv_path = _write_definitions_csv(tmp_path / "raw_upload.csv")

    monkeypatch.setattr(AppSession, "_page", SimpleNamespace(width=800, height=600, update=lambda: None))
    monkeypatch.setattr(BodyRegistry, "_export", None)

    control = ImportExportControl()

    async def fake_pick_files(**kwargs):
        return [SimpleNamespace(name="english_B2_EN-PL.csv", path=str(csv_path), bytes=None)]

    monkeypatch.setattr(control.csv_file_selector, "pick_files", fake_pick_files)
    monkeypatch.setattr(control, "_ImportExportControl__make_layout_for_chosen_file", lambda *args: None)
    monkeypatch.setattr(control, "_ImportExportControl__enable_all_import_controls", lambda: None)

    await control._ImportExportControl__pick_csv_file()

    assert control.title_field.value == "English B2 EN-PL"


async def test_export_tab_reuses_and_refreshes_cached_tiles_after_rename(
    monkeypatch: pytest.MonkeyPatch,
):
    from learning_app.data.app_data import update_set_metadata
    from learning_app.ui.body_registry import BodyRegistry

    frame = pd.DataFrame(
        {
            "definition": ["a feline"],
            "word": ["cat"],
            "correct_answers": [0],
            "good_answer": [False],
            "good_answers_in_a_row": [False],
            "word_to_learn": [False],
        }
    )
    save_set(frame, "oldname_definitions.csv")
    add_new_file("oldname_definitions.csv", "Old name", "")

    monkeypatch.setattr(AppSession, "_page", SimpleNamespace(width=800, height=600, update=lambda: None))
    monkeypatch.setattr(BodyRegistry, "_export", None)

    first_visit = ImportExportControl()
    first_tiles = [c for c in first_visit.tiles_of_sets.list_view.controls if isinstance(c, ContentTile)]
    assert [tile.title for tile in first_tiles] == ["Old name"]

    update_set_metadata("oldname_definitions.csv", "English B2 EN-PL", "")

    second_visit = ImportExportControl()
    assert second_visit.tiles_of_sets is first_visit.tiles_of_sets
    refreshed_tiles = [c for c in second_visit.tiles_of_sets.list_view.controls if isinstance(c, ContentTile)]
    assert [tile.title for tile in refreshed_tiles] == ["English B2 EN-PL"]

    recorded: dict[str, object] = {}

    class FakePicker:
        async def save_file(self, **kwargs):
            recorded.update(kwargs)
            return "/tmp/English B2 EN-PL_definitions.csv"

    monkeypatch.setattr(AppSession, "get_export_csv_picker", classmethod(lambda cls: FakePicker()))
    page = SimpleNamespace(web=False, show_dialog=lambda _dialog: None)
    await refreshed_tiles[0]._export_file(page)

    assert recorded["file_name"] == "English B2 EN-PL_definitions.csv"


async def test_content_tile_export_catches_flet_exception(
    monkeypatch: pytest.MonkeyPatch,
):
    import flet as ft

    frame = pd.DataFrame(
        {
            "definition": ["a feline"],
            "word": ["cat"],
            "correct_answers": [0],
            "good_answer": [False],
            "good_answers_in_a_row": [False],
            "word_to_learn": [False],
        }
    )
    save_set(frame, "broken_definitions.csv")
    add_new_file("broken_definitions.csv", "Demo EN-PL", "")

    class FailingPicker:
        async def save_file(self, **kwargs):
            raise ft.FletException("picker unavailable")

    monkeypatch.setattr(AppSession, "get_export_csv_picker", classmethod(lambda cls: FailingPicker()))

    shown_dialogs = []
    page = SimpleNamespace(web=False, show_dialog=shown_dialogs.append, pop_dialog=lambda: None)
    tile = ContentTile("broken_definitions.csv", "Demo EN-PL", "", export_mode=True)
    await tile._export_file(page)

    assert len(shown_dialogs) == 1
    assert "picker unavailable" in shown_dialogs[0].content.value
