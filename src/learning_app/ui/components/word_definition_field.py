import flet as ft
import pandas as pd

from learning_app.data.constants import EXAMPLE_SENTENCE_COLUMN, WordDefinitions
from learning_app.data.example_sentence import (
    closest_gap_typo,
    display_form,
    example_sentence_error,
    matches_gap_answers,
    preview_parts,
)
from learning_app.data.set_settings import effective_set_settings
from learning_app.tts import TtsError, TtsNetworkError
from learning_app.ui.app_session import AppSession
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.components.base_word_field import BaseWordField
from learning_app.ui.components.controls import ProgressBar, WordField
from learning_app.ui.keyboard_shortcuts import pop_ctrl_s_action, push_ctrl_s_action
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import (
    LayoutMetrics,
    LayoutMetricsStore,
    is_mobile_platform,
    is_windows_platform,
    learn_definition_field_width,
)
from learning_app.ui.layout_tokens import LEARN_DEFINITION_CHECK_BUTTON_SCALE
from learning_app.ui.screens.word_list_menu import WordListMenu

# Fixed width so a blank gap does not reveal the answer's length.
_GAP_PLACEHOLDER = "_____"
_GAP_COLOR_DARK = ft.Colors.TEAL_200
_GAP_COLOR_LIGHT = ft.Colors.BLUE_ACCENT_700


class WordDefinitionField(BaseWordField):
    """Learn UI for a ``*_definitions.csv`` set (definition → word).

    Shows the definition prompt and a single answer field, with progress and
    the optional ``WordListMenu`` when ``session`` is ``False``. A card's
    example sentence follows the set's ``example_mode``: hidden, shown after
    Check, or shown with blank gaps before Check. Typing the gap texts in
    order counts as a correct answer only while those blanks are on screen
    (``"hint"`` mode). In ``"after_check"``, a card returning after a wrong
    answer behaves just like on its first appearance: the example stays hidden
    until Check.
    """

    def __init__(self, file_name, page=None, width=300, session=False):
        super().__init__(file_name, page, session=session)
        if not session:
            self.expand = True

        self._form_width = width
        field_width = learn_definition_field_width(width, page)

        self.definitionLabel = ft.Text(
            theme_style=ft.TextThemeStyle.TITLE_LARGE,
            text_align=ft.TextAlign.CENTER,
        )
        self.exampleText = ft.Text(
            size=16,
            italic=True,
            text_align=ft.TextAlign.CENTER,
            width=field_width,
            visible=False,
        )
        self._example = ""
        self._example_mode = "off"
        self._blank_gaps_shown = False
        self.word = WordField(label="", width=field_width)
        self.word.text_size = 30
        self.word.text_align = ft.TextAlign.CENTER
        shortcuts_on = not is_mobile_platform(page)
        self.checkButton = ft.Button(
            content="Start",
            on_click=self.on_check_click,
            tooltip="Ctrl+Enter" if shortcuts_on else None,
        )
        self.speakButton = ft.IconButton(
            icon=ft.Icons.VOLUME_UP,
            tooltip="Pronounce word (Ctrl+S)" if shortcuts_on else "Pronounce word",
            on_click=self.on_speak_click,
            disabled=True,
        )
        # Same footprint as speak so Check stays centered while speak sits
        # immediately to its right (not stretched to the field edge).
        self._speak_balance = ft.IconButton(
            icon=ft.Icons.VOLUME_UP,
            disabled=True,
            opacity=0,
        )
        self._speak_unlocked = False
        self._ctrl_s_registered = False
        self._tts_generation = 0
        self.check_row = ft.Row(
            controls=[self._speak_balance, self.checkButton, self.speakButton],
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        self.pb = ProgressBar(width=field_width)

        if not is_windows_platform(page):
            self.checkButton.scale = LEARN_DEFINITION_CHECK_BUTTON_SCALE

        self.active_controls = [
            self.pb,
            self.definitionLabel,
            self.exampleText,
            self.word,
            self.word.feedback,
            self.check_row,
            self.accept_button,
        ]

        self.menu_control = WordListMenu(file_name, on_back=self.back, width=width)
        self.controls = [self.menu_control] if not session else []
        self._apply_session_chrome_widths(field_width, width)

    def apply_layout(self, metrics: LayoutMetrics | None = None):
        if metrics is None:
            metrics = LayoutMetricsStore.refresh(self._get_page())
        self._form_width = metrics.form_width
        field_width = learn_definition_field_width(metrics.form_width, self._get_page())
        self.word.width = field_width
        self.word.feedback.width = field_width
        self.exampleText.width = field_width
        self.pb.width = field_width
        self._apply_session_chrome_widths(field_width, metrics.form_width, metrics=metrics)
        if self.menu_control in self.controls:
            self.menu_control.apply_layout(metrics)
        elif control_is_on_page(self):
            self.update()

    def compare_all_words(self):
        good_word = self.words.get_current_row()[WordDefinitions.WORD.value]
        typed = self.word.get_value() or ""
        gaps_filled = self._blank_gaps_shown and matches_gap_answers(typed, self._example)
        if self.word.contain_word(good_word) or gaps_filled:
            self.word.indicate_good_answer(good_word)
            return "correct"
        word_close = self.word.is_close_word(good_word)
        gap_typo = (
            closest_gap_typo(typed, self._example)
            if self._blank_gaps_shown
            else None
        )
        if word_close or gap_typo is not None:
            diff_target = None
            if gap_typo is not None:
                if not word_close:
                    diff_target = gap_typo
                else:
                    from learning_app.data.answer_diff import (
                        closest_alternative,
                        damerau_levenshtein_distance,
                    )

                    word_target = closest_alternative(typed, str(good_word)).lower()
                    typed_norm = typed.strip().lower()
                    if damerau_levenshtein_distance(
                        typed_norm, gap_typo.strip().lower()
                    ) < damerau_levenshtein_distance(typed_norm, word_target):
                        diff_target = gap_typo
            self.word.indicate_close_answer(good_word, diff_expected=diff_target)
            return "close"
        self.word.indicate_bad_answer(good_word)
        return "wrong"

    def set_next_word(self):
        self._invalidate_tts()
        if self.words.it_is_not_last_index_of_group():
            self.words.draw_new_row()
            self.definitionLabel.value = self.words.get_current_row()[WordDefinitions.DEFINITION.value]
            self._load_example()
            self._show_example(filled=False)
            self.word.reset()
        else:
            self.menu()
        self._set_speak_unlocked(False)
        self._refresh_session_chrome()
        self.update()

    def _load_example(self):
        row = self.words.get_current_row()
        value = row[EXAMPLE_SENTENCE_COLUMN] if EXAMPLE_SENTENCE_COLUMN in row.index else None
        text = "" if value is None or pd.isna(value) else str(value).strip()
        self._example = "" if example_sentence_error(text) else text
        self._example_mode = effective_set_settings(self.file_name).example_mode

    def _show_example(self, filled: bool):
        show_blanks = not filled and self._example_mode == "hint"
        show_filled = filled and self._example_mode in {"hint", "after_check"}
        shown = self._example != "" and (show_blanks or show_filled)
        self._blank_gaps_shown = shown and show_blanks
        self.exampleText.visible = shown
        if not shown:
            self.exampleText.spans = []
            return
        color = _GAP_COLOR_DARK if AppTheme.is_dark_mode() else _GAP_COLOR_LIGHT
        gap_style = ft.TextStyle(weight=ft.FontWeight.BOLD, color=color)
        spans = []
        for piece in preview_parts(self._example):
            if piece.is_gap:
                text = display_form(piece.text) if filled else _GAP_PLACEHOLDER
                spans.append(ft.TextSpan(text=text, style=gap_style if filled else None))
            elif piece.text:
                spans.append(ft.TextSpan(text=piece.text))
        self.exampleText.value = ""
        self.exampleText.spans = spans

    def focus_first_empty_input(self):
        if self.word.is_awaiting_input():
            self._focus_field(self.word)

    def _speak_shortcut_visible(self) -> bool:
        return self._speak_unlocked and self._shortcuts_enabled()

    def _sync_shortcut_tooltips(self):
        super()._sync_shortcut_tooltips()
        if self._shortcuts_enabled():
            self.speakButton.tooltip = "Pronounce word (Ctrl+S)"
        else:
            self.speakButton.tooltip = "Pronounce word"

    def _register_ctrl_enter(self):
        super()._register_ctrl_enter()
        if not self._shortcuts_enabled() or self._ctrl_s_registered:
            return
        push_ctrl_s_action(self._get_page(), self._on_ctrl_s, owner=self)
        self._ctrl_s_registered = True

    def _unregister_ctrl_enter(self):
        if self._ctrl_s_registered:
            pop_ctrl_s_action(self._get_page(), self._on_ctrl_s)
            self._ctrl_s_registered = False
        super()._unregister_ctrl_enter()

    def _on_ctrl_s(self, e):
        if not self._session_active or not self._speak_unlocked:
            return
        if getattr(self.speakButton, "disabled", False):
            return
        page = self._get_page()
        if page is not None and hasattr(page, "run_task"):
            page.run_task(self._speak_current_word, True)

    def on_check_click(self, e):
        super().on_check_click(e)
        revealed = self._answer_is_revealed()
        self._set_speak_unlocked(revealed)
        if revealed:
            self._show_example(filled=True)
        if control_is_on_page(self):
            self.update()
        if revealed and effective_set_settings(self.file_name).auto_speak:
            page = self._get_page()
            if page is not None:
                page.run_task(self._speak_current_word, False)

    def will_unmount(self):
        self._invalidate_tts()
        super().will_unmount()

    def _invalidate_tts(self) -> None:
        self._tts_generation += 1
        AppSession.cancel_speech()

    def _set_speak_unlocked(self, unlocked: bool) -> None:
        self._speak_unlocked = unlocked
        self.speakButton.disabled = not unlocked
        self._refresh_session_chrome()

    async def on_speak_click(self, e):
        await self._speak_current_word(True)

    async def _speak_current_word(self, notify_errors: bool):
        if not self._speak_unlocked:
            return
        word = self.words.get_current_row()[WordDefinitions.WORD.value]
        if word is None or str(word).strip() in ("", "nan"):
            return

        self._tts_generation += 1
        expected_gen = self._tts_generation
        self.speakButton.disabled = True
        if control_is_on_page(self):
            self.update()
        try:
            await AppSession.speak(
                str(word),
                effective_set_settings(self.file_name).language,
            )
        except TtsNetworkError:
            if notify_errors and expected_gen == self._tts_generation:
                self._show_tts_error("Could not play pronunciation. Check your internet connection.")
        except TtsError:
            if notify_errors and expected_gen == self._tts_generation:
                self._show_tts_error("Could not play pronunciation.")
        finally:
            if expected_gen == self._tts_generation:
                self.speakButton.disabled = not self._speak_unlocked
                if control_is_on_page(self):
                    self.update()

    def _show_tts_error(self, message: str) -> None:
        page = self._get_page()
        if page is None:
            return
        page.show_dialog(ft.SnackBar(content=ft.Text(message)))
