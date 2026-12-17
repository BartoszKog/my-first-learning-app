"""Focused Deep screen for an Anki-style daily SRS flashcard review session."""

from __future__ import annotations

import random as rd
from dataclasses import dataclass, replace

import flet as ft

from learning_app.data.example_sentence import (
    display_form,
    example_sentence_error,
    preview_parts,
)
from learning_app.data.review_service import (
    ReviewQueueItem,
    ReviewUndoToken,
    build_review_queue,
    get_review_dashboard_summary,
    record_review_grade,
    undo_review_grade,
)
from learning_app.data.set_settings import effective_set_settings
from learning_app.data.srs import (
    ReviewRating,
    local_review_day,
    preview_intervals,
)
from learning_app.tts import TtsError, TtsNetworkError
from learning_app.ui.app_session import AppSession
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.keyboard_shortcuts import (
    pop_ctrl_b_action,
    pop_ctrl_enter_action,
    pop_ctrl_s_action,
    pop_key_action,
    push_ctrl_b_action,
    push_ctrl_enter_action,
    push_ctrl_s_action,
    push_key_action,
)
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.layout_tokens import REVIEW_CARD_MIN_HEIGHT_RATIO
from learning_app.ui.navigation import go_back
from learning_app.ui.routable_screen import RoutableScreenMixin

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

_REQUEUE_OFFSET = 3

# Matches the height of top_bar + progress_label + progress_bar + 3x14px spacing so
# the card + action/rating block centers relative to the full available screen height
# instead of only the area below the progress bar. Placed inside the scrollable stage
# so tall cards on short screens clamp below the progress bar without losing bottom
# viewport space or overlapping the header.
_HEADER_BALANCE_HEIGHT = 105


@dataclass
class _SessionUndoState:
    token: ReviewUndoToken
    item: ReviewQueueItem
    prompt_word: str
    rating: ReviewRating
    previous_queue: list[ReviewQueueItem]
    previous_completed: set[str]


class ReviewSessionControl(RoutableScreenMixin, ft.Column):
    """Run an active daily SRS review session over definitions and word-formation cards."""

    def __init__(
        self,
        page=None,
        width: float = 340,
        *,
        file_name: str | None = None,
        ignore_daily_cap: bool = False,
    ):
        super().__init__()
        self._app_page = page
        self._form_width = width
        self.file_name = file_name
        self.ignore_daily_cap = bool(ignore_daily_cap)
        self._study_day = local_review_day()

        self.expand = True
        self.alignment = ft.MainAxisAlignment.START
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.spacing = 14

        self._shortcuts_registered = False
        self.queue: list[ReviewQueueItem] = []
        self.initial_count: int = 0
        self.completed_card_ids: set[str] = set()
        self.rating_counts: dict[ReviewRating, int] = {r: 0 for r in ReviewRating}
        self.revealed: bool = False
        self._current_item: ReviewQueueItem | None = None
        self._current_prompt_word: str = ""
        self._last_undo: _SessionUndoState | None = None

        self.back_button = ft.IconButton(
            icon=ft.Icons.ARROW_BACK,
            tooltip="Back (Ctrl+B)",
            on_click=self.on_back_click,
        )
        self.set_chip_text = ft.Text("Daily review", size=12)
        self.set_chip = ft.Chip(
            label=self.set_chip_text,
            leading=ft.Icon(ft.Icons.STYLE, size=16),
            show_checkmark=False,
        )
        self.undo_button = ft.IconButton(
            icon=ft.Icons.UNDO,
            tooltip="Undo last grade",
            disabled=True,
            on_click=self.on_undo_click,
        )
        self.top_bar = ft.Row(
            [
                self.back_button,
                ft.Container(content=self.set_chip, expand=True, alignment=ft.Alignment.CENTER),
                self.undo_button,
            ],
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
        )

        self.rating_buttons: dict[ReviewRating, ft.Button] = {}
        self.rating_row = ft.Row(
            controls=[],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            spacing=8,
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
            padding=ft.Padding.only(bottom=_HEADER_BALANCE_HEIGHT),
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

        self._load_session(ignore_daily_cap=self.ignore_daily_cap)

    def _get_page(self):
        if control_is_on_page(self):
            return self.page
        return self._app_page or AppSession.get_page()

    def _load_session(self, *, ignore_daily_cap: bool) -> None:
        self.ignore_daily_cap = ignore_daily_cap
        self._study_day = local_review_day()
        self.queue = build_review_queue(
            today=self._study_day,
            file_name=self.file_name,
            ignore_daily_cap=ignore_daily_cap,
        )
        self.initial_count = len(self.queue)
        self.completed_card_ids = set()
        self.rating_counts = {r: 0 for r in ReviewRating}
        self._last_undo = None
        self.undo_button.disabled = True
        self._advance_to_next_card()

    def _advance_to_next_card(self) -> None:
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

    def _render_progress(self) -> None:
        total = max(self.initial_count, 1)
        done = len(self.completed_card_ids)
        if self.initial_count == 0:
            self.progress_label.value = "0 / 0"
            self.progress_bar.value = 1.0
        else:
            remaining = len(self.queue) + (1 if self._current_item is not None else 0)
            self.progress_label.value = f"{done} / {self.initial_count} completed · {remaining} left"
            self.progress_bar.value = min(done / total, 1.0)

    def _render_current_card(self) -> None:
        item = self._current_item
        if item is None:
            self._render_summary()
            return

        self.set_chip_text.value = item.set_title
        self.card_container.visible = True
        self.summary_container.visible = False
        self.show_answer_button.visible = not self.revealed
        self.rating_row.visible = self.revealed
        self.undo_button.disabled = self._last_undo is None

        self._render_progress()
        if item.set_kind == "definitions":
            self._build_definition_card(item)
        else:
            self._build_word_formation_card(item)

        if self.revealed:
            self._build_rating_buttons(item)

        self.update_if_mounted()

    def _build_definition_card(self, item: ReviewQueueItem) -> None:
        settings = effective_set_settings(item.set_file_name)
        inner_width = max(0, self._form_width - 32)
        controls: list[ft.Control] = [
            ft.Text("Definition", size=12, color=_LABEL_COLOR),
            ft.Text(
                item.definition,
                theme_style=ft.TextThemeStyle.TITLE_LARGE,
                text_align=ft.TextAlign.CENTER,
                width=inner_width,
            ),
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
            word_row_controls: list[ft.Control] = [
                ft.Text(
                    item.word,
                    size=26,
                    weight=ft.FontWeight.BOLD,
                    color=ft.Colors.TEAL_300 if AppTheme.is_dark_mode() else ft.Colors.TEAL_700,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.IconButton(
                    icon=ft.Icons.VOLUME_UP,
                    tooltip="Pronounce word (Ctrl+S)",
                    on_click=self._make_speak_handler(item.word, settings.language),
                ),
            ]
            controls.append(
                ft.Row(
                    word_row_controls,
                    alignment=ft.MainAxisAlignment.CENTER,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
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
            ft.Text("Word formation", size=12, color=_LABEL_COLOR),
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
                    [
                        ft.Chip(label=ft.Text(label, size=12), show_checkmark=False)
                        for _, label, _ in present_forms
                    ],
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
                row_items: list[ft.Control] = [
                    ft.Text(f"{label}:", size=13, color=_LABEL_COLOR, width=105),
                    ft.Text(value, size=15, weight=ft.FontWeight.W_600, expand=True),
                ]
                if settings.speakers_word_formations:
                    row_items.append(
                        ft.IconButton(
                            icon=ft.Icons.VOLUME_UP,
                            icon_size=18,
                            tooltip=f"Pronounce {label.lower()}",
                            on_click=self._make_speak_handler(value, settings.language),
                        )
                    )
                form_rows.append(
                    ft.Row(
                        row_items,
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
        previews = preview_intervals(item.srs_state, self._study_day)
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
                        ft.Text(label, size=13, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                        ft.Text(previews[rating], size=11, color=ft.Colors.WHITE_70),
                    ],
                    spacing=0,
                    tight=True,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                bgcolor=bgcolor,
                tooltip=f"{label} ({shortcut})",
                expand=True,
                on_click=self._make_grade_handler(rating),
                style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=6, vertical=10)),
            )
            self.rating_buttons[rating] = btn
            buttons.append(btn)
        self.rating_row.controls = buttons

    def _render_summary(self) -> None:
        self.set_chip_text.value = "Daily review"
        self.card_container.visible = False
        self.show_answer_button.visible = False
        self.rating_row.visible = False
        self.summary_container.visible = True
        self.undo_button.disabled = self._last_undo is None
        self._render_progress()

        summary = get_review_dashboard_summary(
            today=self._study_day,
            file_name=self.file_name,
        )
        more_available = summary.today_queue_count + summary.extra_available_count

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
                f"Again: {self.rating_counts[ReviewRating.AGAIN]}  ·  "
                f"Hard: {self.rating_counts[ReviewRating.HARD]}  ·  "
                f"Good: {self.rating_counts[ReviewRating.GOOD]}  ·  "
                f"Easy: {self.rating_counts[ReviewRating.EASY]}"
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

        action_buttons: list[ft.Control] = []
        if more_available > 0:
            self.review_more_button = ft.Button(
                content=f"Review more ({more_available} available)",
                icon=ft.Icons.PLAY_ARROW,
                on_click=self.on_review_more_click,
                width=self._form_width,
            )
            action_buttons.append(self.review_more_button)
        else:
            self.review_more_button = None

        self.done_button = ft.OutlinedButton(
            content="Done",
            on_click=self.on_back_click,
            width=self._form_width,
        )
        action_buttons.append(self.done_button)
        controls.extend(action_buttons)
        self.summary_container.controls = controls
        self.update_if_mounted()

    def on_show_answer_click(self, e=None) -> None:
        if self._current_item is None or self.revealed:
            return
        self.revealed = True
        self._render_current_card()
        item = self._current_item
        if item.set_kind == "definitions":
            settings = effective_set_settings(item.set_file_name)
            if settings.auto_speak and item.word.strip():
                page = self._get_page()
                if page is not None and hasattr(page, "run_task"):
                    page.run_task(self._speak_text, item.word, settings.language, False)

    def _make_grade_handler(self, rating: ReviewRating):
        def _handler(_e=None):
            self.grade_current_card(rating)
        return _handler

    def grade_current_card(self, rating: ReviewRating) -> None:
        item = self._current_item
        if item is None or not self.revealed:
            return

        previous_queue = list(self.queue)
        previous_completed = set(self.completed_card_ids)
        prompt_word = self._current_prompt_word

        token, next_state, requeue = record_review_grade(
            item.card_id,
            rating,
            today=self._study_day,
            is_new_enrollment=item.is_new_enrollment,
        )
        self.rating_counts[rating] += 1

        if requeue:
            updated_item = replace(
                item,
                srs_state=next_state,
                is_new_enrollment=False,
                has_existing_review=True,
            )
            insert_at = min(len(self.queue), _REQUEUE_OFFSET)
            self.queue.insert(insert_at, updated_item)
        else:
            self.completed_card_ids.add(item.card_id)

        self._last_undo = _SessionUndoState(
            token=token,
            item=item,
            prompt_word=prompt_word,
            rating=rating,
            previous_queue=previous_queue,
            previous_completed=previous_completed,
        )
        self._advance_to_next_card()

    def on_undo_click(self, e=None) -> None:
        if self._last_undo is None:
            return
        snap = self._last_undo
        self._last_undo = None
        undo_review_grade(snap.token)
        self.rating_counts[snap.rating] = max(0, self.rating_counts[snap.rating] - 1)
        self.queue = list(snap.previous_queue)
        self.completed_card_ids = set(snap.previous_completed)
        self._current_item = snap.item
        self._current_prompt_word = snap.prompt_word
        self.revealed = False
        self._render_current_card()

    def on_review_more_click(self, e=None) -> None:
        self._load_session(ignore_daily_cap=True)

    def on_back_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            go_back(page)

    def _make_speak_handler(self, text: str, language: str):
        async def _handler(_e=None):
            await self._speak_text(text, language, True)
        return _handler

    async def _speak_text(self, text: str, language: str, notify_errors: bool) -> None:
        cleaned = (text or "").strip()
        if not cleaned:
            return
        try:
            await AppSession.speak(cleaned, language)
        except TtsNetworkError:
            if notify_errors:
                self._show_snack("Could not play pronunciation. Check your internet connection.")
        except TtsError:
            if notify_errors:
                self._show_snack("Could not play pronunciation.")

    def _show_snack(self, message: str) -> None:
        page = self._get_page()
        if page is not None:
            page.show_dialog(ft.SnackBar(content=ft.Text(message)))

    def apply_layout(self, metrics: LayoutMetrics | None = None) -> None:
        metrics = self.resolve_layout_metrics(metrics)
        self._form_width = metrics.form_width
        inner_width = max(0, metrics.form_width - 32)
        self.top_bar.width = metrics.form_width
        self.progress_bar.width = metrics.form_width
        self.centered_stage.width = metrics.form_width
        self.stage_column.width = metrics.form_width
        self.stage_balance.width = metrics.form_width
        self.card_stage.width = metrics.form_width
        self.card_container.width = metrics.form_width
        self.card_container.min_height = metrics.viewport_height * REVIEW_CARD_MIN_HEIGHT_RATIO
        self.card_body.width = inner_width
        self.show_answer_button.width = metrics.form_width
        self.rating_row.width = metrics.form_width
        self.summary_container.width = metrics.form_width
        self.update_if_mounted()

    def did_mount(self):
        super().did_mount()
        if not self._shortcuts_registered:
            page = self._get_page()
            push_ctrl_b_action(page, self._on_ctrl_b)
            push_ctrl_enter_action(page, self._on_ctrl_enter)
            push_ctrl_s_action(page, self._on_ctrl_s)
            push_key_action(page, self._on_key_event)
            self._shortcuts_registered = True

    def will_unmount(self):
        if self._shortcuts_registered:
            page = self._get_page()
            pop_ctrl_b_action(page, self._on_ctrl_b)
            pop_ctrl_enter_action(page, self._on_ctrl_enter)
            pop_ctrl_s_action(page, self._on_ctrl_s)
            pop_key_action(page, self._on_key_event)
            self._shortcuts_registered = False

    def _on_ctrl_b(self, e):
        self.on_back_click(e)

    def _on_ctrl_enter(self, e):
        if self._current_item is not None and not self.revealed:
            self.on_show_answer_click(e)

    def _on_ctrl_s(self, e):
        item = self._current_item
        if item is None or not self.revealed or item.set_kind != "definitions":
            return
        settings = effective_set_settings(item.set_file_name)
        page = self._get_page()
        if page is not None and hasattr(page, "run_task"):
            page.run_task(self._speak_text, item.word, settings.language, True)

    def _on_key_event(self, e: ft.KeyboardEvent):
        if getattr(e, "ctrl", False) or getattr(e, "meta", False) or getattr(e, "alt", False):
            return
        raw_key = getattr(e, "key", None) or ""
        key = raw_key.strip()
        if self._current_item is None:
            return
        if not self.revealed:
            if raw_key == " " or key in {"Space", "Spacebar"}:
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
