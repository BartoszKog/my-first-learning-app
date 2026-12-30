import threading
from fractions import Fraction
from typing import Literal

import flet as ft

from learning_app.data.app_data import AppData, set_default_progress
from learning_app.data.set_settings import effective_set_settings
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.keyboard_shortcuts import (
    pop_ctrl_enter_action,
    pop_ctrl_shift_enter_action,
    push_ctrl_enter_action,
    push_ctrl_shift_enter_action,
)
from learning_app.ui.layout_metrics import is_mobile_platform
from learning_app.ui.page_functions import create_alert_dialog

AnswerOutcome = Literal["correct", "close", "wrong"]

_SESSION_PRIMARY_LABELS = frozenset({"Check", "Next"})
KNOWN_HINT_TEXT = "A correct answer will mark this card as Known."
ACCEPT_CLOSE_LABEL = "Count as correct"
_KNOWN_HINT_COLOR_DARK = ft.Colors.BLUE_300
_KNOWN_HINT_COLOR_LIGHT = ft.Colors.BLUE_700
_ACCEPT_COLOR_DARK = ft.Colors.GREEN_300
_ACCEPT_COLOR_LIGHT = ft.Colors.GREEN_700


def known_hint_color():
    """Blue for the Known hint. Lighter on a dark theme, deeper on a light one."""
    if AppTheme.is_dark_mode():
        return _KNOWN_HINT_COLOR_DARK
    return _KNOWN_HINT_COLOR_LIGHT


def accept_button_color():
    """Green for the Count as correct override button, matching theme contrast."""
    if AppTheme.is_dark_mode():
        return _ACCEPT_COLOR_DARK
    return _ACCEPT_COLOR_LIGHT


def _shortcut_label(text: str) -> ft.Text:
    return ft.Text(text, size=12, color=ft.Colors.OUTLINE)


def _key_hint(keys: str, label: ft.Text) -> ft.Row:
    return ft.Row(
        tight=True,
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Container(
                content=ft.Text(
                    keys,
                    size=11,
                    font_family="monospace",
                    color=ft.Colors.ON_SURFACE_VARIANT,
                ),
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                border_radius=4,
                padding=ft.Padding.symmetric(horizontal=5, vertical=1),
                bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.ON_SURFACE),
            ),
            label,
        ],
    )


class BaseWordField(ft.Column):
    """Shared learn menu and session loop over one ``AppData`` set.

    Subclasses supply visible fields and buttons. This base owns starting and
    stopping a session, checking answers, advancing the practice group,
    re-queueing missed cards later in the session when ``retry_until_correct``
    is enabled, offering a ``Count as correct`` override on close typos, and
    offering progress reset when every row is learned.

    During a session the Known hint is the first control, above the progress
    bar. It is shown only before Check, and only when the next correct answer
    would mark the card Known. On a phone or tablet the session does not
    register keyboard shortcuts and does not show the shortcut bar.

    Args:
        file_name: Set basename or path loaded into ``AppData``.
        page: Application page used for navigation and dialogs.
        session: ``False`` for the learn menu; ``True`` for an active session.
    """

    def __init__(self, file_name, page=None, session=False):
        super().__init__()
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        if session:
            self.expand = True
            self.alignment = ft.MainAxisAlignment.START
            self.spacing = 0
        self.words = AppData(file_name)
        self.file_name = file_name
        self._app_page = page
        self.session = session
        self._session_active = False
        self._pending_close_decision = False
        self._session_graded_indexes: set[object] = set()
        self._session_fail_counts: dict[object, int] = {}
        self._session_retry_base_offsets: dict[object, int] = {}
        self._ctrl_enter_registered = False
        self.lock = threading.Lock()
        self.known_hint = ft.Text(
            KNOWN_HINT_TEXT,
            size=13,
            text_align=ft.TextAlign.CENTER,
            color=known_hint_color(),
            visible=False,
        )
        self.accept_button = ft.OutlinedButton(
            content=ft.Text(ACCEPT_CLOSE_LABEL, max_lines=1),
            icon=ft.Icons.CHECK,
            on_click=self.on_accept_close_click,
            visible=False,
            tooltip=None if is_mobile_platform(page) else "Ctrl+Shift+Enter",
            style=self._accept_button_style(),
        )
        self._session_body = ft.Column(
            expand=True,
            spacing=10,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        )
        self._enter_hint_label = _shortcut_label("Check")
        self._speak_hint = _key_hint("Ctrl+S", _shortcut_label("Speak"))
        self._speak_hint.visible = False
        self._accept_hint = _key_hint("Ctrl+Shift+Enter", _shortcut_label(ACCEPT_CLOSE_LABEL))
        self._accept_hint.visible = False
        self._shortcut_footer = ft.Container(
            content=ft.Row(
                controls=[
                    _key_hint("Ctrl+Enter", self._enter_hint_label),
                    _key_hint("Ctrl+B", _shortcut_label("Back")),
                    self._speak_hint,
                    self._accept_hint,
                ],
                alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                wrap=True,
                spacing=14,
                run_spacing=8,
            ),
            border=ft.Border(top=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)),
            padding=ft.Padding.only(left=12, top=10, right=12, bottom=12),
        )

    def _get_check_button_text(self):
        text = getattr(self.checkButton, "text", None)
        if text:
            return text

        content = getattr(self.checkButton, "content", None)
        if isinstance(content, str):
            return content

        return getattr(content, "value", None)

    def _set_check_button_text(self, text):
        if hasattr(self.checkButton, "text"):
            self.checkButton.text = text
            if isinstance(getattr(self.checkButton, "content", None), str):
                self.checkButton.content = None
        else:
            self.checkButton.content = text

    def _get_page(self):
        try:
            page = self.page
        except RuntimeError:
            page = None
        return page or self._app_page

    def did_mount(self):
        self._sync_shortcut_tooltips()
        if self.session:
            self.start()
            if self._session_active:
                self._register_ctrl_enter()
                self.focus_first_empty_input()

    @staticmethod
    def _accept_button_style() -> ft.ButtonStyle:
        color = accept_button_color()
        return ft.ButtonStyle(
            color=color,
            icon_color=color,
            side=ft.BorderSide(1, color),
        )

    def will_unmount(self):
        # Keep last_group_of_indexes so "Previous session" still highlights the
        # queue the user had started, including after a forced back (browser /
        # system back). A completed leave via menu() already skips this path.
        self._unregister_ctrl_enter()
        self._session_active = False
        self._pending_close_decision = False
        self.accept_button.visible = False
        self._accept_hint.visible = False

    def _shortcuts_enabled(self) -> bool:
        """Keyboard shortcuts and the shortcut bar are for non-mobile devices."""
        return not is_mobile_platform(self._get_page())

    def _sync_shortcut_tooltips(self):
        shortcuts_on = self._shortcuts_enabled()
        button = getattr(self, "checkButton", None)
        if button is not None:
            button.tooltip = "Ctrl+Enter" if shortcuts_on else None
        self.accept_button.tooltip = "Ctrl+Shift+Enter" if shortcuts_on else None

    def _speak_shortcut_visible(self) -> bool:
        """Ctrl+S is a definitions-only shortcut, and only after Check."""
        return False

    def _session_viewport_height(self, metrics=None) -> float | None:
        if metrics is not None and getattr(metrics, "viewport_height", None):
            return metrics.viewport_height
        page = self._get_page()
        if page is None:
            return None
        height = getattr(page, "height", None)
        if height:
            return height
        window = getattr(page, "window", None)
        if window is not None and getattr(window, "height", None):
            return window.height
        return None

    def _sync_session_scroll(self, metrics=None) -> None:
        height = self._session_viewport_height(metrics)
        if height is not None and height < 640:
            self._session_body.scroll = ft.ScrollMode.AUTO
        else:
            self._session_body.scroll = None

    def _apply_session_chrome_widths(
        self,
        field_width: float,
        form_width: float,
        metrics=None,
    ) -> None:
        self.known_hint.width = field_width
        if not self.session:
            return
        self.width = form_width
        self._shortcut_footer.width = form_width
        self._sync_session_scroll(metrics)

    def _mount_session_layout(self):
        self._sync_shortcut_tooltips()
        self._sync_session_scroll()
        self._session_body.controls = [self.known_hint, *self.active_controls]
        self.controls.clear()
        self.controls.append(self._session_body)
        if self._shortcuts_enabled():
            self.controls.append(self._shortcut_footer)

    def _refresh_session_chrome(self) -> None:
        if not self.session:
            return
        awaiting_check = self._get_check_button_text() == "Check"
        self.known_hint.color = known_hint_color()
        self.known_hint.visible = (
            self._session_active
            and awaiting_check
            and self.words.is_one_correct_from_known()
        )
        accept_visible = (
            self._session_active
            and self._pending_close_decision
            and not awaiting_check
        )
        self.accept_button.style = self._accept_button_style()
        self.accept_button.visible = accept_visible
        self._accept_hint.visible = accept_visible and self._shortcuts_enabled()
        label = self._get_check_button_text()
        if label not in _SESSION_PRIMARY_LABELS:
            label = "Check"
        self._enter_hint_label.value = label
        self._speak_hint.visible = self._speak_shortcut_visible()

    def _register_ctrl_enter(self):
        if not self._shortcuts_enabled() or self._ctrl_enter_registered:
            return
        page = self._get_page()
        push_ctrl_enter_action(page, self._on_ctrl_enter, owner=self)
        push_ctrl_shift_enter_action(page, self._on_ctrl_shift_enter, owner=self)
        self._ctrl_enter_registered = True

    def _unregister_ctrl_enter(self):
        if not self._ctrl_enter_registered:
            return
        page = self._get_page()
        pop_ctrl_enter_action(page, self._on_ctrl_enter)
        pop_ctrl_shift_enter_action(page, self._on_ctrl_shift_enter)
        self._ctrl_enter_registered = False

    def _on_ctrl_enter(self, e):
        if not self._session_active:
            return
        if getattr(self.checkButton, "disabled", False):
            return
        if self._get_check_button_text() not in _SESSION_PRIMARY_LABELS:
            return
        self.on_check_click(e)
        if self._session_active:
            self.focus_first_empty_input()

    def _on_ctrl_shift_enter(self, e):
        if not self._session_active or not self._pending_close_decision:
            return
        if getattr(self.accept_button, "disabled", False):
            return
        if self._get_check_button_text() != "Next":
            return
        self.on_accept_close_click(e)
        if self._session_active:
            self.focus_first_empty_input()

    def _focus_field(self, field):
        page = self._get_page()
        if page is None or not hasattr(page, "run_task"):
            return
        page.run_task(field.focus)

    def focus_first_empty_input(self):
        """Focus the first empty editable answer field, if any."""
        return

    def menu(self):
        self._session_active = False
        self._pending_close_decision = False
        self.accept_button.visible = False
        from learning_app.ui.navigation import go_back

        go_back(self._get_page())

    def _leave_session_if_needed(self, e=None):
        if self.session:
            from learning_app.ui.navigation import go_back

            go_back(self._get_page() or (e.page if e else None))

    def set_default_progress_action(self, e):
        set_default_progress(self.file_name)
        if self.session:
            # Session view has no mounted WordListMenu; returning to learn
            # refreshes the menu via the router.
            self._leave_session_if_needed(e)
            return
        self.menu_control.refresh_content()
        self.words.refresh()
        e.page.update()

    def show_all_words_learned_dialog(self):
        create_alert_dialog(
            page=self._get_page(),
            title="Congratulations, all words learned!",
            content="If you want to start again, set the progress to 0.",
            close_button_text="Close",
            action_button_text="Set progress to 0",
            action_function=self.set_default_progress_action,
            close_action_function=self._leave_session_if_needed if self.session else None,
        )

    def back(self):
        self.words.delete_last_group_of_indexes()

    def start(self):
        if not self.words.are_all_words_learned():
            self._session_active = True
            self._pending_close_decision = False
            self.accept_button.visible = False
            self.accept_button.disabled = False
            self._mount_session_layout()
            self.update()
            self.pb.reset()
            self._session_graded_indexes = set()
            self._session_fail_counts = {}
            self._session_retry_base_offsets = {}
            self.on_session_start()
            self._set_check_button_text("Check")
            length = self.words.draw_index_group(save_indexes_in_class_art=True)
            self.pb.set_max_qty(length)
            self.set_next_word()
            self._refresh_session_chrome()
            self.update()
        else:
            self.show_all_words_learned_dialog()

    def _compute_retry_offset(self, index, prior_mistakes: int) -> int:
        if index not in self._session_retry_base_offsets:
            self._session_retry_base_offsets[index] = 2 if prior_mistakes >= 1 else 3
        base_offset = self._session_retry_base_offsets[index]
        fail_count = self._session_fail_counts.get(index, 0) + 1
        self._session_fail_counts[index] = fail_count
        return max(1, base_offset - (fail_count - 1))

    @staticmethod
    def _normalize_outcome(result) -> AnswerOutcome:
        if result in ("correct", "close", "wrong"):
            return result
        return "correct" if result else "wrong"

    def _apply_graded_outcome(self, all_correct: bool) -> None:
        idx = self.words.current_word_index
        already_graded = idx in self._session_graded_indexes
        prior_mistakes = self.words.row_mistakes(idx)

        if not already_graded:
            self._session_graded_indexes.add(idx)
            if all_correct:
                self.words.good_answer_at_current_row()
            else:
                self.words.bad_answer_at_current_row()

        if all_correct:
            self.on_card_completed(idx)
        elif effective_set_settings(self.file_name).retry_until_correct:
            offset = self._compute_retry_offset(idx, prior_mistakes)
            self.on_card_retry_scheduled(idx)
            self.words.requeue_current_row(offset)

        delta = self.session_progress_delta(all_correct)
        if delta:
            self.pb.increase_by_amount(delta)

    def _advance_to_next_card(self) -> None:
        self._set_check_button_text("Check")
        self.set_next_word()
        self.checkButton.disabled = False
        self.accept_button.disabled = False
        self._refresh_session_chrome()
        self.update()

    def on_check_click(self, e):
        with self.lock:
            button_text = self._get_check_button_text()
            if button_text == "Check":
                self.checkButton.disabled = True
                self.accept_button.visible = False
                self.update()
                outcome = self._normalize_outcome(self.compare_all_words())
                if outcome == "close":
                    self._pending_close_decision = True
                    self.accept_button.disabled = False
                else:
                    self._pending_close_decision = False
                    self._apply_graded_outcome(outcome == "correct")

                self._set_check_button_text("Next")
                self.checkButton.disabled = False
                self._refresh_session_chrome()
                self.update()
            elif button_text == "Next":
                self.checkButton.disabled = True
                self.accept_button.disabled = True
                self.update()
                if self._pending_close_decision:
                    self._pending_close_decision = False
                    self.accept_button.visible = False
                    self._apply_graded_outcome(False)
                self._advance_to_next_card()

    def on_accept_close_click(self, e):
        with self.lock:
            if not self._pending_close_decision or self._get_check_button_text() != "Next":
                return
            self.checkButton.disabled = True
            self.accept_button.disabled = True
            self.update()
            self._pending_close_decision = False
            self.accept_button.visible = False
            self._apply_graded_outcome(True)
            self._advance_to_next_card()

    def _answer_is_revealed(self) -> bool:
        return self._get_check_button_text() == "Next"

    def on_session_start(self):
        """Reset subclass per-session state when a new round starts."""
        return

    def on_card_retry_scheduled(self, index):
        """Called when ``index`` is re-queued for a deferred retry in this session."""
        return

    def on_card_completed(self, index):
        """Called when ``index`` is answered correctly in this session."""
        return

    def session_progress_delta(self, all_correct: bool) -> Fraction:
        """Share of one card this Check adds to the session progress bar.

        A finished card, and any Check while retry is off, counts as ``1``.
        A miss with retry on counts as ``0`` until a subclass credits part of
        the card, as word formations do per field.
        """
        if all_correct or not effective_set_settings(self.file_name).retry_until_correct:
            return Fraction(1)
        return Fraction(0)

    def compare_all_words(self):
        raise NotImplementedError("This method should be overridden in subclasses")

    def set_next_word(self):
        raise NotImplementedError("This method should be overridden in subclasses")
