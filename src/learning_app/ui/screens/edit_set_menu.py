import flet as ft
import pandas as pd

from learning_app.data.app_data import (
    add_new_file,
    create_empty_set,
    get_kind_of_file_and_validate,
    load_set,
    save_set,
)
from learning_app.data.constants import (
    CARD_ID_COLUMN,
    CHECKS_COLUMN,
    EXAMPLE_SENTENCE_COLUMN,
    LAST_CHECKED_AT_COLUMN,
    LAST_CHECKED_STEP_COLUMN,
    MAX_ROWS,
    STREAK_COLUMN,
    PartsOfSpeech,
    StatsColumns,
    WordDefinitions,
)
from learning_app.ui.components.edit_cards import EditCardDefinitions, EditCardWords
from learning_app.ui.keyboard_shortcuts import (
    pop_ctrl_b_action,
    pop_ctrl_s_action,
    push_ctrl_b_action,
    push_ctrl_s_action,
)
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.layout_tokens import (
    EDIT_CARD_FIELD_MIN_WIDTH,
    EDIT_CARD_FIELD_WIDTH_RATIO,
)
from learning_app.ui.navigation import go_back, navigate_to, reanchor_edit_on_home
from learning_app.ui.page_functions import create_alert_dialog
from learning_app.ui.routable_screen import RoutableScreenMixin
from learning_app.ui.route_paths import HOME_ROUTE


class EditSetMenu(RoutableScreenMixin, ft.Column):
    MAX_CARDS = MAX_ROWS

    def __init__(self, file_name: str, width=340, title=None, subtitle=None):
        super().__init__()
        self.expand = True
        self.alignment = ft.MainAxisAlignment.START
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.spacing = 20
        self.edited = False
        self.file_name = file_name
        self.title = title
        self.subtitle = subtitle
        self._from_create = title is not None
        self._form_width = width
        self._ctrl_b_registered = False
        self._ctrl_s_registered = False
        self._leaving = False

        self.kind = get_kind_of_file_and_validate(file_name)

        self.addButton = ft.FloatingActionButton(
            icon=ft.Icons.ADD,
            bgcolor=ft.Colors.TEAL_900,
            on_click=self.on_add_click,
            foreground_color=ft.Colors.WHITE,
        )
        self.backButton = ft.Button(
            content="Back",
            on_click=self.on_back_click,
            icon=ft.Icons.ARROW_BACK,
            tooltip="Back (Ctrl+B)",
        )
        self.save_button = ft.Button(
            content="Save",
            on_click=self.on_save_click,
            icon=ft.Icons.SAVE,
            tooltip="Save (Ctrl+S)",
        )
        buttons = [self.backButton, self.save_button]
        if self.kind == "definitions":
            self.swap_all_button = ft.FilledTonalButton(
                content="Swap all",
                icon=ft.Icons.SWAP_VERT,
                on_click=self.on_swap_all_click,
            )
            buttons.append(self.swap_all_button)
        self.buttons_row = ft.Row(
            controls=buttons,
            alignment=ft.MainAxisAlignment.CENTER,
            run_alignment=ft.MainAxisAlignment.CENTER,
            spacing=8,
            run_spacing=8,
            wrap=True,
            width=width,
        )

        self.lv = ft.ListView(
            controls=[self.addButton],
            expand=True,
            auto_scroll=True,
        )
        self.lv.edited = False
        self.lv.deleted_indexes = []

        self.main_container = ft.Container(
            content=self.lv,
            width=width,
            expand=True,
        )

        if title is None:
            words = load_set(file_name)
            assert len(words) <= self.MAX_CARDS, f"Error: The file contains more than {self.MAX_CARDS} cards."
        else:
            words = create_empty_set(self.kind)

        self.__populate_cards(words)

        self.controls = [
            self.main_container,
            self.buttons_row,
        ]

    @staticmethod
    def _card_field_width(form_width: float) -> float:
        # Keeps narrow phones (<= 390px) at EDIT_CARD_FIELD_MIN_WIDTH while
        # scaling wide cards to EDIT_CARD_FIELD_WIDTH_RATIO (~2/3) with side padding.
        min_w = float(EDIT_CARD_FIELD_MIN_WIDTH)
        target = float(form_width) * float(EDIT_CARD_FIELD_WIDTH_RATIO)
        max_inside_card = max(min_w, float(form_width) - 52.0)
        return min(max(min_w, target), max_inside_card)

    def __populate_cards(self, words):
        self.lv.controls.clear()
        self.lv.edited = False
        self.lv.deleted_indexes = []
        field_width = self._card_field_width(self._form_width)

        for i in range(len(words)):
            if self.kind == "words":
                self.lv.controls.append(
                    EditCardWords(self.lv, width=field_width, words_row=words.iloc[i])
                )
            elif self.kind == "definitions":
                self.lv.controls.append(
                    EditCardDefinitions(self.lv, width=field_width, words_row=words.iloc[i])
                )

        self.lv.controls.append(self.addButton)

    def __reload_cards(self):
        words = load_set(self.file_name)
        self.__populate_cards(words)

    def apply_layout(self, metrics: LayoutMetrics | None = None):
        metrics = self.resolve_layout_metrics(metrics)
        self._form_width = metrics.form_width
        self.main_container.width = metrics.form_width
        self.buttons_row.width = metrics.form_width
        field_width = self._card_field_width(metrics.form_width)
        for control in self.lv.controls:
            if isinstance(control, (EditCardWords, EditCardDefinitions)):
                control.set_field_width(field_width)
        self.update_if_mounted()

    def did_mount(self):
        super().did_mount()
        if not self._ctrl_b_registered:
            push_ctrl_b_action(self.page, self._on_ctrl_b, owner=self)
            self._ctrl_b_registered = True
        if not self._ctrl_s_registered:
            push_ctrl_s_action(self.page, self._on_ctrl_s, owner=self)
            self._ctrl_s_registered = True

    def will_unmount(self):
        if self._ctrl_b_registered:
            pop_ctrl_b_action(self.page, self._on_ctrl_b)
            self._ctrl_b_registered = False
        if self._ctrl_s_registered:
            pop_ctrl_s_action(self.page, self._on_ctrl_s)
            self._ctrl_s_registered = False

    def _on_ctrl_b(self, e):
        self.on_back_click(e)

    def _on_ctrl_s(self, e):
        self.on_save_click(e)

    def on_swap_all_click(self, e):
        for control in self.lv.controls:
            if isinstance(control, EditCardDefinitions):
                control.swap_word_and_definition()
        e.page.update()

    def on_add_click(self, e):
        if len(self.lv.controls) - 1 >= self.MAX_CARDS:
            create_alert_dialog(
                page=e.page,
                title="Alert",
                content=f"Cannot add more than {self.MAX_CARDS} cards.",
                close_button_text="OK",
            )
            return

        self.lv.auto_scroll = True
        self.lv.controls.remove(self.addButton)
        field_width = self._card_field_width(self._form_width)
        if self.kind == "words":
            self.lv.controls.append(EditCardWords(self.lv, width=field_width))
        elif self.kind == "definitions":
            self.lv.controls.append(EditCardDefinitions(self.lv, width=field_width))

        self.lv.controls.append(self.addButton)
        self.update()

    def __validation_messages(self):
        messages = []
        for control in self.lv.controls:
            if isinstance(control, (EditCardWords, EditCardDefinitions)):
                message = control.invalid_message()
                if message and message not in messages:
                    messages.append(message)
        return messages

    def __no_cards(self, e):
        if len(self.lv.controls) == 1:
            create_alert_dialog(
                page=e.page,
                title="Alert",
                content="Cannot save changes with no cards.",
                close_button_text="OK",
            )
            return True
        return False

    def __has_changes(self):
        return self.lv.edited or any(
            isinstance(control, (EditCardWords, EditCardDefinitions)) and control.has_changes()
            for control in self.lv.controls
        )

    def __validate_for_save(self, e):
        if self.__no_cards(e):
            return False

        messages = self.__validation_messages()
        if messages:
            create_alert_dialog(
                page=e.page,
                title="Invalid Data",
                content="\n".join(messages),
                close_button_text="OK",
            )
            return False

        return True

    def on_save_click(self, e):
        if self._leaving:
            return

        if not self.__validate_for_save(e):
            return

        if not self.__has_changes():
            return

        self.__save_changes(e, leave=False)

    def __save_changes(self, e, *, leave=False):
        if self._leaving:
            return

        def delete_row_at(df, index):
            if index is None:
                return df
            return df.drop(index)

        if self.title is None:
            existing_data = load_set(self.file_name)
        else:
            existing_data = create_empty_set(self.kind)

        words_columns = []

        if self.kind == "words":
            words_columns.extend([
                PartsOfSpeech.VERB.value,
                PartsOfSpeech.PERSON.value,
                PartsOfSpeech.THING.value,
                PartsOfSpeech.ADJECTIVE.value,
                PartsOfSpeech.ADVERB.value,
            ])
        elif self.kind == "definitions":
            words_columns.extend([
                WordDefinitions.WORD.value,
                WordDefinitions.DEFINITION.value,
                EXAMPLE_SENTENCE_COLUMN,
            ])

        all_columns = words_columns + [
            StatsColumns.CORRECT_ANSWERS.value,
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value,
            StatsColumns.GOOD_ANSWER.value,
            StatsColumns.WORD_TO_LEARN.value,
            CHECKS_COLUMN,
            STREAK_COLUMN,
            LAST_CHECKED_STEP_COLUMN,
            LAST_CHECKED_AT_COLUMN,
            CARD_ID_COLUMN,
        ]

        new_data = []

        for control in self.lv.controls:
            if isinstance(control, (EditCardWords, EditCardDefinitions)):
                values = control.get_values()
                changed = control.has_changes()
                index = control.get_index()

                if values and changed:
                    existing_card_id = None
                    if (
                        index is not None
                        and CARD_ID_COLUMN in existing_data.columns
                        and index in existing_data.index
                    ):
                        raw_id = existing_data.at[index, CARD_ID_COLUMN]
                        if not pd.isna(raw_id):
                            existing_card_id = str(raw_id).strip() or None

                    existing_data = delete_row_at(existing_data, index)

                    values.update({
                        StatsColumns.CORRECT_ANSWERS.value: 0,
                        StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: False,
                        StatsColumns.GOOD_ANSWER.value: False,
                        StatsColumns.WORD_TO_LEARN.value: False,
                        CHECKS_COLUMN: 0,
                        STREAK_COLUMN: 0,
                        LAST_CHECKED_STEP_COLUMN: 0,
                        LAST_CHECKED_AT_COLUMN: None,
                        CARD_ID_COLUMN: existing_card_id,
                    })
                    new_data.append(values)

        for index in self.lv.deleted_indexes:
            existing_data = delete_row_at(existing_data, index)

        self.lv.deleted_indexes.clear()
        self.lv.edited = False

        new_df = pd.DataFrame(new_data, columns=all_columns)

        if not new_df.empty:
            existing_data = pd.concat([existing_data, new_df], ignore_index=True)

        existing_data = existing_data.reset_index(drop=True)

        first_create_save = self.title is not None
        save_set(existing_data, self.file_name, prune_tts=True)
        if first_create_save:
            add_new_file(
                self.file_name,
                title=self.title,
                subtitle=self.subtitle if self.subtitle is not None else "",
            )
            self.title = None
            self.subtitle = None

        e.page.show_dialog(ft.SnackBar(
            content=ft.Text("Changes saved"),
            bgcolor=ft.Colors.TEAL_600,
        ))

        if leave:
            self._leaving = True
            navigate_to(e.page, HOME_ROUTE)
        elif first_create_save:
            self.__reload_cards()
            reanchor_edit_on_home(e.page, self.file_name)
        else:
            self.__reload_cards()

        e.page.update()

    def __save_and_leave(self, e):
        if self._leaving:
            return
        if not self.__validate_for_save(e):
            return
        self.__save_changes(e, leave=True)

    def on_back_click(self, e):
        if not self.__has_changes():
            go_back(e.page)
            return

        create_alert_dialog(
            page=e.page,
            title="Unsaved changes",
            content="You have unsaved changes. Leave without saving?",
            close_button_text="Cancel",
            secondary_button_text="Don't save",
            secondary_action_function=lambda event: go_back(event.page),
            action_button_text="Save",
            action_function=self.__save_and_leave,
        )
