"""Regression tests for set creation/editing and import/export control bugs."""

from pathlib import Path
from types import SimpleNamespace

import flet as ft
import pytest

from learning_app.data import repository
from learning_app.data.app_data import load_set
from learning_app.data.file_path_manager import FilePathManager
from learning_app.ui.app_chrome import AppChrome
from learning_app.ui.app_session import AppSession
from learning_app.ui.body_registry import BodyRegistry
from learning_app.ui.screens.edit_set_menu import EditSetMenu
from learning_app.ui.screens.import_export_control import ImportExportControl


def _setup_temp_storage(tmp_path: Path, monkeypatch) -> Path:
    data_dir = tmp_path / "app_data"
    data_dir.mkdir()
    monkeypatch.setattr(FilePathManager, "_data_dir", str(data_dir))
    monkeypatch.setattr(FilePathManager, "_temp_dir", str(tmp_path / "temp"))
    monkeypatch.setattr(FilePathManager, "_initialized", False)
    repository.reset_storage()
    FilePathManager.initialize()
    return data_dir


class _FakePage:
    def __init__(self):
        self.dialogs = []
        self.scheduled_tasks = []
        self.updated = 0
        self.views = []
        self.route = "/"
        self.platform = ft.PagePlatform.LINUX
        self.web = False
        self.width = 800
        self.height = 600
        self.padding = None
        self.window = SimpleNamespace(width=800, height=600)
        self.menu_button = ft.IconButton(icon=ft.Icons.MENU)
        self.search_button = ft.IconButton(icon=ft.Icons.SEARCH)
        self.bottom_appbar = ft.BottomAppBar(
            content=ft.Row([self.menu_button, ft.Container(expand=True), self.search_button])
        )
        self.appbar = ft.AppBar()
        self.floating_action_button = ft.FloatingActionButton(icon=ft.Icons.ADD)
        self.floating_action_button_location = ft.FloatingActionButtonLocation.CENTER_DOCKED
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.vertical_alignment = ft.MainAxisAlignment.CENTER

    def show_dialog(self, dialog):
        self.dialogs.append(dialog)

    def pop_dialog(self):
        if self.dialogs:
            return self.dialogs.pop()
        return None

    def update(self):
        self.updated += 1

    def run_task(self, coro_func, *args, **kwargs):
        self.scheduled_tasks.append((coro_func, args, kwargs))


def test_edit_set_menu_double_save_after_create_does_not_duplicate_cards(tmp_path, monkeypatch):
    """Saving a newly created set twice before async reanchor must not duplicate cards."""
    _setup_temp_storage(tmp_path, monkeypatch)
    page = _FakePage()
    AppSession.set_page(page)

    menu = EditSetMenu(
        "FreshSet_definitions.csv",
        title="Fresh Set",
        subtitle="",
    )
    menu.update = lambda: None

    # Add two valid cards.
    event = SimpleNamespace(page=page)
    menu.on_add_click(event)
    menu.on_add_click(event)
    cards = [ctrl for ctrl in menu.lv.controls if ctrl is not menu.addButton]
    assert len(cards) == 2
    cards[0].dict_word_fields["word"].value = "apple"
    cards[0].dict_word_fields["definition"].value = "a fruit"
    cards[1].dict_word_fields["word"].value = "blue"
    cards[1].dict_word_fields["definition"].value = "a color"

    # First save creates the set and schedules async reanchor_edit_on_home (not yet executed).
    menu.on_save_click(event)
    assert len(load_set("FreshSet_definitions.csv")) == 2

    # Second save (e.g. rapid double-click / double Ctrl+S) before reanchor executes.
    menu.on_save_click(event)
    loaded = load_set("FreshSet_definitions.csv")
    assert len(loaded) == 2, f"Expected 2 cards, got {len(loaded)}: {list(loaded['word'])}"


@pytest.mark.asyncio
async def test_import_export_cleans_up_temp_files_from_bytes_picker(tmp_path, monkeypatch):
    """Temporary files created from bytes-only picks must be deleted on cancel/invalid/save."""
    _setup_temp_storage(tmp_path, monkeypatch)
    page = _FakePage()
    AppSession.set_page(page)
    AppChrome.register(
        appbar=page.appbar,
        bottom_appbar=page.bottom_appbar,
        floating_action_button=page.floating_action_button,
        floating_action_button_location=page.floating_action_button_location,
        horizontal_alignment=page.horizontal_alignment,
        vertical_alignment=page.vertical_alignment,
        appbar_menu_button=ft.IconButton(icon=ft.Icons.MENU),
        search_button=page.search_button,
    )
    BodyRegistry.set_export(None)  # reset cached export TilesContainer

    control = ImportExportControl(page)
    control.update = lambda: None
    monkeypatch.setattr(type(control), "page", property(lambda self: page))

    # 1. Pick an invalid bytes-only CSV -> temp file should be cleaned up immediately.
    invalid_bytes = b"not,valid,columns\n1,2,3\n"
    created_paths: list[str] = []
    orig_resolve = control._ImportExportControl__resolve_picked_csv_path

    def tracking_resolve(file_obj):
        resolved = orig_resolve(file_obj)
        if resolved:
            created_paths.append(resolved)
        return resolved

    monkeypatch.setattr(control, "_ImportExportControl__resolve_picked_csv_path", tracking_resolve)

    async def fake_pick_invalid(**_kwargs):
        return [SimpleNamespace(name="bad.csv", path=None, bytes=invalid_bytes)]

    control.csv_file_selector.pick_files = fake_pick_invalid
    await control._ImportExportControl__pick_csv_file()

    assert len(created_paths) == 1
    assert not Path(created_paths[0]).exists(), "Invalid bytes-only pick leaked temp file"

    # 2. Pick a valid bytes-only CSV, then click Cancel -> temp file should be deleted.
    valid_bytes = b",definition,word\n0,a fruit,apple\n"

    async def fake_pick_valid(**_kwargs):
        return [SimpleNamespace(name="good_definitions.csv", path=None, bytes=valid_bytes)]

    control.csv_file_selector.pick_files = fake_pick_valid
    await control._ImportExportControl__pick_csv_file()

    assert len(created_paths) == 2
    assert Path(created_paths[1]).exists()

    control._ImportExportControl__on_cancel_button_click(SimpleNamespace(page=page))
    assert not Path(created_paths[1]).exists(), "Cancel leaked temp file"


@pytest.mark.asyncio
async def test_import_export_reenables_menu_button_if_unmounted_during_pick(
    tmp_path, monkeypatch
):
    """Navigating away while pick_files is pending must not leave the menu button stuck disabled."""
    _setup_temp_storage(tmp_path, monkeypatch)
    page = _FakePage()
    AppSession.set_page(page)
    AppChrome.register(
        appbar=page.appbar,
        bottom_appbar=page.bottom_appbar,
        floating_action_button=page.floating_action_button,
        floating_action_button_location=page.floating_action_button_location,
        horizontal_alignment=page.horizontal_alignment,
        vertical_alignment=page.vertical_alignment,
        appbar_menu_button=ft.IconButton(icon=ft.Icons.MENU),
        search_button=page.search_button,
    )
    BodyRegistry.set_export(None)

    control = ImportExportControl(page)
    mounted = {"value": True}

    def fake_page(self):
        if not mounted["value"]:
            raise RuntimeError("Control must be added to the page first")
        return page

    def fake_update():
        if not mounted["value"]:
            raise RuntimeError("Control must be added to the page first")

    monkeypatch.setattr(type(control), "page", property(fake_page))
    control.update = fake_update

    async def fake_pick_then_unmount(**_kwargs):
        mounted["value"] = False
        return []

    control.csv_file_selector.pick_files = fake_pick_then_unmount
    control._ImportExportControl__disable_all_import_controls()
    assert page.menu_button.disabled is True

    await control._ImportExportControl__pick_csv_file()
    assert page.menu_button.disabled is False

