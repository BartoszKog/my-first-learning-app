"""Dedicated Deep screen (/review/cards) to search, filter, and exclude flashcards."""

from __future__ import annotations

import asyncio

import flet as ft

from learning_app.data.review_service import (
    ManagedReviewCard,
    list_review_cards,
    set_card_review_excluded,
)
from learning_app.ui.app_session import AppSession
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.keyboard_shortcuts import pop_ctrl_b_action, push_ctrl_b_action
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.navigation import go_back
from learning_app.ui.routable_screen import RoutableScreenMixin

_MUTED_COLOR = ft.Colors.BLUE_GREY_400


class ReviewCardsControl(RoutableScreenMixin, ft.Column):
    """Search, filter, and remove or restore individual flashcards in daily reviews."""

    PAGE_SIZE: int = 50
    SEARCH_DEBOUNCE_SECONDS: float = 0.15

    def __init__(self, page=None, width: float = 340, *, page_size: int = PAGE_SIZE):
        super().__init__()
        self._app_page = page
        self._form_width = width
        self._ctrl_b_registered = False
        self.active_filter: str = "active"
        self.hide_excluded_sets: bool = True
        self.search_query: str = ""
        self.page_size: int = max(1, int(page_size))
        self._visible_limit: int = self.page_size
        self._tab_cards: list[ManagedReviewCard] = []
        self._filtered_cards: list[ManagedReviewCard] = []
        self._rendered_count: int = 0
        self._search_version: int = 0
        self._search_pending: bool = False
        self.show_more_button: ft.OutlinedButton | None = None

        self.expand = True
        self.alignment = ft.MainAxisAlignment.START
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.spacing = 10

        self.back_button = ft.IconButton(
            icon=ft.Icons.ARROW_BACK,
            tooltip="Back (Ctrl+B)",
            on_click=self.on_back_click,
        )
        self.heading = ft.Text(
            "Flashcards in reviews",
            size=18,
            weight=ft.FontWeight.BOLD,
        )
        self.subtitle = ft.Text("", size=13, color=_MUTED_COLOR)
        self.top_bar = ft.Row(
            [
                self.back_button,
                ft.Column(
                    [self.heading, self.subtitle],
                    spacing=0,
                    expand=True,
                ),
            ],
            width=width,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        self.search_field = ft.TextField(
            hint_text="Search flashcards or sets...",
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            on_change=self.on_search_change,
            width=width,
        )

        self.filter_chips: dict[str, ft.Chip] = {}
        for key, label in (
            ("active", "In reviews"),
            ("due", "Due today"),
            ("excluded", "Removed"),
        ):
            self.filter_chips[key] = ft.Chip(
                label=ft.Text(label, size=12),
                selected=(key == self.active_filter),
                on_select=self._make_filter_handler(key),
                padding=ft.Padding.symmetric(horizontal=4, vertical=0),
                label_padding=ft.Padding.symmetric(horizontal=2, vertical=0),
                visual_density=ft.VisualDensity.COMPACT,
            )
        self.filter_row = ft.Row(
            controls=list(self.filter_chips.values()),
            wrap=True,
            spacing=6,
            run_spacing=6,
            width=width,
        )

        self.hide_excluded_sets_label = ft.Text(
            "Hide excluded sets",
            size=12,
            color=_MUTED_COLOR,
            expand=True,
        )
        self.hide_excluded_sets_switch = ft.Switch(
            value=self.hide_excluded_sets,
            on_change=self.on_hide_excluded_sets_change,
            scale=0.82,
        )
        self.excluded_sets_row = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(
                        ft.Icons.FOLDER_OFF_OUTLINED,
                        size=15,
                        color=_MUTED_COLOR,
                    ),
                    self.hide_excluded_sets_label,
                    self.hide_excluded_sets_switch,
                ],
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            width=width,
            padding=ft.Padding.symmetric(horizontal=4, vertical=0),
            on_click=self.on_excluded_sets_row_click,
        )

        self.cards_list_view = ft.ListView(
            expand=True,
            spacing=8,
            padding=ft.Padding.only(bottom=24),
        )
        self.list_container = ft.Container(
            content=self.cards_list_view,
            width=width,
            expand=True,
        )

        self.controls = [
            self.top_bar,
            self.search_field,
            self.filter_row,
            self.excluded_sets_row,
            self.list_container,
        ]

        self.refresh_content()

    def _get_page(self):
        if control_is_on_page(self):
            return self.page
        return self._app_page or AppSession.get_page()

    def refresh_content(self) -> None:
        for key, chip in self.filter_chips.items():
            chip.selected = key == self.active_filter

        self._tab_cards = list_review_cards(status=self.active_filter)
        self._apply_search_and_render()

    @staticmethod
    def _matches_search(card: ManagedReviewCard, needle: str) -> bool:
        haystack = f"{card.primary_text} {card.secondary_text} {card.set_title}".lower()
        return needle in haystack

    def _visible_pool(self) -> list[ManagedReviewCard]:
        if self.hide_excluded_sets:
            return [card for card in self._tab_cards if card.set_included]
        return list(self._tab_cards)

    def _excluded_set_card_count(self) -> int:
        return sum(1 for card in self._tab_cards if not card.set_included)

    def _update_excluded_sets_toggle(self) -> None:
        self.hide_excluded_sets_switch.value = self.hide_excluded_sets
        self.excluded_sets_row.visible = self.active_filter != "due"
        excluded_count = self._excluded_set_card_count()
        if excluded_count > 0:
            self.hide_excluded_sets_label.value = (
                f"Hide excluded sets ({excluded_count})"
            )
        else:
            self.hide_excluded_sets_label.value = "Hide excluded sets"

    def on_hide_excluded_sets_change(self, e) -> None:
        self.hide_excluded_sets = bool(e.control.value)
        self._apply_search_and_render()

    def on_excluded_sets_row_click(self, _e=None) -> None:
        self.hide_excluded_sets = not self.hide_excluded_sets
        self.hide_excluded_sets_switch.value = self.hide_excluded_sets
        self._apply_search_and_render()

    def _apply_search_and_render(self) -> None:
        self._search_version += 1
        self._search_pending = False
        needle = self.search_query.strip().lower()
        pool = self._visible_pool()
        if needle:
            self._filtered_cards = [
                card for card in pool if self._matches_search(card, needle)
            ]
        else:
            self._filtered_cards = pool

        self._visible_limit = self.page_size
        self._update_excluded_sets_toggle()
        self._update_subtitle()
        self._rebuild_visible_list()
        self.update_if_mounted()

    def _update_subtitle(self) -> None:
        total = len(self._visible_pool())
        matched = len(self._filtered_cards)
        if self.search_query.strip():
            self.subtitle.value = f"{matched} of {total} matching"
        else:
            noun = "flashcard" if total == 1 else "flashcards"
            self.subtitle.value = f"{total} {noun}"

    def _empty_message(self) -> str:
        pool = self._visible_pool()
        if self.search_query.strip() and pool:
            return "No matching flashcards."
        if (
            self.hide_excluded_sets
            and not pool
            and self._excluded_set_card_count() > 0
        ):
            return "All flashcards in this view belong to excluded sets."
        return {
            "active": "No flashcards in reviews yet.",
            "due": "No flashcards due today.",
            "excluded": "No manually removed flashcards.",
        }.get(self.active_filter, "No flashcards found.")

    def _rebuild_visible_list(self) -> None:
        if not self._filtered_cards:
            self._rendered_count = 0
            self.show_more_button = None
            self.cards_list_view.controls = [
                ft.Container(
                    content=ft.Text(self._empty_message(), size=14, color=_MUTED_COLOR),
                    padding=ft.Padding.symmetric(vertical=12),
                )
            ]
            return

        initial_slice = self._filtered_cards[: self._visible_limit]
        rows: list[ft.Control] = [
            self._build_managed_card_tile(card) for card in initial_slice
        ]
        self._rendered_count = len(initial_slice)
        self._sync_show_more_control(rows)
        self.cards_list_view.controls = rows

    def _sync_show_more_control(self, controls: list[ft.Control]) -> None:
        if self.show_more_button is not None and self.show_more_button in controls:
            controls.remove(self.show_more_button)

        remaining = len(self._filtered_cards) - self._rendered_count
        if remaining > 0:
            noun = "card" if remaining == 1 else "cards"
            self.show_more_button = ft.OutlinedButton(
                content=f"Show more ({remaining} {noun} remaining)",
                icon=ft.Icons.EXPAND_MORE,
                on_click=self.on_show_more_click,
            )
            controls.append(self.show_more_button)
        else:
            self.show_more_button = None

    def on_show_more_click(self, _e=None) -> None:
        remaining = len(self._filtered_cards) - self._rendered_count
        if remaining <= 0:
            return

        if (
            self.show_more_button is not None
            and self.show_more_button in self.cards_list_view.controls
        ):
            self.cards_list_view.controls.remove(self.show_more_button)

        next_end = min(len(self._filtered_cards), self._rendered_count + self.page_size)
        self._visible_limit = max(self._visible_limit, next_end)
        for card in self._filtered_cards[self._rendered_count : next_end]:
            self.cards_list_view.controls.append(self._build_managed_card_tile(card))
        self._rendered_count = next_end
        self._sync_show_more_control(self.cards_list_view.controls)
        self.update_if_mounted()

    @staticmethod
    def _build_set_excluded_header(warn_color: str, *, dark: bool) -> ft.Row:
        badge = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(
                        ft.Icons.FOLDER_OFF_OUTLINED,
                        size=12,
                        color=warn_color,
                    ),
                    ft.Text(
                        "Set excluded",
                        size=11,
                        weight=ft.FontWeight.W_600,
                        color=warn_color,
                        no_wrap=True,
                    ),
                ],
                spacing=4,
                tight=True,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=7, vertical=2),
            border_radius=12,
            bgcolor=ft.Colors.with_opacity(0.14 if dark else 0.10, warn_color),
            border=ft.Border.all(
                1, ft.Colors.with_opacity(0.45 if dark else 0.35, warn_color)
            ),
        )
        note = ft.Text(
            "Not in reviews",
            size=11,
            color=_MUTED_COLOR,
            no_wrap=True,
        )
        return ft.Row(
            [badge, note],
            wrap=True,
            spacing=6,
            run_spacing=2,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

    def _build_managed_card_tile(self, card: ManagedReviewCard) -> ft.Card:
        is_set_excluded = not card.set_included
        dark = AppTheme.is_dark_mode()
        warn_color = ft.Colors.AMBER_300 if dark else ft.Colors.ORANGE_800

        status_parts = [card.set_title]
        if card.excluded:
            status_parts.append("Removed from reviews")
        elif not card.is_enrolled:
            status_parts.append("New (from Known)")
        else:
            status_parts.append(f"Due\u00A0{card.due_date} · {card.interval_days}d")

        subtitle_lines = []
        if card.secondary_text:
            subtitle_lines.append(card.secondary_text)
        subtitle_lines.append(" · ".join(status_parts))

        if card.excluded:
            action_button = ft.IconButton(
                icon=ft.Icons.RESTORE,
                tooltip="Restore to daily reviews",
                icon_color=_MUTED_COLOR if is_set_excluded else None,
                on_click=self._make_toggle_excluded_handler(card.card_id, False),
            )
        else:
            action_button = ft.IconButton(
                icon=ft.Icons.REMOVE_CIRCLE_OUTLINE,
                tooltip="Remove from daily reviews",
                icon_color=_MUTED_COLOR if is_set_excluded else None,
                on_click=self._make_toggle_excluded_handler(card.card_id, True),
            )

        title_text = ft.Text(
            card.primary_text or "(empty)",
            weight=ft.FontWeight.W_600,
            color=(
                (ft.Colors.BLUE_GREY_300 if dark else ft.Colors.BLUE_GREY_600)
                if is_set_excluded
                else None
            ),
        )
        title_control: ft.Control = (
            ft.Column(
                [
                    self._build_set_excluded_header(warn_color, dark=dark),
                    title_text,
                ],
                spacing=4,
                tight=True,
            )
            if is_set_excluded
            else title_text
        )
        subtitle_text = ft.Text(
            "\n".join(subtitle_lines),
            size=12,
            color=(
                (ft.Colors.BLUE_GREY_400 if dark else ft.Colors.BLUE_GREY_500)
                if is_set_excluded
                else None
            ),
        )

        card_kwargs: dict[str, object] = {}
        if is_set_excluded:
            card_kwargs["elevation"] = 0
            card_kwargs["bgcolor"] = ft.Colors.with_opacity(
                0.06 if dark else 0.05, warn_color
            )
            card_kwargs["shape"] = ft.RoundedRectangleBorder(
                radius=12,
                side=ft.BorderSide(
                    1.2,
                    ft.Colors.with_opacity(0.45 if dark else 0.40, warn_color),
                ),
            )

        return ft.Card(
            key=card.card_id,
            content=ft.ListTile(
                title=title_control,
                subtitle=subtitle_text,
                trailing=action_button,
                content_padding=ft.Padding.only(left=12, right=4, top=4 if is_set_excluded else 2, bottom=4 if is_set_excluded else 2),
                dense=True,
            ),
            margin=0,
            **card_kwargs,
        )

    def _make_toggle_excluded_handler(self, card_id: str, excluded: bool):
        def _handler(_e=None):
            set_card_review_excluded(card_id, excluded)
            self._remove_card_locally(card_id)

        return _handler

    def _remove_card_locally(self, card_id: str) -> None:
        self._tab_cards = [c for c in self._tab_cards if c.card_id != card_id]
        if self._search_pending:
            self._apply_search_and_render()
            return
        self._filtered_cards = [c for c in self._filtered_cards if c.card_id != card_id]

        for index, ctrl in enumerate(self.cards_list_view.controls):
            if getattr(ctrl, "key", None) == card_id:
                del self.cards_list_view.controls[index]
                self._rendered_count = max(0, self._rendered_count - 1)
                break

        self._update_excluded_sets_toggle()
        self._update_subtitle()
        if not self._filtered_cards:
            self._rebuild_visible_list()
        elif self._rendered_count == 0:
            self._visible_limit = self.page_size
            self._rebuild_visible_list()
        else:
            self._sync_show_more_control(self.cards_list_view.controls)

        self.update_if_mounted()

    def _make_filter_handler(self, filter_key: str):
        def _handler(_e=None):
            self.active_filter = filter_key
            self._search_version += 1
            self.refresh_content()

        return _handler

    def on_search_change(self, e) -> None:
        self.search_query = e.control.value or ""
        self._search_version += 1
        version = self._search_version
        page = self._get_page() if control_is_on_page(self) else None
        if page is not None and hasattr(page, "run_task"):
            self._search_pending = True
            page.run_task(self._debounced_search, version)
        else:
            self._search_pending = False
            self._apply_search_and_render()

    async def _debounced_search(self, version: int) -> None:
        await asyncio.sleep(self.SEARCH_DEBOUNCE_SECONDS)
        if version != self._search_version or not control_is_on_page(self):
            return
        self._apply_search_and_render()

    def apply_layout(self, metrics: LayoutMetrics | None = None) -> None:
        metrics = self.resolve_layout_metrics(metrics)
        self._form_width = metrics.form_width
        self.top_bar.width = metrics.form_width
        self.search_field.width = metrics.form_width
        self.filter_row.width = metrics.form_width
        self.excluded_sets_row.width = metrics.form_width
        self.list_container.width = metrics.form_width
        self.update_if_mounted()

    def did_mount(self):
        super().did_mount()
        if not self._ctrl_b_registered:
            push_ctrl_b_action(self._get_page(), self._on_ctrl_b, owner=self)
            self._ctrl_b_registered = True

    def will_unmount(self):
        self._search_version += 1
        self._search_pending = False
        if self._ctrl_b_registered:
            pop_ctrl_b_action(self._get_page(), self._on_ctrl_b)
            self._ctrl_b_registered = False

    def _on_ctrl_b(self, e):
        self.on_back_click(e)

    def on_back_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            go_back(page)
