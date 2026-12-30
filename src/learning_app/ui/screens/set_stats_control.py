"""Dedicated Deep screen (/set/stats) with per-set learning progress statistics."""

from __future__ import annotations

import flet as ft

from learning_app.data.learning_stats_service import get_set_learning_stats
from learning_app.ui.app_session import AppSession
from learning_app.ui.components.learning_charts import (
    RecentSessionsBarChart,
    SetAccuracyBar,
    SetMasteryDonutChart,
    learning_palette,
)
from learning_app.ui.keyboard_shortcuts import pop_ctrl_b_action, push_ctrl_b_action
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.navigation import go_back
from learning_app.ui.routable_screen import RoutableScreenMixin

_MUTED_COLOR = ft.Colors.BLUE_GREY_400
_CARD_PADDING = 14
_COMPACT_METRIC_INNER_THRESHOLD = 290
_COMPACT_METRIC_TILE_HEIGHT = 76


def _section_card(title: str | ft.Text, content: ft.Control, width: float) -> ft.Container:
    inner = max(0, width - 2 * _CARD_PADDING)
    heading = (
        title
        if isinstance(title, ft.Text)
        else ft.Text(title, size=16, weight=ft.FontWeight.BOLD)
    )
    return ft.Container(
        content=ft.Column(
            [
                heading,
                content,
            ],
            spacing=10,
            tight=True,
            width=inner,
        ),
        padding=_CARD_PADDING,
        border=ft.Border.all(1.5, ft.Colors.BLUE_GREY_700),
        border_radius=8,
        width=width,
    )


def _metric_tile(
    value_text: ft.Text,
    label: str,
    *,
    height: float | None = None,
) -> ft.Container:
    return ft.Container(
        content=ft.Column(
            [
                value_text,
                ft.Text(label, size=11, color=_MUTED_COLOR, text_align=ft.TextAlign.CENTER),
            ],
            spacing=2,
            tight=True,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        alignment=ft.Alignment.CENTER,
        padding=ft.Padding.symmetric(horizontal=6, vertical=8),
        border=ft.Border.all(1, ft.Colors.BLUE_GREY_700),
        border_radius=6,
        height=height,
        expand=True,
    )


def _find_word_list_menu(control) -> object | None:
    from learning_app.ui.screens.word_list_menu import WordListMenu

    if isinstance(control, WordListMenu):
        return control
    menu = getattr(control, "menu_control", None)
    if isinstance(menu, WordListMenu):
        return menu
    content = getattr(control, "content", None)
    if content is not None:
        found = _find_word_list_menu(content)
        if found is not None:
            return found
    for child in getattr(control, "controls", None) or []:
        found = _find_word_list_menu(child)
        if found is not None:
            return found
    return None


class SetStatsControl(RoutableScreenMixin, ft.Column):
    """Show overview KPIs, 5-state mastery donut, accuracy bar, and recent sessions for one set."""

    def __init__(self, file_name: str, page=None, width: float = 340):
        super().__init__()
        self.file_name = file_name
        self._app_page = page
        self._form_width = width
        self._ctrl_b_registered = False

        self.expand = True
        self.alignment = ft.MainAxisAlignment.START
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.spacing = 12

        inner = max(0, width - 2 * _CARD_PADDING)

        self.back_button = ft.IconButton(
            icon=ft.Icons.ARROW_BACK,
            tooltip="Back (Ctrl+B)",
            on_click=self.on_back_click,
        )
        self.heading = ft.Text("Set statistics", size=18, weight=ft.FontWeight.BOLD)
        self.subtitle = ft.Text(
            "",
            size=13,
            color=_MUTED_COLOR,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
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

        self.sessions_value = ft.Text("0", size=18, weight=ft.FontWeight.BOLD, max_lines=1, no_wrap=True)
        self.checks_value = ft.Text("0", size=18, weight=ft.FontWeight.BOLD, max_lines=1, no_wrap=True)
        self.hard_cards_value = ft.Text("0", size=18, weight=ft.FontWeight.BOLD, max_lines=1, no_wrap=True)

        tile_height = (
            _COMPACT_METRIC_TILE_HEIGHT if inner < _COMPACT_METRIC_INNER_THRESHOLD else None
        )
        self.overview_tiles_row = ft.Row(
            [
                _metric_tile(self.sessions_value, "Sessions", height=tile_height),
                _metric_tile(self.checks_value, "Checks", height=tile_height),
                _metric_tile(self.hard_cards_value, "Hard cards", height=tile_height),
            ],
            spacing=8,
            width=inner,
        )
        self.overview_card = _section_card("Overview", self.overview_tiles_row, width=width)

        self.mastery_chart = SetMasteryDonutChart(width=inner)
        self.mastery_card = _section_card("Card mastery", self.mastery_chart, width=width)

        self.accuracy_chart = SetAccuracyBar(
            width=inner,
            on_show_hardest=self.on_show_hardest_click,
        )
        self.accuracy_card = _section_card("Accuracy", self.accuracy_chart, width=width)

        self.sessions_chart = RecentSessionsBarChart(width=inner)
        self.sessions_card = _section_card("Recent sessions", self.sessions_chart, width=width)

        self.scroll_column = ft.Column(
            controls=[
                self.overview_card,
                self.mastery_card,
                self.accuracy_card,
                self.sessions_card,
                ft.Container(height=20),
            ],
            spacing=14,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            width=width,
        )

        self.controls = [
            self.top_bar,
            self.scroll_column,
        ]

        self.refresh_content()

    def _get_page(self):
        if control_is_on_page(self):
            return self.page
        return self._app_page or AppSession.get_page()

    def refresh_content(self) -> None:
        stats = get_set_learning_stats(self.file_name)
        self._last_stats = stats
        colors = learning_palette()

        if stats is None:
            self.subtitle.value = ""
            self.sessions_value.value = "0"
            self.checks_value.value = "0"
            self.hard_cards_value.value = "0"
            self.hard_cards_value.color = colors["known"]
            self.update_if_mounted()
            return

        total = stats.mastery.total
        noun = "card" if total == 1 else "cards"
        self.subtitle.value = f"{stats.title} · {total} {noun}"
        self.sessions_value.value = str(stats.sessions_count)
        self.checks_value.value = str(stats.accuracy.total_checks)
        self.hard_cards_value.value = str(stats.accuracy.hard_cards_count)
        self.hard_cards_value.color = (
            colors["mistakes"] if stats.accuracy.hard_cards_count > 0 else colors["known"]
        )

        self.mastery_chart.set_data(stats.mastery)
        self.accuracy_chart.set_data(stats.accuracy, sessions_count=stats.sessions_count)
        self.sessions_chart.set_data(stats.recent_sessions)
        self.update_if_mounted()

    def apply_layout(self, metrics: LayoutMetrics | None = None) -> None:
        metrics = self.resolve_layout_metrics(metrics)
        width = metrics.form_width
        inner = max(0, width - 2 * _CARD_PADDING)
        self._form_width = width

        self.top_bar.width = width
        self.scroll_column.width = width
        for card in (
            self.overview_card,
            self.mastery_card,
            self.accuracy_card,
            self.sessions_card,
        ):
            card.width = width
            card.content.width = inner

        compact_metrics = inner < _COMPACT_METRIC_INNER_THRESHOLD
        metric_size = 16 if compact_metrics else 18
        tile_height = _COMPACT_METRIC_TILE_HEIGHT if compact_metrics else None
        self.sessions_value.size = metric_size
        self.checks_value.size = metric_size
        self.hard_cards_value.size = metric_size
        for tile in self.overview_tiles_row.controls:
            tile.height = tile_height
        self.overview_tiles_row.width = inner

        self.mastery_chart.set_width(inner)
        self.accuracy_chart.set_width(inner)
        self.sessions_chart.set_width(inner)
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

    def on_show_hardest_click(self, e=None) -> None:
        """Return to WordListMenu and pre-select the Hardest filter chip."""
        page = getattr(e, "page", None) or self._get_page()
        if page is None:
            return
        views = getattr(page, "views", None) or []
        if len(views) >= 2:
            menu = _find_word_list_menu(views[-2])
            if menu is not None:
                menu.select_filter("Hardest")
        go_back(page)
