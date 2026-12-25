import random as rd
from fractions import Fraction
from typing import Dict

import flet as ft

from learning_app.data.set_settings import effective_set_settings
from learning_app.ui.components.base_word_field import BaseWordField
from learning_app.ui.components.controls import ProgressBar, WordField
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import (
    LayoutMetrics,
    LayoutMetricsStore,
    is_mobile_platform,
    learn_words_field_width,
)
from learning_app.ui.screens.word_list_menu import WordListMenu


class WordFields(BaseWordField):
    """Learn UI for a ``*_words.csv`` set (parts-of-speech fields).

    Builds verb/person/thing/adjective/adverb inputs, progress, and the optional
    ``WordListMenu`` when ``session`` is ``False``.
    """

    def __init__(self, file_name: str = "data_words.csv", page=None, width=300, session=False):
        super().__init__(file_name, page, session=session)
        if not session:
            self.expand = True

        self._form_width = width
        field_width = learn_words_field_width(width, page)

        self.dict_word_fields: Dict[str, WordField] = {}
        self._saved_retry_state: dict[object, tuple[str, set[str]]] = {}
        self._check_newly_correct = 0
        self._check_newly_close = 0
        self._check_answerable = 0

        self.Word = ft.Text("Word", theme_style=ft.TextThemeStyle.TITLE_LARGE)
        self.verbWord = WordField(label="Verb", width=field_width)
        self.nounPersonWord = WordField(label="Noun (person)", width=field_width)
        self.nounThingWord = WordField(label="Noun (thing)", width=field_width)
        self.adjWord = WordField(label="Adjective", width=field_width)
        self.advWord = WordField(label="Adverb", width=field_width)
        self.checkButton = ft.Button(
            content="Start",
            on_click=self.on_check_click,
            tooltip=None if is_mobile_platform(page) else "Ctrl+Enter",
        )
        self.pb = ProgressBar(width=field_width)

        self.dict_word_fields = {
            "verb": self.verbWord,
            "person": self.nounPersonWord,
            "thing": self.nounThingWord,
            "adjective": self.adjWord,
            "adverb": self.advWord,
        }

        self.active_controls = [
            self.pb,
            ft.Row([self.Word, self.checkButton], alignment=ft.MainAxisAlignment.CENTER),
            self.accept_button,
        ]
        for word_field in self.dict_word_fields.values():
            self.active_controls.extend([word_field, word_field.feedback])

        self.menu_control = WordListMenu(file_name, on_back=self.back, width=width)
        self.controls = [self.menu_control] if not session else []
        self._apply_session_chrome_widths(field_width, width)

    def apply_layout(self, metrics: LayoutMetrics | None = None):
        if metrics is None:
            metrics = LayoutMetricsStore.refresh(self._get_page())
        self._form_width = metrics.form_width
        field_width = learn_words_field_width(metrics.form_width, self._get_page())
        for word_field in self.dict_word_fields.values():
            word_field.width = field_width
            word_field.feedback.width = field_width
        self.pb.width = field_width
        self._apply_session_chrome_widths(field_width, metrics.form_width, metrics=metrics)
        if self.menu_control in self.controls:
            self.menu_control.apply_layout(metrics)
        elif control_is_on_page(self):
            self.update()

    def compare_all_words(self):
        newly_correct = 0
        newly_close = 0
        answerable = 0
        evaluated: list[tuple[WordField, object, str]] = []
        row_without_nan = self.words.get_current_row()
        for column_name in row_without_nan.index:
            word_field = self.dict_word_fields[column_name]
            answerable += 1
            if word_field.is_indicated_correct():
                continue
            word_class = row_without_nan[column_name]
            if word_field.contain_word(word_class):
                evaluated.append((word_field, word_class, "correct"))
            elif word_field.is_close_word(word_class):
                evaluated.append((word_field, word_class, "close"))
            else:
                evaluated.append((word_field, word_class, "wrong"))

        has_wrong = any(kind == "wrong" for _, _, kind in evaluated)
        has_close = any(kind == "close" for _, _, kind in evaluated)

        for word_field, word_class, kind in evaluated:
            if kind == "correct":
                word_field.indicate_good_answer(word_class)
                newly_correct += 1
            elif kind == "close" and not has_wrong:
                word_field.indicate_close_answer(word_class)
                newly_close += 1
            else:
                word_field.indicate_bad_answer(word_class)

        self._check_newly_correct = newly_correct
        self._check_newly_close = newly_close
        self._check_answerable = answerable
        if has_wrong:
            return "wrong"
        if has_close:
            return "close"
        return "correct"

    def session_progress_delta(self, all_correct: bool) -> Fraction:
        """Credit each newly correct field as ``1 / answerable`` while retry is on.

        Locked fields from an earlier attempt stay in the denominator and out
        of the numerator, so the attempts on one card still add up to ``1``.
        When a close-typo card is accepted via ``Count as correct``, its close
        fields are credited along with newly exact fields.
        """
        if not effective_set_settings(self.file_name).retry_until_correct:
            return Fraction(1)
        if self._check_answerable <= 0:
            return Fraction(1 if all_correct else 0)
        credited = self._check_newly_correct + (self._check_newly_close if all_correct else 0)
        return Fraction(credited, self._check_answerable)

    def on_session_start(self):
        self._saved_retry_state = {}

    def on_card_retry_scheduled(self, index):
        correct_cols = {
            colname
            for colname in self.words.colnames_in_WordFields()
            if self.dict_word_fields[colname].is_indicated_correct()
        }
        self._saved_retry_state[index] = (self.Word.value, correct_cols)

    def on_card_completed(self, index):
        self._saved_retry_state.pop(index, None)

    def set_next_word(self):
        if self.words.it_is_not_last_index_of_group():
            self.words.draw_new_row()
            idx = self.words.current_word_index
            saved = self._saved_retry_state.get(idx)
            if saved is not None:
                prompt, correct_cols = saved
                self.Word.value = prompt
                row = self.words.get_current_row()
                for colname in self.words.colnames_in_WordFields():
                    word_field = self.dict_word_fields[colname]
                    word_field.reset()
                    if colname in correct_cols and colname in row.index:
                        word_field.indicate_good_answer(row[colname])
            else:
                word_label = rd.choice(self.words.get_current_words_list())
                if not isinstance(word_label, str):
                    word_label = str(word_label)
                if "/" in word_label:
                    self.Word.value = rd.choice(word_label.split("/"))
                else:
                    self.Word.value = word_label
                for colname in self.words.colnames_in_WordFields():
                    self.dict_word_fields[colname].reset()
            for nan_colname in self.words.colnames_with_nan():
                self.dict_word_fields[nan_colname].disable()
        else:
            self.menu()
        self._refresh_session_chrome()
        self.update()

    def focus_first_empty_input(self):
        for colname in self.words.colnames_in_WordFields():
            word_field = self.dict_word_fields[colname]
            if word_field.is_awaiting_input():
                self._focus_field(word_field)
                return
