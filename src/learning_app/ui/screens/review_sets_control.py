"""Dedicated Deep screen (/review/sets) to toggle which sets appear in daily reviews."""

from __future__ import annotations

import flet as ft

from learning_app.data.review_service import (
    SetReviewStatus,
    list_sets_review_status,
    set_learning_set_include_in_reviews,
)
from learning_app.ui.app_session import AppSession
from learning_app.ui.keyboard_shortcuts import pop_ctrl_b_action, push_ctrl_b_action
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.navigation import go_back
from learning_app.ui.routable_screen import RoutableScreenMixin

_MUTED_COLOR = ft.Colors.BLUE_GREY_400


class ReviewSetsControl(RoutableScreenMixin, ft.Column):
    """Quickly include or exclude learning sets from daily SRS reviews."""

    def __init__(self, page=None, width: float = 340):
        super().__init__()
        self._app_page = page
        self._form_width = width
        self._ctrl_b_registered = False

        self.expand = True
        self.alignment = ft.MainAxisAlignment.START
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.spacing = 12

        self.back_button = ft.IconButton(
            icon=ft.Icons.ARROW_BACK,
            tooltip="Back (Ctrl+B)",
            on_click=self.on_back_click,
        )
        self.heading = ft.Text("Sets in daily reviews", size=18, weight=ft.FontWeight.BOLD)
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

        self.include_all_button = ft.TextButton(
            content="Include all",
            on_click=self.on_include_all_click,
        )
        self.exclude_all_button = ft.TextButton(
            content="Exclude all",
            on_click=self.on_exclude_all_click,
        )
        self.bulk_actions_row = ft.Row(
            [self.include_all_button, self.exclude_all_button],
            alignment=ft.MainAxisAlignment.END,
            width=width,
        )

        self.sets_list_view = ft.ListView(
            expand=True,
            spacing=8,
            padding=ft.Padding.only(bottom=24),
        )
        self.list_container = ft.Container(
            content=self.sets_list_view,
            width=width,
            expand=True,
        )
        self.set_switches: dict[str, ft.Switch] = {}

        self.controls = [
            self.top_bar,
            self.bulk_actions_row,
            self.list_container,
        ]

        self.refresh_content()

    def _get_page(self):
        if control_is_on_page(self):
            return self.page
        return self._app_page or AppSession.get_page()

    def refresh_content(self) -> None:
        statuses = list_sets_review_status()
        included = sum(1 for item in statuses if item.include_in_reviews)
        self.subtitle.value = f"{included} of {len(statuses)} sets included"
        self.set_switches.clear()

        if not statuses:
            self.sets_list_view.controls = [
                ft.Text("No learning sets yet.", size=14, color=_MUTED_COLOR)
            ]
            self.update_if_mounted()
            return

        cards: list[ft.Control] = []
        for item in statuses:
            cards.append(self._build_set_card(item))
        self.sets_list_view.controls = cards
        self.update_if_mounted()

    def _build_set_card(self, item: SetReviewStatus) -> ft.Card:
        icon = ft.Icons.HELP if item.kind == "definitions" else ft.Icons.BOOK
        switch = ft.Switch(
            value=item.include_in_reviews,
            on_change=self._make_toggle_handler(item.file_name),
        )
        self.set_switches[item.file_name] = switch
        stats_line = (
            f"{item.due_count}\u00A0due · {item.enrolled_count}\u00A0active · "
            f"{item.new_known_count}\u00A0new"
        )
        return ft.Card(
            content=ft.ListTile(
                leading=ft.Icon(icon),
                title=ft.Text(item.title, weight=ft.FontWeight.W_600),
                subtitle=ft.Text(stats_line, size=12),
                trailing=switch,
                on_click=self._make_row_click_handler(item.file_name, switch),
                content_padding=ft.Padding.symmetric(horizontal=12, vertical=4),
                horizontal_spacing=10,
            ),
            margin=0,
        )

    def _make_toggle_handler(self, file_name: str):
        def _handler(e):
            set_learning_set_include_in_reviews(file_name, bool(e.control.value))
            self._refresh_subtitle_only()
        return _handler

    def _make_row_click_handler(self, file_name: str, switch: ft.Switch):
        def _handler(_e):
            new_value = not bool(switch.value)
            switch.value = new_value
            set_learning_set_include_in_reviews(file_name, new_value)
            self._refresh_subtitle_only()
        return _handler

    def _refresh_subtitle_only(self) -> None:
        included = sum(1 for sw in self.set_switches.values() if bool(sw.value))
        self.subtitle.value = f"{included} of {len(self.set_switches)} sets included"
        self.update_if_mounted()

    def on_include_all_click(self, e=None) -> None:
        for file_name in list(self.set_switches):
            set_learning_set_include_in_reviews(file_name, True)
        self.refresh_content()

    def on_exclude_all_click(self, e=None) -> None:
        for file_name in list(self.set_switches):
            set_learning_set_include_in_reviews(file_name, False)
        self.refresh_content()

    def apply_layout(self, metrics: LayoutMetrics | None = None) -> None:
        metrics = self.resolve_layout_metrics(metrics)
        self._form_width = metrics.form_width
        self.top_bar.width = metrics.form_width
        self.bulk_actions_row.width = metrics.form_width
        self.list_container.width = metrics.form_width
        self.update_if_mounted()

    def did_mount(self):
        super().did_mount()
        if not self._ctrl_b_registered:
            push_ctrl_b_action(self._get_page(), self._on_ctrl_b, owner=self)
            self._ctrl_b_registered = True

    def will_unmount(self):
        if self._ctrl_b_registered:
            pop_ctrl_b_action(self._get_page(), self._on_ctrl_b)
            self._ctrl_b_registered = False

    def _on_ctrl_b(self, e):
        self.on_back_click(e)

    def on_back_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            go_back(page)
