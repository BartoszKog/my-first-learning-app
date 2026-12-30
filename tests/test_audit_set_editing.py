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


def _restore_shell_state(prev_page, prev_chrome, prev_export):
    AppSession._page = prev_page
    (
        AppChrome._appbar,
        AppChrome._bottom_appbar,
        AppChrome._floating_action_button,
        AppChrome._floating_action_button_location,
        AppChrome._horizontal_alignment,
        AppChrome._vertical_alignment,
        AppChrome._appbar_menu_button,
        AppChrome._search_button,
    ) = prev_chrome
    BodyRegistry._export = prev_export


def _snapshot_shell_state():
    return (
        AppSession._page,
        (
            AppChrome._appbar,
            AppChrome._bottom_appbar,
            AppChrome._floating_action_button,
            AppChrome._floating_action_button_location,
            AppChrome._horizontal_alignment,
            AppChrome._vertical_alignment,
            AppChrome._appbar_menu_button,
            AppChrome._search_button,
        ),
        BodyRegistry._export,
    )


def test_edit_set_menu_double_save_after_create_does_not_duplicate_cards(tmp_path, monkeypatch):
    """Saving a newly created set twice before async reanchor must not duplicate cards."""
    _setup_temp_storage(tmp_path, monkeypatch)
    prev_state = _snapshot_shell_state()
    page = _FakePage()
    AppSession.set_page(page)
    try:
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
    finally:
        _restore_shell_state(*prev_state)


def test_edit_set_menu_save_and_leave_blocks_duplicate_saves_before_navigation(
    tmp_path, monkeypatch
):
    """A rapid Ctrl+S or second Save after __save_and_leave must not duplicate cards."""
    _setup_temp_storage(tmp_path, monkeypatch)
    prev_state = _snapshot_shell_state()
    page = _FakePage()
    AppSession.set_page(page)
    try:
        menu = EditSetMenu(
            "LeaveSet_definitions.csv",
            title="Leave Set",
            subtitle="",
        )
        menu.update = lambda: None

        event = SimpleNamespace(page=page)
        menu.on_add_click(event)
        cards = [ctrl for ctrl in menu.lv.controls if ctrl is not menu.addButton]
        cards[0].dict_word_fields["word"].value = "apple"
        cards[0].dict_word_fields["definition"].value = "a fruit"

        menu._EditSetMenu__save_and_leave(event)
        assert len(load_set("LeaveSet_definitions.csv")) == 1

        # Rapid Ctrl+S or duplicate Save before async navigate_to executes.
        menu.on_save_click(event)
        menu._EditSetMenu__save_and_leave(event)
        loaded = load_set("LeaveSet_definitions.csv")
        assert len(loaded) == 1, f"Expected 1 card, got {len(loaded)}: {list(loaded['word'])}"
    finally:
        _restore_shell_state(*prev_state)


@pytest.mark.asyncio
async def test_import_export_cleans_up_temp_files_from_bytes_picker(tmp_path, monkeypatch):
    """Temporary files created from bytes-only picks must be deleted across all exit paths."""
    from learning_app.data.csv_processor import CSVProcessor

    _setup_temp_storage(tmp_path, monkeypatch)
    prev_state = _snapshot_shell_state()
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
    try:
        control = ImportExportControl(page)
        control.update = lambda: None
        monkeypatch.setattr(type(control), "page", property(lambda self: page))

        created_paths: list[str] = []
        orig_resolve = control._ImportExportControl__resolve_picked_csv_path

        def tracking_resolve(file_obj):
            resolved = orig_resolve(file_obj)
            if resolved:
                created_paths.append(resolved)
            return resolved

        monkeypatch.setattr(
            control, "_ImportExportControl__resolve_picked_csv_path", tracking_resolve
        )

        # 1. Invalid bytes-only CSV -> temp file cleaned up immediately.
        invalid_bytes = b"not,valid,columns\n1,2,3\n"

        async def fake_pick_invalid(**_kwargs):
            return [SimpleNamespace(name="bad.csv", path=None, bytes=invalid_bytes)]

        control.csv_file_selector.pick_files = fake_pick_invalid
        await control._ImportExportControl__pick_csv_file()

        assert len(created_paths) == 1
        assert not Path(created_paths[0]).exists(), "Invalid bytes-only pick leaked temp file"

        # 2. Extensionless bytes-only file -> rejected as non-CSV and temp file deleted.
        async def fake_pick_extensionless(**_kwargs):
            return [SimpleNamespace(name="README", path=None, bytes=b",definition,word\n0,a,b\n")]

        control.csv_file_selector.pick_files = fake_pick_extensionless
        await control._ImportExportControl__pick_csv_file()

        assert len(created_paths) == 2
        assert not Path(created_paths[1]).exists(), "Extensionless pick leaked temp file"

        # 3. Valid bytes-only CSV, then Cancel -> temp file deleted.
        valid_bytes = b",definition,word\n0,a fruit,apple\n"

        async def fake_pick_valid(**_kwargs):
            return [SimpleNamespace(name="good_definitions.csv", path=None, bytes=valid_bytes)]

        control.csv_file_selector.pick_files = fake_pick_valid
        await control._ImportExportControl__pick_csv_file()

        assert len(created_paths) == 3
        assert Path(created_paths[2]).exists()

        control._ImportExportControl__on_cancel_button_click(SimpleNamespace(page=page))
        assert not Path(created_paths[2]).exists(), "Cancel leaked temp file"

        # 4. Valid pick replaced by a second valid pick -> first temp file deleted, then save cleans second.
        await control._ImportExportControl__pick_csv_file()
        first_valid = Path(created_paths[3])
        assert first_valid.exists()

        await control._ImportExportControl__pick_csv_file()
        second_valid = Path(created_paths[4])
        assert not first_valid.exists(), "Replacing valid pick leaked previous temp file"
        assert second_valid.exists()

        control._ImportExportControl__on_add_set_click(SimpleNamespace(page=page))
        assert not second_valid.exists(), "Add set leaked temp file"

        # 5. Valid pick followed by will_unmount -> temp file deleted.
        await control._ImportExportControl__pick_csv_file()
        unmount_temp = Path(created_paths[5])
        assert unmount_temp.exists()
        control.will_unmount()
        assert not unmount_temp.exists(), "will_unmount leaked temp file"

        # 6. Unexpected exception during validate_file -> pending temp file still cleaned up.
        def boom(*_args, **_kwargs):
            raise RuntimeError("unexpected parser crash")

        monkeypatch.setattr(CSVProcessor, "validate_file", staticmethod(boom))
        with pytest.raises(RuntimeError, match="unexpected parser crash"):
            await control._ImportExportControl__pick_csv_file()
        assert not Path(created_paths[6]).exists(), "Validation exception leaked temp file"
    finally:
        _restore_shell_state(*prev_state)


@pytest.mark.asyncio
async def test_import_export_reenables_menu_button_if_unmounted_during_pick(
    tmp_path, monkeypatch
):
    """Navigating away while pick_files is pending must not leave the menu button stuck disabled."""
    _setup_temp_storage(tmp_path, monkeypatch)
    prev_state = _snapshot_shell_state()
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
    try:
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
    finally:
        _restore_shell_state(*prev_state)

