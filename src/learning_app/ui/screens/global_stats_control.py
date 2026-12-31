"""Shell statistics screen (/stats) unifying Learning sets and SRS review activity."""

from __future__ import annotations

import flet as ft

from learning_app.data.learning_stats_service import (
    SCOPE_ALL,
    SCOPE_SETS,
    SCOPE_SRS,
    CombinedHeatmapDay,
    get_combined_activity_stats,
)
from learning_app.data.review_service import HeatmapDay
from learning_app.ui.app_session import AppSession
from learning_app.ui.components.learning_charts import (
    CombinedWeeklyBarChart,
    SetAccuracyBar,
    SetMasteryDonutChart,
    learning_palette,
    make_dot_chip,
)
from learning_app.ui.components.review_charts import (
    ActivityHeatmap,
    ForecastBarChart,
    MaturityDonutChart,
    RetentionSummaryBar,
)
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.routable_screen import RoutableScreenMixin

_MUTED_COLOR = ft.Colors.BLUE_GREY_400
_CARD_PADDING = 14
_COMPACT_METRIC_INNER_THRESHOLD = 290
_COMPACT_METRIC_TILE_HEIGHT = 76


def _section_card(title: str | ft.Control, content: ft.Control, width: float) -> ft.Container:
    inner = max(0, width - 2 * _CARD_PADDING)
    heading = (
        title
        if isinstance(title, ft.Control)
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


class GlobalStatsControl(RoutableScreenMixin, ft.Column):
    """Unified Statistics shell screen with All / Learning sets / SRS reviews scope switcher."""

    def __init__(self, page=None, width: float = 340, *, initial_scope: str = SCOPE_ALL):
        super().__init__()
        self._app_page = page
        self._content_width = width
        self.scope: str = initial_scope if initial_scope in {SCOPE_ALL, SCOPE_SETS, SCOPE_SRS} else SCOPE_ALL
        self._combined_by_day: dict = {}

        self.expand = True
        self.scroll = ft.ScrollMode.AUTO
        self.alignment = ft.MainAxisAlignment.START
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.spacing = 14

        inner = max(0, width - 2 * _CARD_PADDING)
        colors = learning_palette()

        self.scope_chips: dict[str, ft.Chip] = {
            SCOPE_ALL: make_dot_chip(
                "All",
                dot_color=colors["today_accent"],
                selected=(self.scope == SCOPE_ALL),
                on_select=self._make_scope_handler(SCOPE_ALL),
            ),
            SCOPE_SETS: make_dot_chip(
                "Learning sets",
                dot_color=colors["sets"],
                selected=(self.scope == SCOPE_SETS),
                on_select=self._make_scope_handler(SCOPE_SETS),
            ),
            SCOPE_SRS: make_dot_chip(
                "SRS reviews",
                dot_color=colors["srs"],
                selected=(self.scope == SCOPE_SRS),
                on_select=self._make_scope_handler(SCOPE_SRS),
            ),
        }
        self._scope_scroll_row = ft.Row(
            controls=list(self.scope_chips.values()),
            spacing=8,
            tight=True,
            scroll=ft.ScrollMode.AUTO,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        self.scope_row = ft.Container(
            content=self._scope_scroll_row,
            width=width,
            height=48,
            alignment=ft.Alignment.CENTER,
        )

        # Consistency card (shared across all 3 scopes)
        self.current_streak_value = ft.Text("0d", size=18, weight=ft.FontWeight.BOLD, max_lines=1, no_wrap=True)
        self.longest_streak_value = ft.Text("0d", size=18, weight=ft.FontWeight.BOLD, max_lines=1, no_wrap=True)
        self.active_days_value = ft.Text("0 / 30", size=18, weight=ft.FontWeight.BOLD, max_lines=1, no_wrap=True)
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
        self.heatmap_chart = ActivityHeatmap(
            width=inner,
            tooltip_formatter=self._format_heatmap_tooltip,
            empty_message="No study activity recorded yet.",
        )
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

        # Last 7 days combined / sets chart
        self.weekly_chart = CombinedWeeklyBarChart(width=inner, scope=self.scope)
        self.weekly_card = _section_card("Last 7 days", self.weekly_chart, width=width)

        # Global sets mastery card (All + Sets)
        self.global_mastery_subtitle = ft.Text("", size=12, color=_MUTED_COLOR)
        self.global_mastery_chart = SetMasteryDonutChart(
            width=inner,
            empty_hint="Create or import a learning set to track overall mastery.",
        )
        self.global_mastery_card = _section_card(
            ft.Column(
                [
                    ft.Text("All sets mastery", size=16, weight=ft.FontWeight.BOLD),
                    self.global_mastery_subtitle,
                ],
                spacing=2,
                tight=True,
            ),
            self.global_mastery_chart,
            width=width,
        )

        # Global sets accuracy card (Sets)
        self.global_accuracy_chart = SetAccuracyBar(width=inner)
        self.global_accuracy_card = _section_card(
            "Overall accuracy",
            self.global_accuracy_chart,
            width=width,
        )

        # SRS-specific cards (SRS)
        self.maturity_chart = MaturityDonutChart(width=inner)
        self.maturity_card = _section_card("Card maturity", self.maturity_chart, width=width)

        self.retention_chart = RetentionSummaryBar(width=inner)
        self.retention_card = _section_card("Retention (last 30 days)", self.retention_chart, width=width)

        self.forecast_chart = ForecastBarChart(width=inner)
        self.forecast_card = _section_card("14-day forecast", self.forecast_chart, width=width)

        self.controls = [
            ft.Container(height=8),
            self.scope_row,
            self.consistency_card,
            self.weekly_card,
            self.global_mastery_card,
            self.global_accuracy_card,
            self.maturity_card,
            self.retention_card,
            self.forecast_card,
            ft.Container(height=24),
        ]

        self.refresh_content()

    def _make_scope_handler(self, target_scope: str):
        def _handler(_e=None):
            self.set_scope(target_scope)

        return _handler

    def set_scope(self, scope: str) -> None:
        if scope not in {SCOPE_ALL, SCOPE_SETS, SCOPE_SRS}:
            return
        self.scope = scope
        for key, chip in self.scope_chips.items():
            chip.selected = key == self.scope
        self.refresh_content()

    def _get_page(self):
        if control_is_on_page(self):
            return self.page
        return self._app_page or AppSession.get_page()

    def _sync_consistency_title(self) -> None:
        self.consistency_title.value = f"Consistency ({self.heatmap_chart.visible_weeks} weeks)"

    def _format_heatmap_tooltip(self, entry: HeatmapDay) -> str:
        date_str = entry.day.strftime("%b %d, %Y")
        combined: CombinedHeatmapDay | None = self._combined_by_day.get(entry.day)
        if combined is None:
            return f"{date_str}: {entry.count}"
        if self.scope == SCOPE_SETS:
            noun = "check" if combined.learning_checks == 1 else "checks"
            return f"{date_str}: {combined.learning_checks} learning {noun}"
        if self.scope == SCOPE_SRS:
            noun = "card" if combined.srs_reviews == 1 else "cards"
            return f"{date_str}: {combined.srs_reviews} SRS {noun}"
        return (
            f"{date_str}: {combined.learning_checks} learning checks · "
            f"{combined.srs_reviews} SRS cards"
        )

    def _sync_card_visibility(self) -> None:
        self.weekly_card.visible = self.scope in {SCOPE_ALL, SCOPE_SETS}
        self.global_mastery_card.visible = self.scope in {SCOPE_ALL, SCOPE_SETS}
        self.global_accuracy_card.visible = self.scope == SCOPE_SETS
        is_srs = self.scope == SCOPE_SRS
        self.maturity_card.visible = is_srs
        self.retention_card.visible = is_srs
        self.forecast_card.visible = is_srs

    def refresh_content(self) -> None:
        stats = get_combined_activity_stats(
            scope=self.scope,
            heatmap_weeks=ActivityHeatmap.MAX_WEEKS,
        )
        self._last_stats = stats
        self._combined_by_day = {d.day: d for d in stats.heatmap_days}

        colors = learning_palette()
        all_dot = ft.Colors.INDIGO_300 if colors["known"] == ft.Colors.TEAL_400 else ft.Colors.INDIGO_600
        dot_map = {
            SCOPE_ALL: all_dot,
            SCOPE_SETS: colors["sets"],
            SCOPE_SRS: colors["srs"],
        }
        for key, chip in self.scope_chips.items():
            chip.selected = key == self.scope
            if isinstance(chip.leading, ft.Container):
                chip.leading.bgcolor = dot_map[key]

        self.current_streak_value.value = f"{stats.current_streak}d"
        self.longest_streak_value.value = f"{stats.longest_streak}d"
        self.active_days_value.value = f"{stats.active_days_30d} / 30"

        heatmap_days = tuple(d.to_heatmap_day(self.scope) for d in stats.heatmap_days)
        heatmap_palette = "blue" if self.scope == SCOPE_SETS else "teal"
        self.heatmap_chart.set_data(
            heatmap_days,
            palette=heatmap_palette,
            tooltip_formatter=self._format_heatmap_tooltip,
        )
        self._sync_consistency_title()

        self.weekly_chart.set_data(stats.weekly_days, scope=self.scope)

        gl = stats.global_learning
        set_noun = "set" if gl.sets_count == 1 else "sets"
        card_noun = "card" if gl.total_cards == 1 else "cards"
        self.global_mastery_subtitle.value = (
            f"{gl.sets_count} {set_noun} · {gl.total_cards} {card_noun}"
        )
        self.global_mastery_chart.set_data(gl.mastery)
        self.global_accuracy_chart.set_data(gl.accuracy, sessions_count=gl.total_sessions)

        rs = stats.review_stats
        self.maturity_chart.set_data(rs.maturity)
        self.retention_chart.set_data(rs.retention_30d)
        self.forecast_chart.set_data(
            rs.forecast_days,
            daily_review_limit=rs.daily_review_limit,
            upcoming_new_total=rs.upcoming_new_total,
        )

        self._sync_card_visibility()
        self.update_if_mounted()

    def apply_layout(self, metrics: LayoutMetrics | None = None) -> None:
        metrics = self.resolve_layout_metrics(metrics)
        width = metrics.settings_width
        inner = max(0, width - 2 * _CARD_PADDING)
        self._content_width = width

        self.scope_row.width = width
        for card in (
            self.consistency_card,
            self.weekly_card,
            self.global_mastery_card,
            self.global_accuracy_card,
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
        self.weekly_chart.set_width(inner)
        self.global_mastery_chart.set_width(inner)
        self.global_accuracy_chart.set_width(inner)
        self.maturity_chart.set_width(inner)
        self.retention_chart.set_width(inner)
        self.forecast_chart.set_width(inner)
        self.update_if_mounted()
