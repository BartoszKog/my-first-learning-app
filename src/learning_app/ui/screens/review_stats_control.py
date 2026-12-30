"""Dedicated Deep screen (/review/stats) with detailed SRS progress statistics."""

from __future__ import annotations

import flet as ft

from learning_app.data.review_service import get_review_progress_stats
from learning_app.ui.app_session import AppSession
from learning_app.ui.components.review_charts import (
    ActivityHeatmap,
    ForecastBarChart,
    MaturityDonutChart,
    RetentionSummaryBar,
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


class ReviewStatsControl(RoutableScreenMixin, ft.Column):
    """Show consistency heatmap, card maturity donut, 30-day retention, and 14-day forecast."""

    def __init__(self, page=None, width: float = 340):
        super().__init__()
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
        self.heading = ft.Text("Review statistics", size=18, weight=ft.FontWeight.BOLD)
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

        self.current_streak_value = ft.Text(
            "0d",
            size=18,
            weight=ft.FontWeight.BOLD,
            max_lines=1,
            no_wrap=True,
        )
        self.longest_streak_value = ft.Text(
            "0d",
            size=18,
            weight=ft.FontWeight.BOLD,
            max_lines=1,
            no_wrap=True,
        )
        self.active_days_value = ft.Text(
            "0 / 30",
            size=18,
            weight=ft.FontWeight.BOLD,
            max_lines=1,
            no_wrap=True,
        )
        tile_height = (
            _COMPACT_METRIC_TILE_HEIGHT if inner < _COMPACT_METRIC_INNER_THRESHOLD else None
        )
        self.consistency_tiles_row = ft.Row(
            [
                _metric_tile(self.current_streak_value, "Current streak", height=tile_height),
                _metric_tile(self.longest_streak_value, "Longest streak", height=tile_height),
                _metric_tile(self.active_days_value, "Active (30d)", height=tile_height),
            ],
            spacing=8,
            width=inner,
        )
        self.heatmap_chart = ActivityHeatmap(width=inner)
        self.consistency_title = ft.Text(
            f"Consistency ({self.heatmap_chart.visible_weeks} weeks)",
            size=16,
            weight=ft.FontWeight.BOLD,
        )
        self.consistency_card = _section_card(
            self.consistency_title,
            ft.Column(
                [self.consistency_tiles_row, self.heatmap_chart],
                spacing=12,
                tight=True,
                width=inner,
            ),
            width=width,
        )

        self.maturity_chart = MaturityDonutChart(width=inner)
        self.maturity_card = _section_card("Card maturity", self.maturity_chart, width=width)

        self.retention_chart = RetentionSummaryBar(width=inner)
        self.retention_card = _section_card("Retention (last 30 days)", self.retention_chart, width=width)

        self.forecast_chart = ForecastBarChart(width=inner)
        self.forecast_card = _section_card("14-day forecast", self.forecast_chart, width=width)

        self.scroll_column = ft.Column(
            controls=[
                self.consistency_card,
                self.maturity_card,
                self.retention_card,
                self.forecast_card,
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

    def _sync_consistency_title(self) -> None:
        self.consistency_title.value = f"Consistency ({self.heatmap_chart.visible_weeks} weeks)"

    def refresh_content(self) -> None:
        stats = get_review_progress_stats(heatmap_weeks=ActivityHeatmap.MAX_WEEKS)
        self._last_stats = stats

        active_cards = stats.maturity.total_active
        noun = "flashcard" if active_cards == 1 else "flashcards"
        self.subtitle.value = f"{active_cards} active {noun} in included sets"

        self.current_streak_value.value = f"{stats.current_streak}d"
        self.longest_streak_value.value = f"{stats.longest_streak}d"
        self.active_days_value.value = f"{stats.active_days_30d} / 30"

        self.heatmap_chart.set_data(stats.heatmap_days)
        self._sync_consistency_title()
        self.maturity_chart.set_data(stats.maturity)
        self.retention_chart.set_data(stats.retention_30d)
        self.forecast_chart.set_data(
            stats.forecast_days,
            daily_review_limit=stats.daily_review_limit,
            upcoming_new_total=stats.upcoming_new_total,
        )
        self.update_if_mounted()

    def apply_layout(self, metrics: LayoutMetrics | None = None) -> None:
        metrics = self.resolve_layout_metrics(metrics)
        width = metrics.form_width
        inner = max(0, width - 2 * _CARD_PADDING)
        self._form_width = width

        self.top_bar.width = width
        self.scroll_column.width = width
        for card in (
            self.consistency_card,
            self.maturity_card,
            self.retention_card,
            self.forecast_card,
        ):
            card.width = width
            card.content.width = inner

        compact_metrics = inner < _COMPACT_METRIC_INNER_THRESHOLD
        metric_size = 16 if compact_metrics else 18
        tile_height = _COMPACT_METRIC_TILE_HEIGHT if compact_metrics else None
        self.current_streak_value.size = metric_size
        self.longest_streak_value.size = metric_size
        self.active_days_value.size = metric_size
        for tile in self.consistency_tiles_row.controls:
            tile.height = tile_height
        self.consistency_tiles_row.width = inner
        self.consistency_card.content.controls[1].width = inner
        self.heatmap_chart.set_width(inner)
        self._sync_consistency_title()
        self.maturity_chart.set_width(inner)
        self.retention_chart.set_width(inner)
        self.forecast_chart.set_width(inner)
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
