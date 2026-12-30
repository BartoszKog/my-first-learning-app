import os
import tempfile
from pathlib import Path

import flet as ft

from learning_app.data.constants import TITLE_MAX_LENGTH
from learning_app.data.csv_processor import CSVProcessor
from learning_app.data.set_naming import capitalize_first
from learning_app.ui.app_chrome import AppChrome
from learning_app.ui.app_session import AppSession
from learning_app.ui.body_registry import BodyRegistry
from learning_app.ui.components.tiles_container import TilesContainer
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import LayoutMetrics, is_android_platform
from learning_app.ui.page_functions import create_alert_dialog
from learning_app.ui.routable_screen import RoutableScreenMixin


class ImportExportControl(RoutableScreenMixin, ft.Container):
    SCALE_IMPORT_BUTTON = 1.25
    DEFAULT_BOTTOM_APP_BAR_HEIGHT = 80
    MINIMAL_BOTTOM_APP_BAR_HEIGHT = 50

    def __init__(self, page=None):
        super().__init__()
        self.expand = True
        self.last_tab_index = 0

        # import controls
        form_border = ft.OutlineInputBorder(
            side=ft.BorderSide(color=ft.Colors.CYAN),
        )
        self.title_field = ft.TextField(
            label="Title",
            value="",
            max_length=TITLE_MAX_LENGTH,
            border=form_border,
            on_focus=self.__on_focus_field,
            on_blur=self.__on_blur_field,
            visible=False,
        )

        self.subtitle_field = ft.TextField(
            label="Subtitle",
            value="",
            multiline=True,
            min_lines=1,
            max_lines=2,
            border=form_border,
            on_focus=self.__on_focus_field,
            on_blur=self.__on_blur_field,
            visible=False,
        )

        self.choose_file_button = ft.Button(
            content="Choose file",
            on_click=self.__on_choose_file_click,
            icon=ft.Icons.FOLDER,
            scale=ImportExportControl.SCALE_IMPORT_BUTTON,
        )

        self.cancel_button = ft.Button(
            content="Cancel",
            on_click=self.__on_cancel_button_click,
            icon=ft.Icons.CLOSE,
            icon_color=ft.Colors.RED_900,
            visible=False,
        )

        self.add_set_button = ft.Button(
            content="Add set",
            icon=ft.Icons.ADD,
            on_click=self.__on_add_set_click,
            icon_color=ft.Colors.GREEN_100,
            visible=False,
        )

        self.file_selection_tips = {
            "choose_file": "Click the button to select a file for import.\nFile must be in csv format.",
            "chosen_file_title": "Enter the title and optionally a subtitle.\nYou can also cancel the operation or select a different file.",
        }

        self.text_tip = ft.Text(
            spans=[
                ft.TextSpan(text=self.file_selection_tips["choose_file"])
            ],
            text_align=ft.TextAlign.CENTER,
        )

        self.buttons = ft.Row(
            [
                self.add_set_button,
                self.cancel_button,
            ],
            alignment=ft.MainAxisAlignment.CENTER,
        )

        self.import_controls = ft.Column(
            [
                self.text_tip,
                self.title_field,
                self.subtitle_field,
                self.buttons,
                self.choose_file_button,
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=25,
        )

        # export controls
        if not BodyRegistry.has_export():
            self.tiles_of_sets = TilesContainer(page, export_mode=True)
            BodyRegistry.set_export(self.tiles_of_sets)
        else:
            self.tiles_of_sets = BodyRegistry.get_export()
            self.tiles_of_sets.refresh_content()

        self.export_tip = ft.Text("Choose a set to export.")
        self.export_controls = ft.Column(
            [
                self.export_tip,
                self.tiles_of_sets,
            ],
            expand=True,
            alignment=ft.MainAxisAlignment.START,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        )

        self.export_tab_column = ft.Column(
            [self.export_controls],
            expand=True,
            alignment=ft.MainAxisAlignment.START,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        )

        self.import_tab_content = ft.Container(
            content=self.import_controls,
            expand=True,
            padding=ft.Padding(left=30, right=30, top=0, bottom=30),
        )

        self.export_tab_content = ft.Container(
            content=self.export_tab_column,
            expand=True,
            padding=ft.Padding(left=5, right=5, top=0, bottom=5),
        )

        self.tabs = ft.Tabs(
            length=2,
            on_change=self.__on_tab_change,
            expand=True,
            content=ft.Column(
                expand=True,
                controls=[
                    ft.TabBar(
                        scrollable=False,
                        tab_alignment=ft.TabAlignment.FILL,
                        tabs=[
                            ft.Tab(label="Import"),
                            ft.Tab(label="Export"),
                        ],
                    ), ft.TabBarView(
                        expand=True,
                        controls=[
                            self.import_tab_content,
                            self.export_tab_content,
                        ],
                    ),
                ],
            ),
        )

        self.content = ft.Column(
            [self.tabs],
            expand=True,
        )

        # create select file dialog csv
        self.csv_file_selector = ft.FilePicker()

        # attributes involved in validation
        self.validation_warnings = None
        self.validation_requires_specific_actions = None
        self.validation_has_statistics = None
        self.validation_data_type = None
        self._temp_csv_path: str | None = None

    def will_unmount(self):
        self.__cleanup_temp_file()

    def apply_layout(self, metrics: LayoutMetrics | None = None):
        metrics = self.resolve_layout_metrics(metrics)
        self.tiles_of_sets.apply_flex_layout(metrics)
        self.__show_search_button(self.tabs.selected_index == 1)

    def __make_layout_for_chosen_file(
        self,
        selected_file: str | None = None,
        selected_file_path: str | None = None,
    ):
        # assert that shows invalid call of the method
        # when selected_file is not None, selected_file_path must be not None too
        assert selected_file is None or selected_file_path is not None, "selected_file_path must be not None when selected_file is not None"

        # If an argument is passed, save it; otherwise, use the previously set attribute.
        if selected_file is not None:
            self.chosen_file = selected_file
            self.chosen_file_path = selected_file_path
        else:
            selected_file = self.chosen_file
        # Clear existing values in self.text_tip.spans
        self.text_tip.spans.clear()
        # Update the content of self.text_tip using the spans attribute
        self.text_tip.spans = [
            ft.TextSpan(text=self.file_selection_tips["chosen_file_title"]),
            ft.TextSpan(text="\nSelected file: ", style=ft.TextStyle(italic=True)),
            ft.TextSpan(text=selected_file, style=ft.TextStyle(color=ft.Colors.TEAL)),
        ]
        # if there is some error text in title_field remove it
        self.title_field.error = None

        self.title_field.visible = True
        self.subtitle_field.visible = True
        self.add_set_button.visible = True
        self.cancel_button.visible = True
        self.__downscale_import_button()
        self.__change_import_button_to_changing_file()
        self.update()

    def __make_layout_before_chosen_file(self):
        self.text_tip.spans = [
            ft.TextSpan(text=self.file_selection_tips["choose_file"])
        ]
        self.title_field.visible = False
        self.subtitle_field.visible = False
        self.add_set_button.visible = False
        self.cancel_button.visible = False
        self.__upscale_import_button()
        self.__set_import_button_default()
        self.__remove_validation_properties()
        self.update()

    def __disable_all_import_controls(self):
        self.title_field.disabled = True
        self.subtitle_field.disabled = True
        self.choose_file_button.disabled = True
        self.cancel_button.disabled = True
        self.add_set_button.disabled = True
        self.__disable_menu_button()
        self.update()

    def __enable_all_import_controls(self):
        self.title_field.disabled = False
        self.subtitle_field.disabled = False
        self.choose_file_button.disabled = False
        self.cancel_button.disabled = False
        self.add_set_button.disabled = False
        self.__enable_menu_button()
        self.update_if_mounted()

    def __cleanup_temp_file(self, path: str | None = None) -> None:
        target = self._temp_csv_path if path is None else path
        if path is None or target == self._temp_csv_path:
            self._temp_csv_path = None
        if not target:
            return
        try:
            os.unlink(target)
        except OSError:
            pass

    def __on_choose_file_click(self, e):
        if AppSession.is_navigation_disabled():
            return

        self.__disable_all_import_controls()
        e.page.run_task(self.__pick_csv_file)

    def __resolve_picked_csv_path(self, file) -> str | None:
        """Return a filesystem path for validation/save.

        When ``file.path`` is missing, ``file.bytes`` (from ``with_data=True``)
        are written to a temporary file.
        """
        if file.path:
            return file.path
        if not file.bytes:
            return None
        suffix = Path(file.name).suffix if file.name else ".csv"
        fd, temp_path = tempfile.mkstemp(suffix=suffix)
        with os.fdopen(fd, "wb") as temp_file:
            temp_file.write(file.bytes)
        return temp_path

    async def __pick_csv_file(self):
        was_mounted = control_is_on_page(self)
        pending_temp_path: str | None = None
        try:
            files = await self.csv_file_selector.pick_files(
                allow_multiple=False,
                allowed_extensions=["csv"],
                file_type=ft.FilePickerFileType.CUSTOM,
                dialog_title="Select csv file to import",
                with_data=True,
            )

            if was_mounted and not control_is_on_page(self):
                return

            if not files:
                if self.__user_has_chosen_file():
                    self.__make_layout_for_chosen_file()
                else:
                    self.__make_layout_before_chosen_file()
                return

            file = files[0]
            resolved_path = self.__resolve_picked_csv_path(file)
            is_temp_path = (not bool(file.path)) and bool(resolved_path)
            if is_temp_path:
                pending_temp_path = resolved_path

            if not resolved_path:
                if self.__user_has_chosen_file():
                    self.__make_layout_for_chosen_file()
                else:
                    self.__make_layout_before_chosen_file()
                create_alert_dialog(
                    self.page,
                    "Error",
                    "Could not read the selected file. Please try again.",
                )
                return

            validation_result = CSVProcessor.validate_file(
                resolved_path,
                original_name=file.name,
            )

            if validation_result["is_valid"]:
                old_temp = self._temp_csv_path
                self._temp_csv_path = resolved_path if is_temp_path else None
                pending_temp_path = None
                if old_temp and old_temp != self._temp_csv_path:
                    self.__cleanup_temp_file(old_temp)
                suggestion = (validation_result["name_suggestion"] or "")[:TITLE_MAX_LENGTH]
                self.title_field.value = capitalize_first(suggestion)
                self.subtitle_field.value = ""
                self.__make_layout_for_chosen_file(file.name, resolved_path)
                self.__set_validation_properties(validation_result)

                if validation_result["warnings"]:
                    warning_title = "Warnings" if len(validation_result["warnings"]) > 1 else "Warning"
                    create_alert_dialog(self.page, warning_title, "\n".join(validation_result["warnings"]))
            else:
                if is_temp_path:
                    self.__cleanup_temp_file(resolved_path)
                    pending_temp_path = None
                if validation_result["errors"]:
                    error_title = "Errors" if len(validation_result["errors"]) > 1 else "Error"
                    create_alert_dialog(self.page, error_title, "\n".join(validation_result["errors"]))
                if self.__user_has_chosen_file():
                    self.__make_layout_for_chosen_file()
                else:
                    self.__make_layout_before_chosen_file()
        finally:
            if pending_temp_path is not None:
                self.__cleanup_temp_file(pending_temp_path)
            self.__enable_all_import_controls()

    def __layout_after_adding_set(self):
        self.__cleanup_temp_file()
        self.chosen_file = None
        self.chosen_file_path = None
        self.tiles_of_sets.refresh_content()
        self.__make_layout_before_chosen_file()
        self.__android_center_import_controls_alignment()
        self.page.show_dialog(ft.SnackBar(ft.Text("Set has been added successfully.")))

    def __finish_adding_set(self, information: str | None = None):
        if information:
            create_alert_dialog(
                self.page,
                title="Information",
                content=information,
                close_action_function=lambda e: self.__layout_after_adding_set(),
            )
        else:
            self.__layout_after_adding_set()

    def __on_add_set_click(self, e):
        if AppSession.is_navigation_disabled():
            return

        if not (self.title_field.value or "").strip():
            self.title_field.error = "This field is required"
            self.update()
        else:
            # asserts too make sure that attributes with file name and path are set
            assert self.chosen_file is not None, "chosen_file must be not None"
            assert self.chosen_file_path is not None, "chosen_file_path must be not None"
            chosen_file_path = self.chosen_file_path
            chosen_file = self.chosen_file
            title = capitalize_first(self.title_field.value)
            subtitle = capitalize_first(self.subtitle_field.value)
            validation_data_type = self.validation_data_type
            validation_warnings = self.validation_warnings

            # Logic for adding a set
            if not self.validation_requires_specific_actions:
                # if there are no specific actions required
                if self.validation_has_statistics:

                    def action_function_for_dialog(e):  # user checked "Yes"
                        CSVProcessor.save_set_with_no_specific_actions(
                            chosen_file_path,
                            chosen_file,
                            title,
                            subtitle,
                            True,
                            True,
                        )
                        self.__layout_after_adding_set()

                    def close_action_function_for_dialog(e):  # user checked "No"
                        CSVProcessor.save_set_with_no_specific_actions(
                            chosen_file_path,
                            chosen_file,
                            title,
                            subtitle,
                            False,
                        )
                        self.__layout_after_adding_set()

                    create_alert_dialog(
                        self.page,
                        title="Statistics",
                        content="Do you want to keep progress information?",
                        close_button_text="No",
                        action_button_text="Yes",
                        action_function=action_function_for_dialog,
                        close_action_function=close_action_function_for_dialog,
                    )
                else:
                    CSVProcessor.save_set_with_no_specific_actions(
                        chosen_file_path,
                        chosen_file,
                        title,
                        subtitle,
                        False,
                    )
                    self.__layout_after_adding_set()

            else:  # if there are specific actions required
                if self.validation_has_statistics:
                    def action_function_for_dialog(e):  # user checked "Yes"
                        information = CSVProcessor.save_set_with_specific_actions(
                            chosen_file_path,
                            chosen_file,
                            title,
                            subtitle,
                            validation_data_type,
                            True,  # has_statistics
                            validation_warnings,
                            True,  # keep_statistics
                        )
                        self.__finish_adding_set(information)

                    def close_action_function_for_dialog(e):  # user checked "No"
                        information = CSVProcessor.save_set_with_specific_actions(
                            chosen_file_path,
                            chosen_file,
                            title,
                            subtitle,
                            validation_data_type,
                            True,  # has_statistics
                            validation_warnings,
                            False,  # don't keep_statistics
                        )
                        self.__finish_adding_set(information)

                    create_alert_dialog(
                        self.page,
                        title="Statistics",
                        content="Do you want to keep progress information?",
                        close_button_text="No",
                        action_button_text="Yes",
                        action_function=action_function_for_dialog,
                        close_action_function=close_action_function_for_dialog,
                    )
                else:
                    information = CSVProcessor.save_set_with_specific_actions(
                        chosen_file_path,
                        chosen_file,
                        title,
                        subtitle,
                        validation_data_type,
                        False,  # has_statistics
                        validation_warnings,
                    )
                    self.__finish_adding_set(information)

    def __upscale_import_button(self):
        self.choose_file_button.scale = ImportExportControl.SCALE_IMPORT_BUTTON

    def __downscale_import_button(self):
        self.choose_file_button.scale = 1.0

    def __change_import_button_to_changing_file(self):
        self.choose_file_button.content = "Change file"
        self.choose_file_button.icon = ft.Icons.DRIVE_FILE_MOVE
        self.update()

    def __set_import_button_default(self):
        self.choose_file_button.content = "Choose file"
        self.choose_file_button.icon = ft.Icons.FOLDER
        self.update()

    def __on_cancel_button_click(self, e):
        self.__cleanup_temp_file()
        self.__make_layout_before_chosen_file()
        self.__android_center_import_controls_alignment()

    def __user_has_chosen_file(self):
        return self.title_field.visible

    def __set_validation_properties(self, validation_result):
        self.validation_warnings = validation_result["warnings"]
        self.validation_requires_specific_actions = validation_result["requires_specific_actions"]
        self.validation_has_statistics = validation_result["has_statistics"]
        self.validation_data_type = validation_result["data_type"]

    def __remove_validation_properties(self):
        self.validation_warnings = None
        self.validation_requires_specific_actions = None
        self.validation_has_statistics = None
        self.validation_data_type = None

    def __on_tab_change(self, e):
        # Leaving Import: dismiss keyboard / restore import column alignment.
        if self.last_tab_index == 0:
            self.__on_blur_field(None)
        if e.control.selected_index == 0:
            self.__show_search_button(False)
        else:
            self.__show_search_button(True)
        self.last_tab_index = e.control.selected_index

    def __show_search_button(self, choice: bool):
        AppChrome.get_search_button().visible = choice
        if control_is_on_page(self):
            self.page.update()

    def set_tab_bar_visible(self, visible: bool) -> None:
        """Show or hide the Import/Export tab bar and export tip (e.g. during search)."""
        tab_bar = self.tabs.content.controls[0]
        tab_bar.visible = visible
        self.export_tip.visible = visible
        try:
            if self.page is not None:
                self.update()
        except RuntimeError:
            pass

    def __disable_menu_button(self):
        # disable menu button in bottom appbar
        bottom_appbar = AppChrome.get_bottom_appbar()
        if bottom_appbar and bottom_appbar.content and bottom_appbar.content.controls:
            bottom_appbar.content.controls[0].disabled = True
        if control_is_on_page(self):
            self.page.update()

    def __enable_menu_button(self):
        # enable menu button in bottom appbar even if this screen was unmounted
        bottom_appbar = AppChrome.get_bottom_appbar()
        if bottom_appbar and bottom_appbar.content and bottom_appbar.content.controls:
            bottom_appbar.content.controls[0].disabled = False
        page = self.page if control_is_on_page(self) else None
        if page is None:
            try:
                page = AppSession.get_page()
            except AssertionError:
                page = None
        if page is not None:
            page.update()

    def __make_compact_bottom_appbar_height(self):
        AppChrome.set_bottom_appbar_height(ImportExportControl.MINIMAL_BOTTOM_APP_BAR_HEIGHT)
        self.page.update()

    def __make_default_bottom_appbar_height(self):
        AppChrome.set_bottom_appbar_height(ImportExportControl.DEFAULT_BOTTOM_APP_BAR_HEIGHT)
        self.page.update()

    def __hide_first_span_in_text_tip(self):
        self.text_tip.spans[0].visible = False
        self.update()

    def __show_first_span_in_text_tip(self):
        self.text_tip.spans[0].visible = True
        self.update()

    def __android_center_import_controls_alignment(self):
        if is_android_platform(self.page):
            # it is necessary to show the title field when keyboard is opened
            self.import_controls.alignment = ft.MainAxisAlignment.CENTER
            self.import_controls.spacing = 25
            self.__make_default_bottom_appbar_height()
            self.choose_file_button.visible = True
            self.__show_first_span_in_text_tip()
            self.update()

    def __android_start_import_controls_alignment(self):
        if is_android_platform(self.page):
            # it is necessary to show the title field when keyboard is opened
            self.import_controls.alignment = ft.MainAxisAlignment.START
            self.import_controls.spacing = 10
            self.__make_compact_bottom_appbar_height()
            self.choose_file_button.visible = False
            self.__hide_first_span_in_text_tip()
            self.update()

    def __on_focus_field(self, e=None):
        # change alignment of column with import controls when platform is android
        self.__android_start_import_controls_alignment()

    def __on_blur_field(self, e=None):
        # change alignment of column with import controls when platform is android
        self.__android_center_import_controls_alignment()

