"""Focused Deep screen for an Anki-style daily SRS flashcard review session."""

from __future__ import annotations

import asyncio
import random as rd
import time
from dataclasses import dataclass, replace

import flet as ft

from learning_app.data.example_sentence import (
    display_form,
    example_sentence_error,
    preview_parts,
)
from learning_app.data.review_service import (
    ReviewExcludeUndoToken,
    ReviewQueueItem,
    ReviewUndoToken,
    build_review_queue,
    exclude_card_from_review,
    extra_due_batch_size,
    extra_new_batch_size,
    get_review_dashboard_summary,
    record_review_grade,
    review_fuzz_seed,
    undo_card_review_exclusion,
    undo_review_grade,
)
from learning_app.data.set_settings import effective_set_settings
from learning_app.data.srs import (
    AGAIN_REQUEUE_OFFSET,
    ReviewRating,
    local_review_day,
    preview_intervals,
    schedule_next,
)
from learning_app.tts import TtsError, TtsNetworkError
from learning_app.ui.app_session import AppSession
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.keyboard_shortcuts import (
    pop_ctrl_b_action,
    pop_ctrl_enter_action,
    pop_ctrl_s_action,
    pop_ctrl_z_action,
    pop_key_action,
    push_ctrl_b_action,
    push_ctrl_enter_action,
    push_ctrl_s_action,
    push_ctrl_z_action,
    push_key_action,
)
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.layout_tokens import REVIEW_CARD_MIN_HEIGHT_RATIO
from learning_app.ui.navigation import go_back
from learning_app.ui.routable_screen import RoutableScreenMixin, control_in_active_view

_GAP_PLACEHOLDER = "_____"
_GAP_COLOR_DARK = ft.Colors.TEAL_200
_GAP_COLOR_LIGHT = ft.Colors.BLUE_ACCENT_700
_LABEL_COLOR = ft.Colors.BLUE_GREY_400

_WORD_FORM_LABELS: tuple[tuple[str, str], ...] = (
    ("verb", "Verb"),
    ("person", "Noun (person)"),
    ("thing", "Noun (thing)"),
    ("adjective", "Adjective"),
    ("adverb", "Adverb"),
)

# Matches the height of top_bar + progress_label + progress_bar + 3x14px spacing so
# the card + action/rating block centers relative to the full available screen height
# instead of only the area below the progress bar. Placed inside the scrollable stage
# so tall cards on short screens clamp below the progress bar without losing bottom
# viewport space or overlapping the header.
_HEADER_BALANCE_HEIGHT = 105
_SHORT_SCREEN_HEIGHT_THRESHOLD = 640
_SHORT_SCREEN_BALANCE_HEIGHT = 12


@dataclass
class _SessionUndoState:
    item: ReviewQueueItem
    prompt_word: str
    previous_queue: list[ReviewQueueItem]
    previous_completed: set[str]
    previous_initial_count: int
    grade_token: ReviewUndoToken | None = None
    rating: ReviewRating | None = None
    exclude_token: ReviewExcludeUndoToken | None = None


class ReviewSessionControl(RoutableScreenMixin, ft.Column):
    """Run an active daily SRS review session over definitions and word-formation cards."""

    EXCLUDE_COOLDOWN_SECONDS = 0.5

    def __init__(
        self,
        page=None,
        width: float = 340,
        *,
        file_name: str | None = None,
        ignore_daily_cap: bool = False,
        extra_mode: str | None = None,
    ):
        super().__init__()
        self._app_page = page
        self._form_width = width
        self.file_name = file_name
        resolved_extra = (extra_mode or "").strip().lower() or None
        if resolved_extra is None and ignore_daily_cap:
            resolved_extra = "all"
        self.extra_mode: str | None = resolved_extra
        self.ignore_daily_cap = bool(ignore_daily_cap or self.extra_mode is not None)
        self._study_day = local_review_day()

        self.expand = True
        self.alignment = ft.MainAxisAlignment.START
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.spacing = 14

        self._shortcuts_registered = False
        self._exclude_locked_until: float = 0.0
        self._exclude_guard_version: int = 0
        self._tts_generation: int = 0
        self._active_tts_task: asyncio.Task | None = None
        self._focused_top_bar_buttons: set[ft.Control] = set()
        self.queue: list[ReviewQueueItem] = []
        self.initial_count: int = 0
        self.completed_card_ids: set[str] = set()
        self.rating_counts: dict[ReviewRating, int] = {r: 0 for r in ReviewRating}
        self.revealed: bool = False
        self._current_item: ReviewQueueItem | None = None
        self._current_prompt_word: str = ""
        self._last_undo: _SessionUndoState | None = None
        self.current_card_status_label: str = ""
        self.tomorrow_forecast_text: ft.Text | None = None
        self.no_new_cards_hint_text: ft.Text | None = None
        self.extra_new_warning_text: ft.Text | None = None
        self.continue_daily_button: ft.Button | None = None
        self.review_more_due_button: ft.Control | None = None
        self.review_more_new_button: ft.Control | None = None
        self.review_more_button: ft.Control | None = None
        self.done_button: ft.OutlinedButton | None = None

        self.back_button = ft.IconButton(
            icon=ft.Icons.ARROW_BACK,
            tooltip="Back (Ctrl+B)",
            width=40,
            on_click=self.on_back_click,
        )
        self.back_button.on_focus = self._make_top_bar_focus_handler(self.back_button, True)
        self.back_button.on_blur = self._make_top_bar_focus_handler(self.back_button, False)
        self.top_bar_balance_spacer = ft.Container(
            width=40,
            visible=(width >= 420),
        )
        self._set_chip_icon = ft.Icon(ft.Icons.STYLE, size=15)
        self.set_chip_text = ft.Text(
            "Daily review",
            size=12,
            weight=ft.FontWeight.W_500,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
            max_width=self._set_chip_text_max_width(width),
        )
        self.set_chip = ft.Container(
            content=ft.Row(
                [self._set_chip_icon, self.set_chip_text],
                spacing=6,
                tight=True,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=10, vertical=5),
            border_radius=16,
            tooltip="Daily review",
        )
        self._sync_set_chip_theme()
        self.exclude_button = ft.IconButton(
            icon=ft.Icons.REMOVE_CIRCLE_OUTLINE,
            tooltip="Remove card from daily reviews",
            width=40,
            disabled=True,
            on_click=self.on_exclude_click,
        )
        self.exclude_button.on_focus = self._make_top_bar_focus_handler(
            self.exclude_button, True
        )
        self.exclude_button.on_blur = self._make_top_bar_focus_handler(
            self.exclude_button, False
        )
        self.undo_button = ft.IconButton(
            icon=ft.Icons.UNDO,
            tooltip="Undo last action (Ctrl+Z)",
            width=40,
            disabled=True,
            on_click=self.on_undo_click,
        )
        self.undo_button.on_focus = self._make_top_bar_focus_handler(self.undo_button, True)
        self.undo_button.on_blur = self._make_top_bar_focus_handler(self.undo_button, False)
        self.top_bar = ft.Row(
            [
                self.back_button,
                self.top_bar_balance_spacer,
                ft.Container(
                    content=self.set_chip,
                    expand=True,
                    alignment=ft.Alignment.CENTER,
                    padding=ft.Padding.symmetric(horizontal=4),
                ),
                self.exclude_button,
                self.undo_button,
            ],
            spacing=0,
            width=width,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        self.progress_label = ft.Text("", size=13, color=_LABEL_COLOR)
        self.progress_bar = ft.ProgressBar(
            value=0.0,
            width=width,
            color=ft.Colors.TEAL,
            bgcolor=ft.Colors.BLUE_GREY_800,
        )

        initial_metrics = self.resolve_layout_metrics()
        self.card_body = ft.Column(
            spacing=12,
            tight=True,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            width=max(0, width - 32),
        )
        self.card_container = ft.Container(
            content=self.card_body,
            padding=16,
            border_radius=10,
            border=ft.Border.all(1.5, ft.Colors.TEAL_700),
            alignment=ft.Alignment.CENTER,
            width=width,
            min_height=initial_metrics.viewport_height * REVIEW_CARD_MIN_HEIGHT_RATIO,
        )

        self.show_answer_button = ft.Button(
            content="Show answer",
            icon=ft.Icons.VISIBILITY,
            on_click=self.on_show_answer_click,
            tooltip="Space or Ctrl+Enter",
            width=width,
            style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=12, vertical=10)),
        )

        self.rating_buttons: dict[ReviewRating, ft.Button] = {}
        self.rating_row = ft.Row(
            controls=[],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            spacing=6,
            width=width,
            visible=False,
        )

        self.summary_container = ft.Column(
            spacing=14,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            width=width,
            visible=False,
        )

        self.card_stage = ft.Column(
            controls=[
                self.card_container,
                self.show_answer_button,
                self.rating_row,
                self.summary_container,
            ],
            spacing=14,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            width=width,
        )
        self.stage_balance = ft.Container(
            content=self.card_stage,
            padding=ft.Padding.only(
                bottom=self._stage_balance_bottom(initial_metrics.viewport_height)
            ),
            width=width,
        )
        self.stage_column = ft.Column(
            controls=[self.stage_balance],
            tight=True,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            scroll=ft.ScrollMode.AUTO,
            width=width,
        )
        self.centered_stage = ft.Container(
            content=self.stage_column,
            expand=True,
            alignment=ft.Alignment.CENTER,
            width=width,
        )

        self.controls = [
            self.top_bar,
            self.progress_label,
            self.progress_bar,
            self.centered_stage,
        ]

        self._load_session(
            ignore_daily_cap=self.ignore_daily_cap,
            extra_mode=self.extra_mode,
        )

    def _get_page(self):
        if control_is_on_page(self):
            return self.page
        return self._app_page or AppSession.get_page()

    def _is_in_active_view(self, e=None) -> bool:
        page = getattr(e, "page", None) or self._get_page()
        return control_in_active_view(self, page)

    def _make_top_bar_focus_handler(self, button: ft.Control, focused: bool):
        def _handler(_e=None) -> None:
            if focused:
                self._focused_top_bar_buttons.add(button)
            else:
                self._focused_top_bar_buttons.discard(button)

        return _handler

    def _has_focused_top_bar_button(self) -> bool:
        return any(
            not getattr(btn, "disabled", False) for btn in self._focused_top_bar_buttons
        )

    def _reset_exclude_cooldown(self) -> None:
        self._exclude_guard_version += 1
        self._exclude_locked_until = 0.0
        if self._current_item is not None:
            self.exclude_button.disabled = False

    def _arm_exclude_cooldown(self) -> None:
        self._exclude_guard_version += 1
        version = self._exclude_guard_version
        self._exclude_locked_until = time.monotonic() + self.EXCLUDE_COOLDOWN_SECONDS
        page = self._get_page()
        if (
            self._current_item is not None
            and page is not None
            and hasattr(page, "run_task")
        ):
            self.exclude_button.disabled = True
            self.update_if_mounted()
            page.run_task(self._unlock_exclude_after_cooldown, version)

    async def _unlock_exclude_after_cooldown(self, version: int) -> None:
        await asyncio.sleep(self.EXCLUDE_COOLDOWN_SECONDS)
        if version != self._exclude_guard_version:
            return
        self._exclude_locked_until = 0.0
        if self._current_item is not None:
            self.exclude_button.disabled = False
            self.update_if_mounted()

    def _invalidate_tts(self) -> None:
        self._tts_generation += 1
        task = self._active_tts_task
        self._active_tts_task = None
        if task is not None and not task.done():
            task.cancel()
        AppSession.cancel_speech()

    def _load_session(
        self,
        *,
        ignore_daily_cap: bool = False,
        extra_mode: str | None = None,
    ) -> None:
        self._invalidate_tts()
        self._reset_exclude_cooldown()
        self._focused_top_bar_buttons.clear()
        resolved_extra = (extra_mode or "").strip().lower() or None
        if resolved_extra is None and ignore_daily_cap:
            resolved_extra = "all"
        self.extra_mode = resolved_extra
        self.ignore_daily_cap = bool(ignore_daily_cap or self.extra_mode is not None)
        self._study_day = local_review_day()
        self.queue = build_review_queue(
            today=self._study_day,
            file_name=self.file_name,
            ignore_daily_cap=self.ignore_daily_cap,
            extra_mode=self.extra_mode,
        )
        self.initial_count = len(self.queue)
        self.completed_card_ids = set()
        self.rating_counts = {r: 0 for r in ReviewRating}
        self._last_undo = None
        self.undo_button.disabled = True
        self._advance_to_next_card()

    def _advance_to_next_card(self) -> None:
        self._invalidate_tts()
        self.revealed = False
        if not self.queue:
            self._current_item = None
            self._current_prompt_word = ""
            self._render_summary()
            return
        self._current_item = self.queue.pop(0)
        self._current_prompt_word = self._pick_word_prompt(self._current_item)
        self._render_current_card()

    @staticmethod
    def _pick_word_prompt(item: ReviewQueueItem) -> str:
        if item.set_kind != "words":
            return ""
        candidates = [
            getattr(item, col).strip()
            for col, _ in _WORD_FORM_LABELS
            if getattr(item, col).strip()
        ]
        if not candidates:
            return ""
        chosen = rd.choice(candidates)
        if "/" in chosen:
            parts = [p.strip() for p in chosen.split("/") if p.strip()]
            return rd.choice(parts) if parts else chosen
        return chosen

    def _sync_set_chip_theme(self) -> None:
        dark = AppTheme.is_dark_mode()
        accent = ft.Colors.TEAL_300 if dark else ft.Colors.TEAL_700
        self._set_chip_icon.color = accent
        self.set_chip_text.color = ft.Colors.WHITE if dark else ft.Colors.BLUE_GREY_900
        self.set_chip.bgcolor = ft.Colors.with_opacity(0.14 if dark else 0.08, accent)
        self.set_chip.border = ft.Border.all(
            1,
            ft.Colors.with_opacity(0.45 if dark else 0.35, accent),
        )

    @staticmethod
    def _form_badge(label: str) -> ft.Container:
        dark = AppTheme.is_dark_mode()
        border_color = ft.Colors.BLUE_GREY_600 if dark else ft.Colors.BLUE_GREY_300
        bg_color = (
            ft.Colors.with_opacity(0.22, ft.Colors.BLUE_GREY_700)
            if dark
            else ft.Colors.with_opacity(0.08, ft.Colors.BLUE_GREY_500)
        )
        text_color = ft.Colors.WHITE if dark else ft.Colors.BLUE_GREY_900
        return ft.Container(
            content=ft.Text(label, size=12, weight=ft.FontWeight.W_500, color=text_color),
            padding=ft.Padding.symmetric(horizontal=10, vertical=5),
            border_radius=14,
            bgcolor=bg_color,
            border=ft.Border.all(1, border_color),
        )

    @staticmethod
    def _summary_button_style() -> ft.ButtonStyle:
        return ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=12, vertical=10))

    def _render_progress(self) -> None:
        total = max(self.initial_count, 1)
        done = len(self.completed_card_ids)
        if self.initial_count == 0:
            self.progress_label.value = "0\u00A0/\u00A00"
            self.progress_bar.value = 1.0
        else:
            remaining = len(self.queue) + (1 if self._current_item is not None else 0)
            self.progress_label.value = (
                f"{done}\u00A0/\u00A0{self.initial_count} completed · {remaining}\u00A0left"
            )
            self.progress_bar.value = min(done / total, 1.0)

    def _render_current_card(self) -> None:
        item = self._current_item
        if item is None:
            self._render_summary()
            return

        self.set_chip_text.value = item.set_title
        self.set_chip.tooltip = item.set_title
        self._sync_set_chip_theme()
        self.card_container.visible = True
        self.summary_container.visible = False
        self.show_answer_button.visible = not self.revealed
        self.rating_row.visible = self.revealed
        self.exclude_button.disabled = time.monotonic() < self._exclude_locked_until
        self.undo_button.disabled = self._last_undo is None

        self._render_progress()
        if item.set_kind == "definitions":
            self._build_definition_card(item)
        else:
            self._build_word_formation_card(item)

        if self.revealed:
            self._build_rating_buttons(item)

        self.update_if_mounted()

    def _card_status_meta(self, item: ReviewQueueItem) -> tuple[str, str]:
        """Return a subtle ``(label, color)`` badge describing the card's queue status."""
        if item.in_session_requeue:
            return "Retry", _LABEL_COLOR
        if item.is_first_review:
            color = ft.Colors.TEAL_300 if AppTheme.is_dark_mode() else ft.Colors.TEAL_700
            return "New", color
        due = item.srs_state.due_date
        if due is not None and due < self._study_day:
            days_overdue = (self._study_day - due).days
            color = ft.Colors.AMBER_300 if AppTheme.is_dark_mode() else ft.Colors.ORANGE_800
            return f"Overdue · {days_overdue}d", color
        return "Due", _LABEL_COLOR

    def _card_header_control(self, kind_label: str, item: ReviewQueueItem) -> ft.Text:
        status_label, status_color = self._card_status_meta(item)
        self.current_card_status_label = status_label
        return ft.Text(
            spans=[
                ft.TextSpan(f"{kind_label} · ", style=ft.TextStyle(color=_LABEL_COLOR)),
                ft.TextSpan(
                    status_label,
                    style=ft.TextStyle(color=status_color, weight=ft.FontWeight.W_500),
                ),
            ],
            size=12,
            text_align=ft.TextAlign.CENTER,
        )

    def _build_definition_card(self, item: ReviewQueueItem) -> None:
        settings = effective_set_settings(item.set_file_name)
        inner_width = max(0, self._form_width - 32)
        definition_text = (
            ft.Text(
                item.definition,
                size=18,
                text_align=ft.TextAlign.CENTER,
                width=inner_width,
            )
            if (self._form_width < 290 and len(item.definition) > 80)
            else ft.Text(
                item.definition,
                theme_style=ft.TextThemeStyle.TITLE_LARGE,
                text_align=ft.TextAlign.CENTER,
                width=inner_width,
            )
        )
        controls: list[ft.Control] = [
            self._card_header_control("Definition", item),
            definition_text,
        ]

        valid_example = (
            item.example_sentence
            if item.example_sentence and not example_sentence_error(item.example_sentence)
            else ""
        )

        if not self.revealed:
            if valid_example and settings.example_mode == "hint":
                controls.append(self._example_text_control(valid_example, filled=False, width=inner_width))
        else:
            controls.append(ft.Divider(height=16))
            word_size = 22 if (self._form_width < 340 or len(item.word) > 18) else 26
            word_row_controls: list[ft.Control] = [
                ft.Text(
                    item.word,
                    size=word_size,
                    weight=ft.FontWeight.BOLD,
                    color=ft.Colors.TEAL_300 if AppTheme.is_dark_mode() else ft.Colors.TEAL_700,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.IconButton(
                    icon=ft.Icons.VOLUME_UP,
                    tooltip="Pronounce word (Ctrl+S)",
                    on_click=self._make_speak_handler(item.word, settings.language),
                    visual_density=ft.VisualDensity.COMPACT,
                ),
            ]
            controls.append(
                ft.Row(
                    word_row_controls,
                    wrap=True,
                    alignment=ft.MainAxisAlignment.CENTER,
                    run_alignment=ft.MainAxisAlignment.CENTER,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=4,
                    run_spacing=2,
                    width=inner_width,
                )
            )
            if valid_example and settings.example_mode != "off":
                controls.append(self._example_text_control(valid_example, filled=True, width=inner_width))

        self.card_body.controls = controls

    def _build_word_formation_card(self, item: ReviewQueueItem) -> None:
        settings = effective_set_settings(item.set_file_name)
        inner_width = max(0, self._form_width - 32)
        present_forms = [
            (col, label, getattr(item, col).strip())
            for col, label in _WORD_FORM_LABELS
            if getattr(item, col).strip()
        ]

        controls: list[ft.Control] = [
            self._card_header_control("Word formation", item),
            ft.Text(
                self._current_prompt_word or (present_forms[0][2] if present_forms else ""),
                theme_style=ft.TextThemeStyle.TITLE_LARGE,
                weight=ft.FontWeight.BOLD,
                text_align=ft.TextAlign.CENTER,
                width=inner_width,
            ),
        ]

        if not self.revealed:
            controls.append(ft.Text("Recall forms:", size=13, color=_LABEL_COLOR))
            controls.append(
                ft.Row(
                    [self._form_badge(label) for _, label, _ in present_forms],
                    wrap=True,
                    alignment=ft.MainAxisAlignment.CENTER,
                    spacing=6,
                    run_spacing=6,
                    width=inner_width,
                )
            )
        else:
            controls.append(ft.Divider(height=16))
            form_rows: list[ft.Control] = []
            for _, label, value in present_forms:
                display_value = value.replace(" / ", "\u00A0/ ")
                text_col = ft.Column(
                    [
                        ft.Text(label, size=11, color=_LABEL_COLOR),
                        ft.Text(display_value, size=15, weight=ft.FontWeight.W_600),
                    ],
                    spacing=1,
                    tight=True,
                    expand=True,
                )
                row_items: list[ft.Control] = [text_col]
                if settings.speakers_word_formations:
                    row_items.append(
                        ft.IconButton(
                            icon=ft.Icons.VOLUME_UP,
                            icon_size=18,
                            tooltip=f"Pronounce {label.lower()}",
                            on_click=self._make_speak_handler(value, settings.language),
                            visual_density=ft.VisualDensity.COMPACT,
                            padding=4,
                        )
                    )
                form_rows.append(
                    ft.Row(
                        row_items,
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        width=inner_width,
                    )
                )
            controls.extend(form_rows)

        self.card_body.controls = controls

    @staticmethod
    def _example_text_control(example: str, *, filled: bool, width: float) -> ft.Text:
        color = _GAP_COLOR_DARK if AppTheme.is_dark_mode() else _GAP_COLOR_LIGHT
        gap_style = ft.TextStyle(weight=ft.FontWeight.BOLD, color=color)
        spans: list[ft.TextSpan] = []
        for piece in preview_parts(example):
            if piece.is_gap:
                text = display_form(piece.text) if filled else _GAP_PLACEHOLDER
                spans.append(ft.TextSpan(text=text, style=gap_style if filled else None))
            elif piece.text:
                spans.append(ft.TextSpan(text=piece.text))
        return ft.Text(
            spans=spans,
            size=15,
            italic=True,
            text_align=ft.TextAlign.CENTER,
            width=width,
        )

    def _build_rating_buttons(self, item: ReviewQueueItem) -> None:
        previews = preview_intervals(
            item.srs_state,
            self._study_day,
            is_retry=item.in_session_requeue,
            fuzz_seed=review_fuzz_seed(item.card_id, self._study_day),
        )
        specs = (
            (ReviewRating.AGAIN, "Again", ft.Colors.RED_700, "1"),
            (ReviewRating.HARD, "Hard", ft.Colors.ORANGE_800, "2"),
            (ReviewRating.GOOD, "Good", ft.Colors.TEAL_700, "3"),
            (ReviewRating.EASY, "Easy", ft.Colors.GREEN_700, "4"),
        )
        self.rating_buttons.clear()
        buttons: list[ft.Control] = []
        for rating, label, bgcolor, shortcut in specs:
            btn = ft.Button(
                content=ft.Column(
                    [
                        ft.Text(
                            label,
                            size=13,
                            weight=ft.FontWeight.BOLD,
                            color=ft.Colors.WHITE,
                            max_lines=1,
                            no_wrap=True,
                        ),
                        ft.Text(
                            previews[rating],
                            size=11,
                            color=ft.Colors.WHITE_70,
                            max_lines=1,
                            no_wrap=True,
                        ),
                    ],
                    spacing=0,
                    tight=True,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                bgcolor=bgcolor,
                tooltip=f"{label} ({shortcut})",
                expand=True,
                on_click=self._make_grade_handler(rating),
                style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=4, vertical=10)),
            )
            self.rating_buttons[rating] = btn
            buttons.append(btn)
        self.rating_row.controls = buttons

    def _render_summary(self) -> None:
        self.set_chip_text.value = "Daily review"
        self.set_chip.tooltip = "Daily review"
        self._sync_set_chip_theme()
        self.card_container.visible = False
        self.show_answer_button.visible = False
        self.rating_row.visible = False
        self.summary_container.visible = True
        self.exclude_button.disabled = True
        self.undo_button.disabled = self._last_undo is None
        self._render_progress()

        summary = get_review_dashboard_summary(
            today=self._study_day,
            file_name=self.file_name,
        )
        warning_color = ft.Colors.AMBER_300 if AppTheme.is_dark_mode() else ft.Colors.ORANGE_800

        controls: list[ft.Control] = [
            ft.Icon(ft.Icons.CHECK_CIRCLE_OUTLINE, size=56, color=ft.Colors.TEAL),
            ft.Text(
                "Session complete!" if self.initial_count > 0 else "Nothing due right now",
                size=22,
                weight=ft.FontWeight.BOLD,
                text_align=ft.TextAlign.CENTER,
            ),
        ]

        if self.initial_count > 0:
            stats_line = (
                f"Again:\u00A0{self.rating_counts[ReviewRating.AGAIN]} · "
                f"Hard:\u00A0{self.rating_counts[ReviewRating.HARD]} · "
                f"Good:\u00A0{self.rating_counts[ReviewRating.GOOD]} · "
                f"Easy:\u00A0{self.rating_counts[ReviewRating.EASY]}"
            )
            controls.append(
                ft.Text(
                    f"Completed {len(self.completed_card_ids)} cards.",
                    size=15,
                    text_align=ft.TextAlign.CENTER,
                )
            )
            controls.append(
                ft.Text(
                    stats_line,
                    size=13,
                    color=_LABEL_COLOR,
                    text_align=ft.TextAlign.CENTER,
                )
            )

        if (
            summary.total_in_reviews > 0
            or summary.due_tomorrow_total > 0
            or summary.planned_new_tomorrow > 0
        ):
            from learning_app.ui.screens.review_hub_control import (
                format_tomorrow_forecast,
            )

            forecast_msg, over_cap = format_tomorrow_forecast(summary)
            self.tomorrow_forecast_text = ft.Text(
                forecast_msg,
                size=13,
                color=warning_color if over_cap else _LABEL_COLOR,
                text_align=ft.TextAlign.CENTER,
                width=self._form_width,
            )
            controls.append(self.tomorrow_forecast_text)
        else:
            self.tomorrow_forecast_text = None

        self.no_new_cards_hint_text = None
        if (
            summary.total_in_reviews > 0
            and summary.today_queue_count == 0
            and summary.new_known_available == 0
            and summary.upcoming_new_total == 0
        ):
            if summary.unlearned_in_included_sets > 0:
                hint_msg = (
                    "No new cards queued for upcoming reviews — practice a learning set "
                    "to mark more words as Known."
                )
            elif summary.excluded_sets_new_or_unlearned > 0:
                hint_msg = (
                    "No new cards queued in included sets — enable more sets in Daily reviews "
                    "to add more."
                )
            else:
                hint_msg = "All words from your sets are already in daily reviews."
            self.no_new_cards_hint_text = ft.Text(
                hint_msg,
                size=12,
                color=_LABEL_COLOR,
                text_align=ft.TextAlign.CENTER,
                width=self._form_width,
            )
            controls.append(self.no_new_cards_hint_text)

        self.continue_daily_button = None
        self.review_more_due_button = None
        self.review_more_new_button = None
        self.review_more_button = None
        self.extra_new_warning_text = None

        btn_style = self._summary_button_style()
        action_buttons: list[ft.Control] = []
        if summary.today_queue_count > 0:
            self.continue_daily_button = ft.Button(
                content=f"Continue daily review ({summary.today_queue_count}\u00A0left)",
                icon=ft.Icons.PLAY_ARROW,
                on_click=self.on_continue_daily_click,
                width=self._form_width,
                style=btn_style,
            )
            action_buttons.append(self.continue_daily_button)
        else:
            if summary.extra_due_available > 0:
                due_batch = min(
                    summary.extra_due_available,
                    extra_due_batch_size(summary.daily_review_limit),
                )
                noun = "card" if due_batch == 1 else "cards"
                due_label = (
                    f"Review {due_batch} more due ({summary.extra_due_available}\u00A0left)"
                    if summary.extra_due_available > due_batch
                    else f"Review {due_batch} more due {noun}"
                )
                self.review_more_due_button = ft.Button(
                    content=due_label,
                    icon=ft.Icons.PLAY_ARROW,
                    on_click=self.on_review_more_due_click,
                    width=self._form_width,
                    style=btn_style,
                )
                self.review_more_button = self.review_more_due_button
                action_buttons.append(self.review_more_due_button)

            if summary.extra_new_available > 0:
                new_batch = min(
                    summary.extra_new_available,
                    extra_new_batch_size(summary.daily_new_limit),
                )
                noun = "card" if new_batch == 1 else "cards"
                button_cls = (
                    ft.OutlinedButton
                    if self.review_more_due_button is not None
                    else ft.Button
                )
                new_label = (
                    f"Add {new_batch} more new {noun} ({summary.extra_new_available})"
                    if summary.extra_new_available > new_batch
                    else f"Add {new_batch} more new {noun}"
                )
                self.review_more_new_button = button_cls(
                    content=new_label,
                    icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                    on_click=self.on_review_more_new_click,
                    width=self._form_width,
                    style=btn_style,
                )
                if self.review_more_button is None:
                    self.review_more_button = self.review_more_new_button
                action_buttons.append(self.review_more_new_button)
                if summary.due_tomorrow_total + new_batch > summary.daily_review_limit:
                    self.extra_new_warning_text = ft.Text(
                        f"Adding new cards will push tomorrow's queue above your "
                        f"{summary.daily_review_limit}-card daily limit.",
                        size=12,
                        color=warning_color,
                        text_align=ft.TextAlign.CENTER,
                        width=self._form_width,
                    )
                    action_buttons.append(self.extra_new_warning_text)

        self.done_button = ft.OutlinedButton(
            content="Done",
            on_click=self.on_back_click,
            width=self._form_width,
            style=btn_style,
        )
        action_buttons.append(self.done_button)
        controls.extend(action_buttons)
        self.summary_container.controls = controls
        self.update_if_mounted()

    def on_show_answer_click(self, e=None) -> None:
        if self._current_item is None or self.revealed:
            return
        self._reset_exclude_cooldown()
        self.revealed = True
        self._render_current_card()
        item = self._current_item
        if item.set_kind == "definitions":
            settings = effective_set_settings(item.set_file_name)
            if settings.auto_speak and item.word.strip():
                self._start_speak(item.word, settings.language, False)

    def _make_grade_handler(self, rating: ReviewRating):
        def _handler(_e=None):
            self.grade_current_card(rating)
        return _handler

    def grade_current_card(self, rating: ReviewRating) -> None:
        item = self._current_item
        if item is None or not self.revealed:
            return
        self._reset_exclude_cooldown()

        previous_queue = list(self.queue)
        previous_completed = set(self.completed_card_ids)
        previous_initial_count = self.initial_count
        prompt_word = self._current_prompt_word

        expected_transition = schedule_next(
            item.srs_state,
            rating,
            self._study_day,
            is_retry=item.in_session_requeue,
            fuzz_seed=review_fuzz_seed(item.card_id, self._study_day),
        )
        result = record_review_grade(
            item.card_id,
            rating,
            today=self._study_day,
            is_new_enrollment=item.is_new_enrollment,
            is_retry=item.in_session_requeue,
        )
        if result is None:
            self._skip_deleted_card(item)
            return
        token, next_state, requeue = result
        self.rating_counts[rating] += 1

        if requeue:
            updated_item = replace(
                item,
                srs_state=next_state,
                is_new_enrollment=False,
                has_existing_review=True,
                is_first_review=False,
                in_session_requeue=True,
            )
            offset = (
                expected_transition.requeue_offset
                if expected_transition.requeue_offset is not None
                else AGAIN_REQUEUE_OFFSET
            )
            insert_at = min(len(self.queue), offset)
            self.queue.insert(insert_at, updated_item)
        else:
            self.completed_card_ids.add(item.card_id)

        self._last_undo = _SessionUndoState(
            item=item,
            prompt_word=prompt_word,
            previous_queue=previous_queue,
            previous_completed=previous_completed,
            previous_initial_count=previous_initial_count,
            grade_token=token,
            rating=rating,
        )
        self._advance_to_next_card()

    def _skip_deleted_card(self, item: ReviewQueueItem) -> None:
        self.queue = [queued for queued in self.queue if queued.card_id != item.card_id]
        if item.card_id not in self.completed_card_ids:
            self.initial_count = max(0, self.initial_count - 1)
        self._advance_to_next_card()

    def on_exclude_click(self, e=None) -> None:
        if time.monotonic() < self._exclude_locked_until:
            return
        item = self._current_item
        if item is None:
            return

        previous_queue = list(self.queue)
        previous_completed = set(self.completed_card_ids)
        previous_initial_count = self.initial_count
        prompt_word = self._current_prompt_word

        exclude_token = exclude_card_from_review(item.card_id, today=self._study_day)
        if exclude_token is None:
            self._skip_deleted_card(item)
            return

        self.queue = [queued for queued in self.queue if queued.card_id != item.card_id]
        if item.card_id not in self.completed_card_ids:
            self.initial_count = max(0, self.initial_count - 1)

        self._last_undo = _SessionUndoState(
            item=item,
            prompt_word=prompt_word,
            previous_queue=previous_queue,
            previous_completed=previous_completed,
            previous_initial_count=previous_initial_count,
            exclude_token=exclude_token,
        )
        self._show_snack("Card removed from daily reviews.")
        self._advance_to_next_card()
        if self._current_item is not None:
            self._arm_exclude_cooldown()

    def on_undo_click(self, e=None) -> None:
        if self._last_undo is None:
            return
        self._invalidate_tts()
        self._reset_exclude_cooldown()
        snap = self._last_undo
        self._last_undo = None
        if snap.grade_token is not None:
            undo_review_grade(snap.grade_token)
            if snap.rating is not None:
                self.rating_counts[snap.rating] = max(0, self.rating_counts[snap.rating] - 1)
        elif snap.exclude_token is not None:
            undo_card_review_exclusion(snap.exclude_token)
        self.initial_count = snap.previous_initial_count
        self.queue = list(snap.previous_queue)
        self.completed_card_ids = set(snap.previous_completed)
        self._current_item = snap.item
        self._current_prompt_word = snap.prompt_word
        self.revealed = False
        self._render_current_card()

    def on_continue_daily_click(self, e=None) -> None:
        self._load_session(ignore_daily_cap=False, extra_mode=None)

    def on_review_more_due_click(self, e=None) -> None:
        self._load_session(ignore_daily_cap=True, extra_mode="due")

    def on_review_more_new_click(self, e=None) -> None:
        self._load_session(ignore_daily_cap=True, extra_mode="new")

    def on_review_more_click(self, e=None) -> None:
        self._load_session(ignore_daily_cap=True, extra_mode="all")

    def on_back_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            go_back(page)

    def _start_speak(self, text: str, language: str, notify_errors: bool) -> None:
        cleaned = (text or "").strip()
        if not cleaned:
            return
        self._tts_generation += 1
        expected_gen = self._tts_generation
        prev = self._active_tts_task
        if prev is not None and not prev.done():
            prev.cancel()
        page = self._get_page()
        if page is not None and hasattr(page, "run_task"):
            task = page.run_task(
                self._speak_text, cleaned, language, notify_errors, expected_gen
            )
            if isinstance(task, asyncio.Task):
                self._active_tts_task = task

    def _make_speak_handler(self, text: str, language: str):
        async def _handler(_e=None):
            self._tts_generation += 1
            expected_gen = self._tts_generation
            prev = self._active_tts_task
            if prev is not None and not prev.done():
                prev.cancel()
            current_task = asyncio.current_task()
            if current_task is not None:
                self._active_tts_task = current_task
            await self._speak_text(text, language, True, expected_gen)
        return _handler

    async def _speak_text(
        self,
        text: str,
        language: str,
        notify_errors: bool,
        expected_gen: int | None = None,
    ) -> None:
        cleaned = (text or "").strip()
        if not cleaned:
            return
        if expected_gen is None:
            self._tts_generation += 1
            expected_gen = self._tts_generation
        if expected_gen != self._tts_generation:
            return
        try:
            await AppSession.speak(cleaned, language)
        except asyncio.CancelledError:
            return
        except TtsNetworkError:
            if notify_errors and expected_gen == self._tts_generation:
                self._show_snack("Could not play pronunciation. Check your internet connection.")
        except TtsError:
            if notify_errors and expected_gen == self._tts_generation:
                self._show_snack("Could not play pronunciation.")
        finally:
            if self._active_tts_task is asyncio.current_task():
                self._active_tts_task = None

    def _show_snack(self, message: str) -> None:
        page = self._get_page()
        if page is not None:
            page.show_dialog(ft.SnackBar(content=ft.Text(message)))

    @staticmethod
    def _set_chip_text_max_width(form_width: float) -> float:
        # 40px per top-bar button (3 buttons + optional 40px left balance spacer),
        # plus 8px outer horizontal slot padding, 20px pill padding, 15px icon, 6px gap.
        side_buttons_width = 160 if form_width >= 420 else 120
        return max(48.0, form_width - side_buttons_width - 8 - 20 - 15 - 6)

    @staticmethod
    def _stage_balance_bottom(viewport_height: float) -> float:
        if viewport_height < _SHORT_SCREEN_HEIGHT_THRESHOLD:
            return _SHORT_SCREEN_BALANCE_HEIGHT
        return _HEADER_BALANCE_HEIGHT

    def apply_layout(self, metrics: LayoutMetrics | None = None) -> None:
        metrics = self.resolve_layout_metrics(metrics)
        width_changed = abs(metrics.form_width - self._form_width) >= 0.5
        self._form_width = metrics.form_width
        is_short = metrics.viewport_height < _SHORT_SCREEN_HEIGHT_THRESHOLD
        card_pad = 12 if is_short else 16
        inner_width = max(0, metrics.form_width - 2 * card_pad)
        self.spacing = 8 if is_short else 14
        self.top_bar.width = metrics.form_width
        self.top_bar_balance_spacer.visible = metrics.form_width >= 420
        self.set_chip_text.max_width = self._set_chip_text_max_width(metrics.form_width)
        self.progress_bar.width = metrics.form_width
        self.centered_stage.width = metrics.form_width
        self.stage_column.width = metrics.form_width
        self.stage_balance.width = metrics.form_width
        self.stage_balance.padding = ft.Padding.only(
            bottom=self._stage_balance_bottom(metrics.viewport_height)
        )
        self.card_stage.width = metrics.form_width
        self.card_stage.spacing = 10 if is_short else 14
        self.card_container.width = metrics.form_width
        self.card_container.padding = card_pad
        self.card_container.min_height = metrics.viewport_height * REVIEW_CARD_MIN_HEIGHT_RATIO
        self.card_body.width = inner_width
        self.card_body.spacing = 8 if is_short else 12
        self.show_answer_button.width = metrics.form_width
        self.rating_row.width = metrics.form_width
        self.summary_container.width = metrics.form_width
        if width_changed and self._current_item is not None:
            if self._current_item.set_kind == "definitions":
                self._build_definition_card(self._current_item)
            else:
                self._build_word_formation_card(self._current_item)
        for ctrl in (
            self.tomorrow_forecast_text,
            self.no_new_cards_hint_text,
            self.extra_new_warning_text,
            self.continue_daily_button,
            self.review_more_due_button,
            self.review_more_new_button,
            self.done_button,
        ):
            if ctrl is not None:
                ctrl.width = metrics.form_width
        self.update_if_mounted()

    def did_mount(self):
        super().did_mount()
        if not self._shortcuts_registered:
            page = self._get_page()
            push_ctrl_b_action(page, self._on_ctrl_b, owner=self)
            push_ctrl_enter_action(page, self._on_ctrl_enter, owner=self)
            push_ctrl_s_action(page, self._on_ctrl_s, owner=self)
            push_ctrl_z_action(page, self._on_ctrl_z, owner=self)
            push_key_action(page, self._on_key_event, owner=self)
            self._shortcuts_registered = True

    def will_unmount(self):
        self._invalidate_tts()
        self._exclude_guard_version += 1
        self._exclude_locked_until = 0.0
        self._focused_top_bar_buttons.clear()
        if self._shortcuts_registered:
            page = self._get_page()
            pop_ctrl_b_action(page, self._on_ctrl_b)
            pop_ctrl_enter_action(page, self._on_ctrl_enter)
            pop_ctrl_s_action(page, self._on_ctrl_s)
            pop_ctrl_z_action(page, self._on_ctrl_z)
            pop_key_action(page, self._on_key_event)
            self._shortcuts_registered = False

    def _on_ctrl_b(self, e):
        if not self._is_in_active_view(e):
            return
        self.on_back_click(e)

    def _on_ctrl_z(self, e):
        if not self._is_in_active_view(e):
            return
        self.on_undo_click(e)

    def _on_ctrl_enter(self, e):
        if not self._is_in_active_view(e):
            return
        if self._current_item is not None and not self.revealed:
            self.on_show_answer_click(e)

    def _on_ctrl_s(self, e):
        if not self._is_in_active_view(e):
            return
        item = self._current_item
        if item is None or not self.revealed or item.set_kind != "definitions":
            return
        settings = effective_set_settings(item.set_file_name)
        self._start_speak(item.word, settings.language, True)

    def _on_key_event(self, e: ft.KeyboardEvent):
        if not self._is_in_active_view(e):
            return
        if (
            getattr(e, "ctrl", False)
            or getattr(e, "meta", False)
            or getattr(e, "alt", False)
            or getattr(e, "shift", False)
        ):
            return
        raw_key = getattr(e, "key", None) or ""
        key = raw_key.strip()
        if self._current_item is None:
            return
        if not self.revealed:
            if raw_key == " " or key in {"Space", "Spacebar"}:
                if self._has_focused_top_bar_button():
                    return
                self.on_show_answer_click(e)
            return
        key_map = {
            "1": ReviewRating.AGAIN,
            "2": ReviewRating.HARD,
            "3": ReviewRating.GOOD,
            "4": ReviewRating.EASY,
        }
        rating = key_map.get(key)
        if rating is not None:
            self.grade_current_card(rating)
