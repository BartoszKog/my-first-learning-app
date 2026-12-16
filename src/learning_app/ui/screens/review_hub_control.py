"""Shell hub screen (/review) for daily SRS flashcard reviews and card management."""

from __future__ import annotations

import flet as ft

from learning_app.data.review_service import (
    ManagedReviewCard,
    get_review_dashboard_summary,
    list_review_cards,
    set_card_review_excluded,
)
from learning_app.ui.app_session import AppSession
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.navigation import push_view
from learning_app.ui.routable_screen import RoutableScreenMixin
from learning_app.ui.route_paths import REVIEW_SESSION_ROUTE, REVIEW_SETS_ROUTE

_MUTED_COLOR = ft.Colors.BLUE_GREY_400
_CARD_PADDING = 14


class ReviewHubControl(RoutableScreenMixin, ft.Column):
    """Dedicated Daily reviews screen reachable from the navigation drawer."""

    def __init__(self, page=None, width: float = 340):
        super().__init__()
        self._app_page = page
        self._content_width = width
        self.active_filter: str = "active"
        self.search_query: str = ""

        self.expand = True
        self.scroll = ft.ScrollMode.AUTO
        self.alignment = ft.MainAxisAlignment.START
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.spacing = 14

        self.summary_title = ft.Text("", size=20, weight=ft.FontWeight.BOLD)
        self.summary_subtitle = ft.Text("", size=14, color=_MUTED_COLOR)
        self.summary_meta = ft.Text("", size=13, color=_MUTED_COLOR)
        self.start_review_button = ft.Button(
            content="Start daily review",
            icon=ft.Icons.PLAY_ARROW,
            on_click=self.on_start_review_click,
            width=max(0, width - 2 * _CARD_PADDING),
        )
        self.review_more_button = ft.OutlinedButton(
            content="Review more",
            icon=ft.Icons.ADD_CIRCLE_OUTLINE,
            on_click=self.on_review_more_click,
            width=max(0, width - 2 * _CARD_PADDING),
            visible=False,
        )
        self.summary_card = ft.Container(
            content=ft.Column(
                [
                    self.summary_title,
                    self.summary_subtitle,
                    self.summary_meta,
                    self.start_review_button,
                    self.review_more_button,
                ],
                spacing=10,
                width=max(0, width - 2 * _CARD_PADDING),
            ),
            padding=_CARD_PADDING,
            border=ft.Border.all(1.5, ft.Colors.TEAL_700),
            border_radius=8,
            width=width,
        )

        self.sets_summary_text = ft.Text("", size=14)
        self.manage_sets_button = ft.OutlinedButton(
            content="Choose sets",
            icon=ft.Icons.CHECKLIST,
            on_click=self.on_manage_sets_click,
        )
        self.sets_card = ft.Container(
            content=ft.Row(
                [
                    ft.Column(
                        [
                            ft.Text("Included sets", size=16, weight=ft.FontWeight.BOLD),
                            self.sets_summary_text,
                        ],
                        spacing=2,
                        expand=True,
                    ),
                    self.manage_sets_button,
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                width=max(0, width - 2 * _CARD_PADDING),
            ),
            padding=_CARD_PADDING,
            border=ft.Border.all(1.5, ft.Colors.BLUE_GREY_700),
            border_radius=8,
            width=width,
        )

        self.manage_heading = ft.Text(
            "Flashcards in reviews",
            size=18,
            weight=ft.FontWeight.BOLD,
            width=width,
        )
        self.search_field = ft.TextField(
            hint_text="Search flashcards or set title...",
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
            )
        self.filter_row = ft.Row(
            controls=list(self.filter_chips.values()),
            wrap=True,
            spacing=8,
            width=width,
        )

        self.cards_column = ft.Column(spacing=8, width=width)

        self.controls = [
            ft.Container(height=12),
            self.summary_card,
            self.sets_card,
            self.manage_heading,
            self.search_field,
            self.filter_row,
            self.cards_column,
            ft.Container(height=24),
        ]

        self.refresh_content()

    def _get_page(self):
        if control_is_on_page(self):
            return self.page
        return self._app_page or AppSession.get_page()

    def refresh_content(self) -> None:
        summary = get_review_dashboard_summary()
        self._last_summary = summary

        if summary.today_queue_count > 0:
            noun = "card" if summary.today_queue_count == 1 else "cards"
            self.summary_title.value = f"{summary.today_queue_count} {noun} ready today"
            self.summary_subtitle.value = (
                f"{summary.due_today_total} due · {summary.new_known_available} new from Known"
            )
            self.start_review_button.disabled = False
        elif summary.extra_available_count > 0:
            self.summary_title.value = "Daily goal reached"
            self.summary_subtitle.value = (
                f"{summary.reviewed_today} reviewed today · "
                f"{summary.extra_available_count} more waiting beyond your daily cap"
            )
            self.start_review_button.disabled = True
        else:
            self.summary_title.value = "All caught up for today"
            self.summary_subtitle.value = (
                f"{summary.reviewed_today} reviewed today"
                if summary.reviewed_today > 0
                else "Mark words as Known in learning sets to add flashcards"
            )
            self.start_review_button.disabled = True

        self.summary_meta.value = (
            f"Active in reviews: {summary.total_in_reviews} · "
            f"Manually removed: {summary.total_excluded}"
        )

        self.review_more_button.visible = summary.extra_available_count > 0
        if summary.extra_available_count > 0:
            self.review_more_button.content = (
                f"Review more ({summary.extra_available_count} available)"
            )

        self.sets_summary_text.value = (
            f"{summary.included_sets_count} of {summary.total_sets_count} sets included"
        )

        for key, chip in self.filter_chips.items():
            chip.selected = key == self.active_filter

        cards = list_review_cards(
            status=self.active_filter,
            search=self.search_query,
        )
        self._render_cards_list(cards)
        self.update_if_mounted()

    def _render_cards_list(self, cards: list[ManagedReviewCard]) -> None:
        if not cards:
            empty_msg = {
                "active": "No flashcards in reviews yet.",
                "due": "No flashcards due today.",
                "excluded": "No manually removed flashcards.",
            }.get(self.active_filter, "No flashcards found.")
            self.cards_column.controls = [
                ft.Container(
                    content=ft.Text(empty_msg, size=14, color=_MUTED_COLOR),
                    padding=ft.Padding.symmetric(vertical=12),
                )
            ]
            return

        rows: list[ft.Control] = []
        for card in cards:
            rows.append(self._build_managed_card_tile(card))
        self.cards_column.controls = rows

    def _build_managed_card_tile(self, card: ManagedReviewCard) -> ft.Card:
        status_parts = [card.set_title]
        if not card.set_included:
            status_parts.append("Set excluded")
        if card.excluded:
            status_parts.append("Removed from reviews")
        elif not card.is_enrolled:
            status_parts.append("New (from Known)")
        else:
            status_parts.append(f"Due {card.due_date} · {card.interval_days}d")

        subtitle_lines = []
        if card.secondary_text:
            subtitle_lines.append(card.secondary_text)
        subtitle_lines.append(" · ".join(status_parts))

        if card.excluded:
            action_button = ft.IconButton(
                icon=ft.Icons.RESTORE,
                tooltip="Restore to daily reviews",
                on_click=self._make_toggle_excluded_handler(card.card_id, False),
            )
        else:
            action_button = ft.IconButton(
                icon=ft.Icons.REMOVE_CIRCLE_OUTLINE,
                tooltip="Remove from daily reviews",
                on_click=self._make_toggle_excluded_handler(card.card_id, True),
            )

        return ft.Card(
            content=ft.ListTile(
                title=ft.Text(card.primary_text or "(empty)", weight=ft.FontWeight.W_600),
                subtitle=ft.Text("\n".join(subtitle_lines), size=12),
                trailing=action_button,
                dense=True,
            ),
            margin=0,
        )

    def _make_toggle_excluded_handler(self, card_id: str, excluded: bool):
        def _handler(_e=None):
            set_card_review_excluded(card_id, excluded)
            self.refresh_content()
        return _handler

    def _make_filter_handler(self, filter_key: str):
        def _handler(_e=None):
            self.active_filter = filter_key
            self.refresh_content()
        return _handler

    def on_search_change(self, e) -> None:
        self.search_query = e.control.value or ""
        self.refresh_content()

    def on_start_review_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            push_view(page, REVIEW_SESSION_ROUTE)

    def on_review_more_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            push_view(page, REVIEW_SESSION_ROUTE, extra="1")

    def on_manage_sets_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            push_view(page, REVIEW_SETS_ROUTE)

    def apply_layout(self, metrics: LayoutMetrics | None = None) -> None:
        metrics = self.resolve_layout_metrics(metrics)
        width = metrics.settings_width
        inner = max(0, width - 2 * _CARD_PADDING)
        self._content_width = width
        self.summary_card.width = width
        self.summary_card.content.width = inner
        self.start_review_button.width = inner
        self.review_more_button.width = inner
        self.sets_card.width = width
        self.sets_card.content.width = inner
        self.manage_heading.width = width
        self.search_field.width = width
        self.filter_row.width = width
        self.cards_column.width = width
        self.update_if_mounted()
