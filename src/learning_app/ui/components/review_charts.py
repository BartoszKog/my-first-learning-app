"""Reusable Flet 1.1.2 chart components for SRS flashcard progress and statistics."""

from __future__ import annotations

import math
from datetime import timedelta

import flet as ft
import flet.canvas as cv

from learning_app.data.review_service import (
    CardMaturityStats,
    DailyActivityPoint,
    ForecastDay,
    HeatmapDay,
    RetentionStats,
)
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.layout_host import control_is_on_page


def _palette() -> dict[str, str]:
    dark = AppTheme.is_dark_mode()
    return {
        "again": ft.Colors.RED_400 if dark else ft.Colors.RED_600,
        "hard": ft.Colors.ORANGE_400 if dark else ft.Colors.ORANGE_700,
        "good": ft.Colors.TEAL_400 if dark else ft.Colors.TEAL_600,
        "easy": ft.Colors.GREEN_400 if dark else ft.Colors.GREEN_600,
        "new": ft.Colors.BLUE_400 if dark else ft.Colors.BLUE_600,
        "review": ft.Colors.TEAL_400 if dark else ft.Colors.TEAL_700,
        "young": ft.Colors.AMBER_400 if dark else ft.Colors.ORANGE_600,
        "mature": ft.Colors.TEAL_400 if dark else ft.Colors.TEAL_700,
        "due_border": ft.Colors.TEAL_300 if dark else ft.Colors.TEAL_700,
        "due_fill": ft.Colors.with_opacity(0.22, ft.Colors.TEAL_400 if dark else ft.Colors.TEAL_600),
        "new_forecast_border": ft.Colors.BLUE_300 if dark else ft.Colors.BLUE_700,
        "new_forecast_fill": ft.Colors.with_opacity(0.22, ft.Colors.BLUE_400 if dark else ft.Colors.BLUE_600),
        "warn": ft.Colors.AMBER_300 if dark else ft.Colors.ORANGE_800,
        "warn_fill": ft.Colors.with_opacity(0.22, ft.Colors.AMBER_400 if dark else ft.Colors.ORANGE_700),
        "muted": ft.Colors.BLUE_GREY_400 if dark else ft.Colors.BLUE_GREY_600,
        "empty_bar": ft.Colors.BLUE_GREY_800 if dark else ft.Colors.BLUE_GREY_200,
        "cap_line": ft.Colors.with_opacity(0.55, ft.Colors.AMBER_300 if dark else ft.Colors.ORANGE_800),
        "today_accent": ft.Colors.TEAL_300 if dark else ft.Colors.TEAL_700,
        "heat_0": ft.Colors.with_opacity(0.30, ft.Colors.BLUE_GREY_700) if dark else ft.Colors.BLUE_GREY_100,
        "heat_1": ft.Colors.TEAL_900 if dark else ft.Colors.TEAL_100,
        "heat_2": ft.Colors.TEAL_700 if dark else ft.Colors.TEAL_300,
        "heat_3": ft.Colors.TEAL_500,
        "heat_4": ft.Colors.TEAL_300 if dark else ft.Colors.TEAL_700,
        "heat_blue_1": ft.Colors.BLUE_900 if dark else ft.Colors.BLUE_100,
        "heat_blue_2": ft.Colors.BLUE_700 if dark else ft.Colors.BLUE_300,
        "heat_blue_3": ft.Colors.BLUE_500,
        "heat_blue_4": ft.Colors.BLUE_300 if dark else ft.Colors.BLUE_700,
    }


def _legend_item(color: str, label: str, *, outlined: bool = False, fill_color: str | None = None) -> ft.Row:
    swatch = ft.Container(
        width=9,
        height=9,
        border_radius=2,
        bgcolor=fill_color if outlined else color,
        border=ft.Border.all(1.5, color) if outlined else None,
    )
    return ft.Row(
        [swatch, ft.Text(label, size=11, color=_palette()["muted"])],
        spacing=4,
        tight=True,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


def _scale_segment_heights(
    segments: list[tuple[int, str]],
    scale_max: int,
    max_height: float,
    min_segment_height: float = 3.0,
) -> list[tuple[float, str]]:
    """Convert non-zero segment counts into pixel heights bounded by ``max_height``.

    Preserves ``target_total_h`` by reclaiming pixels from taller segments when
    small non-zero segments are lifted to ``min_segment_height``, keeping every
    segment at or above the floor while preserving monotonicity and Cap bounds.
    """
    non_zero = [(val, col) for val, col in segments if val > 0]
    if not non_zero or scale_max <= 0 or max_height <= 0:
        return []
    count = len(non_zero)
    effective_min = min(max(0.0, min_segment_height), max_height / count)
    total_val = sum(val for val, _ in non_zero)
    target_total_h = max(
        effective_min * count,
        min(max_height, (total_val / scale_max) * max_height),
    )

    heights = [0.0] * count
    remaining = list(range(count))
    remaining_h = target_total_h
    while remaining:
        remaining_val = sum(non_zero[idx][0] for idx in remaining)
        if remaining_h <= effective_min * len(remaining) + 1e-12:
            equal_share = remaining_h / len(remaining)
            for idx in remaining:
                heights[idx] = equal_share
            break
        under = [
            idx
            for idx in remaining
            if (non_zero[idx][0] / remaining_val) * remaining_h < effective_min
        ]
        if not under:
            for idx in remaining:
                heights[idx] = (non_zero[idx][0] / remaining_val) * remaining_h
            break
        under_set = set(under)
        for idx in under:
            heights[idx] = effective_min
        remaining_h -= effective_min * len(under)
        remaining = [idx for idx in remaining if idx not in under_set]

    return [(h, col) for h, (_, col) in zip(heights, non_zero)]


def _safe_update(control: ft.Control) -> None:
    if control_is_on_page(control):
        control.update()


class WeeklyReviewBarChart(ft.Column):
    """7-bar chart (5 past days + Today + Tomorrow due) with Ratings / New & Review toggle."""

    MODE_RATINGS = "ratings"
    MODE_TYPE = "type"

    _BAR_MAX_HEIGHT = 88.0
    _TOP_LABEL_HEIGHT = 16.0
    _MAX_PLOT_WIDTH = 360.0
    _MIN_SLOT_WIDTH_FOR_CAP_TAIL = 34.0
    _CAP_LABEL_CHAR_PX = 5.4
    _CAP_TAIL_PADDING_PX = 10.0

    def __init__(
        self,
        bars: tuple[DailyActivityPoint, ...] = (),
        *,
        daily_review_limit: int = 50,
        mode: str = MODE_RATINGS,
        width: float = 312,
    ):
        super().__init__()
        self._bars: tuple[DailyActivityPoint, ...] = tuple(bars)
        self._daily_review_limit: int = max(0, int(daily_review_limit))
        self.mode: str = mode if mode in {self.MODE_RATINGS, self.MODE_TYPE} else self.MODE_RATINGS
        self._chart_width: float = max(120.0, float(width))

        self.spacing = 8
        self.tight = True
        self.width = self._chart_width

        self.mode_chips: dict[str, ft.Chip] = {
            self.MODE_RATINGS: ft.Chip(
                label=ft.Text("Ratings", size=11),
                selected=(self.mode == self.MODE_RATINGS),
                on_select=self._make_mode_handler(self.MODE_RATINGS),
            ),
            self.MODE_TYPE: ft.Chip(
                label=ft.Text("New / Review", size=11),
                selected=(self.mode == self.MODE_TYPE),
                on_select=self._make_mode_handler(self.MODE_TYPE),
            ),
        }
        self.mode_row = ft.Row(
            controls=list(self.mode_chips.values()),
            spacing=8,
            wrap=True,
            width=self._chart_width,
        )
        self.plot_holder = ft.Container(width=self._chart_width)
        self.legend_row = ft.Row(
            wrap=True,
            spacing=10,
            run_spacing=4,
            alignment=ft.MainAxisAlignment.CENTER,
            width=self._chart_width,
        )
        self.empty_hint = ft.Text(
            "Complete a review session to see your daily activity here.",
            size=12,
            visible=False,
        )
        self.controls = [
            self.mode_row,
            self.plot_holder,
            self.legend_row,
            self.empty_hint,
        ]
        self._rebuild()

    def _make_mode_handler(self, target_mode: str):
        def _handler(_e=None):
            self.set_mode(target_mode)

        return _handler

    def set_mode(self, mode: str) -> None:
        if mode not in {self.MODE_RATINGS, self.MODE_TYPE}:
            return
        self.mode = mode
        for key, chip in self.mode_chips.items():
            chip.selected = key == self.mode
        self._rebuild()
        _safe_update(self)

    def set_data(
        self,
        bars: tuple[DailyActivityPoint, ...],
        *,
        daily_review_limit: int,
    ) -> None:
        self._bars = tuple(bars)
        self._daily_review_limit = max(0, int(daily_review_limit))
        self._rebuild()
        _safe_update(self)

    def set_width(self, width: float) -> None:
        resolved = max(120.0, float(width))
        if abs(resolved - self._chart_width) < 0.5:
            return
        self._chart_width = resolved
        self.width = resolved
        self.mode_row.width = resolved
        self.plot_holder.width = resolved
        self.legend_row.width = resolved
        self._rebuild()
        _safe_update(self)

    def _bar_value(self, point: DailyActivityPoint) -> int:
        if point.is_tomorrow:
            return point.due_forecast + point.new_forecast
        if self.mode == self.MODE_TYPE:
            return point.cards_total
        return point.ratings_total

    def _bar_tooltip(self, point: DailyActivityPoint) -> str:
        date_str = point.day.strftime("%b %d")
        if point.is_tomorrow:
            cap_note = (
                f" / {self._daily_review_limit} daily limit"
                if self._daily_review_limit > 0
                else ""
            )
            if point.new_forecast > 0:
                total = point.due_forecast + point.new_forecast
                return (
                    f"Tomorrow ({date_str})\n"
                    f"Due: {point.due_forecast} · Planned new: {point.new_forecast} "
                    f"(Total: {total}{cap_note})"
                )
            return f"Tomorrow ({date_str})\nDue: {point.due_forecast}{cap_note}"
        prefix = "Today" if point.is_today else point.day.strftime("%a")
        if self.mode == self.MODE_TYPE:
            noun = "card" if point.cards_total == 1 else "cards"
            return (
                f"{prefix} ({date_str})\n"
                f"{point.cards_total} {noun}: {point.new_cards} new · {point.review_cards} review"
            )
        noun = "rating" if point.ratings_total == 1 else "ratings"
        return (
            f"{prefix} ({date_str})\n"
            f"{point.ratings_total} {noun}: "
            f"Again {point.again_count} · Hard {point.hard_count} · "
            f"Good {point.good_count} · Easy {point.easy_count}"
        )

    def _resolve_cap_plot_layout(
        self,
        bar_count: int,
        *,
        show_cap_line: bool,
        cap_label: str,
    ) -> tuple[float, float, float]:
        """Return ``(bars_width, left_balance, cap_tail)`` for the bar plot area."""
        base_width = min(self._chart_width, self._MAX_PLOT_WIDTH)
        if not show_cap_line:
            return base_width, 0.0, 0.0

        cap_tail_needed = max(
            36.0,
            len(cap_label) * self._CAP_LABEL_CHAR_PX + self._CAP_TAIL_PADDING_PX,
        )
        min_bars_width = max(120.0, bar_count * self._MIN_SLOT_WIDTH_FOR_CAP_TAIL)
        available_bars = self._chart_width - 2.0 * cap_tail_needed
        if available_bars >= min_bars_width:
            bars_width = min(self._MAX_PLOT_WIDTH, available_bars)
            return bars_width, cap_tail_needed, cap_tail_needed

        return base_width, 0.0, 0.0

    @classmethod
    def _bar_reaches_cap_label(
        cls,
        value: int,
        scale_max: int,
        cap_label_bottom: float,
    ) -> bool:
        if value <= 0 or scale_max <= 0:
            return False
        bar_h = (value / scale_max) * cls._BAR_MAX_HEIGHT
        return (bar_h + cls._TOP_LABEL_HEIGHT) > cap_label_bottom

    def _rebuild(self) -> None:
        colors = _palette()
        for key, chip in self.mode_chips.items():
            chip.selected = key == self.mode

        bars = self._bars
        if not bars:
            self.plot_holder.content = None
            self.legend_row.controls = []
            self.empty_hint.color = colors["muted"]
            self.empty_hint.visible = True
            return

        values = [self._bar_value(p) for p in bars]
        max_val = max(values, default=0)
        has_any_activity = any(v > 0 for v in values)

        show_cap_line = (
            self.mode == self.MODE_TYPE
            and self._daily_review_limit > 0
            and max_val >= self._daily_review_limit * 0.4
        )
        scale_max = max(
            max_val,
            self._daily_review_limit if show_cap_line else 1,
            1,
        )

        bar_count = len(bars)
        cap_label = f"Cap {self._daily_review_limit}"
        bars_width, left_balance, cap_tail = self._resolve_cap_plot_layout(
            bar_count,
            show_cap_line=show_cap_line,
            cap_label=cap_label,
        )
        total_width = left_balance + bars_width + cap_tail
        slot_width = bars_width / max(bar_count, 1)
        bar_width = max(14.0, min(30.0, slot_width - 10.0))
        stage_height = self._BAR_MAX_HEIGHT + self._TOP_LABEL_HEIGHT

        bar_columns: list[ft.Control] = []
        label_cells: list[ft.Control] = []

        for point, val in zip(bars, values):
            if point.is_tomorrow:
                over_cap = (
                    self._daily_review_limit > 0
                    and point.due_forecast > self._daily_review_limit
                )
                due_border = colors["warn"] if over_cap else colors["due_border"]
                due_fill = colors["warn_fill"] if over_cap else colors["due_fill"]
                tomorrow_segments = [
                    (point.new_forecast, colors["new_forecast_fill"], colors["new_forecast_border"]),
                    (point.due_forecast, due_fill, due_border),
                ]
                scaled_tom = _scale_segment_heights(
                    [(seg_val, seg_fill) for seg_val, seg_fill, _ in tomorrow_segments],
                    scale_max,
                    self._BAR_MAX_HEIGHT,
                    min_segment_height=4.0,
                )
                non_zero_borders = [
                    seg_border for seg_val, _, seg_border in tomorrow_segments if seg_val > 0
                ]
                if scaled_tom:
                    tom_controls: list[ft.Control] = []
                    for idx, ((seg_h, seg_fill), seg_border) in enumerate(
                        zip(scaled_tom, non_zero_borders)
                    ):
                        tom_controls.append(
                            ft.Container(
                                width=bar_width,
                                height=seg_h,
                                bgcolor=seg_fill,
                                border=ft.Border.all(1.5, seg_border),
                                border_radius=(
                                    ft.BorderRadius.only(top_left=4, top_right=4)
                                    if idx == 0
                                    else None
                                ),
                            )
                        )
                    bar_visual: ft.Control = (
                        tom_controls[0]
                        if len(tom_controls) == 1
                        else ft.Column(
                            controls=tom_controls,
                            spacing=0,
                            tight=True,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        )
                    )
                else:
                    bar_visual = ft.Container(
                        width=bar_width,
                        height=3,
                        bgcolor=colors["empty_bar"],
                        border_radius=2,
                    )
            else:
                if self.mode == self.MODE_TYPE:
                    # Top-to-bottom stack: New on top, Review on bottom
                    segments = [
                        (point.new_cards, colors["new"]),
                        (point.review_cards, colors["review"]),
                    ]
                else:
                    # Top-to-bottom stack: Again, Hard, Good, Easy
                    segments = [
                        (point.again_count, colors["again"]),
                        (point.hard_count, colors["hard"]),
                        (point.good_count, colors["good"]),
                        (point.easy_count, colors["easy"]),
                    ]
                scaled = _scale_segment_heights(segments, scale_max, self._BAR_MAX_HEIGHT)
                if scaled:
                    seg_controls: list[ft.Control] = []
                    for idx, (seg_h, seg_color) in enumerate(scaled):
                        seg_controls.append(
                            ft.Container(
                                width=bar_width,
                                height=seg_h,
                                bgcolor=seg_color,
                                border_radius=(
                                    ft.BorderRadius.only(top_left=4, top_right=4)
                                    if idx == 0
                                    else None
                                ),
                            )
                        )
                    bar_visual = ft.Column(
                        controls=seg_controls,
                        spacing=0,
                        tight=True,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    )
                else:
                    bar_visual = ft.Container(
                        width=bar_width,
                        height=3,
                        bgcolor=colors["empty_bar"],
                        border_radius=2,
                    )

            count_color = (
                colors["warn"]
                if (
                    point.is_tomorrow
                    and self._daily_review_limit > 0
                    and point.due_forecast > self._daily_review_limit
                )
                else colors["muted"]
            )
            count_text = ft.Text(
                str(val) if val > 0 else "",
                size=10,
                color=count_color,
                text_align=ft.TextAlign.CENTER,
                max_lines=1,
                no_wrap=True,
            )

            col = ft.Container(
                content=ft.Column(
                    controls=[count_text, bar_visual],
                    spacing=2,
                    alignment=ft.MainAxisAlignment.END,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                height=stage_height,
                expand=True,
                tooltip=self._bar_tooltip(point),
            )
            bar_columns.append(col)

            if point.is_today:
                lbl_text = "Today"
                lbl_color = colors["today_accent"]
                lbl_weight = ft.FontWeight.BOLD
            elif point.is_tomorrow:
                lbl_text = "Tom."
                over_cap = (
                    self._daily_review_limit > 0
                    and point.due_forecast > self._daily_review_limit
                )
                lbl_color = colors["warn"] if over_cap else colors["muted"]
                lbl_weight = ft.FontWeight.W_600 if over_cap else ft.FontWeight.NORMAL
            else:
                lbl_text = point.day.strftime("%a")
                lbl_color = colors["muted"]
                lbl_weight = ft.FontWeight.NORMAL

            label_cells.append(
                ft.Container(
                    content=ft.Text(
                        lbl_text,
                        size=11,
                        color=lbl_color,
                        weight=lbl_weight,
                        text_align=ft.TextAlign.CENTER,
                        max_lines=1,
                        no_wrap=True,
                    ),
                    expand=True,
                )
            )

        stack_layers: list[ft.Control] = []
        if show_cap_line:
            cap_bottom = (self._daily_review_limit / scale_max) * self._BAR_MAX_HEIGHT
            cap_label_bottom = min(stage_height - 14, cap_bottom + 2)
            stack_layers.append(
                ft.Container(
                    left=0,
                    right=0,
                    bottom=cap_bottom,
                    height=1,
                    bgcolor=colors["cap_line"],
                )
            )
            cap_text = ft.Text(
                cap_label,
                size=9,
                color=colors["warn"],
                max_lines=1,
                no_wrap=True,
            )
            if cap_tail > 0:
                cap_label_box = ft.Container(
                    right=0,
                    bottom=cap_label_bottom,
                    content=cap_text,
                )
            else:
                right_collides = self._bar_reaches_cap_label(
                    values[-1], scale_max, cap_label_bottom
                )
                left_collides = self._bar_reaches_cap_label(
                    values[0], scale_max, cap_label_bottom
                )
                if not right_collides:
                    cap_label_box = ft.Container(
                        right=0,
                        bottom=cap_label_bottom,
                        content=cap_text,
                    )
                elif not left_collides:
                    cap_label_box = ft.Container(
                        left=0,
                        bottom=cap_label_bottom,
                        content=cap_text,
                    )
                else:
                    cap_label_box = ft.Container(
                        right=0,
                        bottom=max(2.0, cap_bottom - 13.0),
                        content=cap_text,
                    )
            stack_layers.append(cap_label_box)

        stack_layers.append(
            ft.Row(
                controls=bar_columns,
                spacing=0,
                vertical_alignment=ft.CrossAxisAlignment.END,
                width=bars_width,
                left=left_balance,
                bottom=0,
            )
        )

        label_row = ft.Row(
            controls=label_cells,
            spacing=0,
            width=bars_width,
        )
        labels_layer: ft.Control = (
            ft.Container(
                content=label_row,
                width=total_width,
                padding=ft.Padding.only(left=left_balance, right=cap_tail),
            )
            if (left_balance > 0 or cap_tail > 0)
            else label_row
        )

        self.plot_holder.content = ft.Container(
            width=self._chart_width,
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                controls=[
                    ft.Stack(
                        controls=stack_layers,
                        width=total_width,
                        height=stage_height,
                    ),
                    labels_layer,
                ],
                spacing=4,
                tight=True,
                width=total_width,
            ),
        )

        has_new_forecast = any(p.is_tomorrow and p.new_forecast > 0 for p in bars)
        if self.mode == self.MODE_TYPE:
            legend_controls = [
                _legend_item(colors["new"], "New"),
                _legend_item(colors["review"], "Review"),
                _legend_item(colors["due_border"], "Due", outlined=True, fill_color=colors["due_fill"]),
            ]
        else:
            legend_controls = [
                _legend_item(colors["again"], "Again"),
                _legend_item(colors["hard"], "Hard"),
                _legend_item(colors["good"], "Good"),
                _legend_item(colors["easy"], "Easy"),
                _legend_item(colors["due_border"], "Due", outlined=True, fill_color=colors["due_fill"]),
            ]
        if has_new_forecast:
            legend_controls.append(
                _legend_item(
                    colors["new_forecast_border"],
                    "Planned new",
                    outlined=True,
                    fill_color=colors["new_forecast_fill"],
                )
            )
        self.legend_row.controls = legend_controls

        self.empty_hint.color = colors["muted"]
        self.empty_hint.visible = not has_any_activity


class MaturityDonutChart(ft.Column):
    """Donut chart showing New / Young (1-20d) / Mature (21d+) active card distribution."""

    _RING_SIZE = 116.0
    _STROKE_WIDTH = 16.0
    _MAX_CONTENT_WIDTH = 340.0
    _STACK_WIDTH_THRESHOLD = 280.0
    _MAX_STACKED_LEGEND_WIDTH = 196.0

    def __init__(self, maturity: CardMaturityStats | None = None, *, width: float = 312):
        super().__init__()
        self._maturity = maturity or CardMaturityStats()
        self._chart_width = max(120.0, float(width))
        self.spacing = 8
        self.tight = True
        self.width = self._chart_width
        self._body = ft.Container(width=self._chart_width)
        self.controls = [self._body]
        self._rebuild()

    def set_data(self, maturity: CardMaturityStats) -> None:
        self._maturity = maturity
        self._rebuild()
        _safe_update(self)

    def set_width(self, width: float) -> None:
        resolved = max(120.0, float(width))
        if abs(resolved - self._chart_width) < 0.5:
            return
        self._chart_width = resolved
        self.width = resolved
        self._body.width = resolved
        self._rebuild()
        _safe_update(self)

    def _rebuild(self) -> None:
        colors = _palette()
        m = self._maturity
        total = m.total_active
        pad = self._STROKE_WIDTH / 2 + 2
        arc_box = self._RING_SIZE - 2 * pad

        shapes: list[cv.Shape] = []
        if total <= 0:
            shapes.append(
                cv.Arc(
                    x=pad,
                    y=pad,
                    width=arc_box,
                    height=arc_box,
                    start_angle=-math.pi / 2,
                    sweep_angle=2 * math.pi,
                    use_center=False,
                    paint=ft.Paint(
                        color=colors["empty_bar"],
                        stroke_width=self._STROKE_WIDTH,
                        style=ft.PaintingStyle.STROKE,
                        stroke_cap=ft.StrokeCap.BUTT,
                    ),
                )
            )
        else:
            slices = (
                (m.mature_count, colors["mature"]),
                (m.young_count, colors["young"]),
                (m.new_count, colors["new"]),
            )
            start = -math.pi / 2
            for count, color in slices:
                if count <= 0:
                    continue
                sweep = (count / total) * (2 * math.pi)
                shapes.append(
                    cv.Arc(
                        x=pad,
                        y=pad,
                        width=arc_box,
                        height=arc_box,
                        start_angle=start,
                        sweep_angle=sweep,
                        use_center=False,
                        paint=ft.Paint(
                            color=color,
                            stroke_width=self._STROKE_WIDTH,
                            style=ft.PaintingStyle.STROKE,
                            stroke_cap=ft.StrokeCap.BUTT,
                        ),
                    )
                )
                start += sweep

        donut = ft.Stack(
            width=self._RING_SIZE,
            height=self._RING_SIZE,
            controls=[
                cv.Canvas(shapes=shapes, width=self._RING_SIZE, height=self._RING_SIZE),
                ft.Container(
                    width=self._RING_SIZE,
                    height=self._RING_SIZE,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Column(
                        [
                            ft.Text(str(total), size=20, weight=ft.FontWeight.BOLD),
                            ft.Text("active", size=11, color=colors["muted"]),
                        ],
                        spacing=0,
                        tight=True,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                ),
            ],
        )

        def _pct(val: int) -> str:
            if total <= 0:
                return "0%"
            return f"{round((val / total) * 100)}%"

        legend_specs = (
            (colors["mature"], "Mature (21d+)", m.mature_count),
            (colors["young"], "Young (1-20d)", m.young_count),
            (colors["new"], "New", m.new_count),
        )
        legend_rows: list[ft.Control] = []
        for color, label, count in legend_specs:
            legend_rows.append(
                ft.Row(
                    [
                        ft.Container(width=10, height=10, border_radius=3, bgcolor=color),
                        ft.Text(label, size=13, expand=True),
                        ft.Text(
                            f"{count} ({_pct(count)})",
                            size=12,
                            color=colors["muted"],
                            weight=ft.FontWeight.W_600,
                            max_lines=1,
                            no_wrap=True,
                        ),
                    ],
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                )
            )

        content_width = min(self._chart_width, self._MAX_CONTENT_WIDTH)
        if self._chart_width < self._STACK_WIDTH_THRESHOLD:
            stacked_legend_width = min(content_width, self._MAX_STACKED_LEGEND_WIDTH)
            chart_layout: ft.Control = ft.Column(
                [
                    donut,
                    ft.Column(
                        legend_rows,
                        spacing=6,
                        tight=True,
                        width=stacked_legend_width,
                    ),
                ],
                spacing=12,
                tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                width=content_width,
            )
        else:
            chart_layout = ft.Row(
                [
                    donut,
                    ft.Column(legend_rows, spacing=8, expand=True),
                ],
                spacing=16,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                width=content_width,
            )

        content_controls: list[ft.Control] = [
            ft.Container(
                width=self._chart_width,
                alignment=ft.Alignment.CENTER,
                content=chart_layout,
            )
        ]
        if total <= 0:
            content_controls.append(
                ft.Text(
                    "Mark words as Known in learning sets to add flashcards to reviews.",
                    size=12,
                    color=colors["muted"],
                )
            )
        self._body.content = ft.Column(content_controls, spacing=8, tight=True)


class ActivityHeatmap(ft.Column):
    """Responsive Mon-Sun review consistency grid (12+ weeks in 3-week steps)."""

    MIN_WEEKS = 12
    MAX_WEEKS = 36
    WEEK_STEP = 3
    _DAY_LABEL_WIDTH = 24.0
    _GAP = 3.0
    _TARGET_CELL_SIZE = 16.0
    _ESTIMATED_MONTH_LABEL_WIDTH = 24.0
    _MIN_MONTH_LABEL_GAP = 4.0

    def __init__(
        self,
        days: tuple[HeatmapDay, ...] = (),
        *,
        width: float = 312,
        palette: str = "teal",
        tooltip_formatter=None,
        empty_message: str = "No review activity recorded yet.",
    ):
        super().__init__()
        self._days = tuple(days)
        self._chart_width = max(140.0, float(width))
        self._palette_name = palette if palette in {"teal", "blue"} else "teal"
        self._tooltip_formatter = tooltip_formatter
        self._empty_message = empty_message
        self.visible_weeks: int = self.weeks_for_width(self._chart_width)
        self.spacing = 6
        self.tight = True
        self.width = self._chart_width
        self._body = ft.Container(width=self._chart_width)
        self.controls = [self._body]
        self._rebuild()

    @classmethod
    def weeks_for_width(cls, width: float) -> int:
        """Return visible heatmap weeks (12 + 3*k) that fit comfortably in ``width``."""
        available = max(0.0, float(width) - cls._DAY_LABEL_WIDTH - 4.0)
        max_fitting = int((available + cls._GAP) // (cls._TARGET_CELL_SIZE + cls._GAP))
        if max_fitting <= cls.MIN_WEEKS:
            return cls.MIN_WEEKS
        extra_steps = (max_fitting - cls.MIN_WEEKS) // cls.WEEK_STEP
        return min(cls.MAX_WEEKS, cls.MIN_WEEKS + extra_steps * cls.WEEK_STEP)

    def set_data(
        self,
        days: tuple[HeatmapDay, ...],
        *,
        palette: str | None = None,
        tooltip_formatter=None,
        empty_message: str | None = None,
    ) -> None:
        self._days = tuple(days)
        if palette in {"teal", "blue"}:
            self._palette_name = palette
        if tooltip_formatter is not None:
            self._tooltip_formatter = tooltip_formatter
        if empty_message is not None:
            self._empty_message = empty_message
        self._rebuild()
        _safe_update(self)

    def set_width(self, width: float) -> None:
        resolved = max(140.0, float(width))
        if abs(resolved - self._chart_width) < 0.5:
            return
        self._chart_width = resolved
        self.width = resolved
        self._body.width = resolved
        self._rebuild()
        _safe_update(self)

    @staticmethod
    def _level_for_count(count: int, max_count: int) -> int:
        if count <= 0:
            return 0
        scale = max(max_count, 4)
        ratio = count / scale
        if ratio <= 0.25:
            return 1
        if ratio <= 0.50:
            return 2
        if ratio <= 0.75:
            return 3
        return 4

    def _rebuild(self) -> None:
        colors = _palette()
        if not self._days:
            self.visible_weeks = self.weeks_for_width(self._chart_width)
            self._body.content = ft.Text(
                self._empty_message,
                size=12,
                color=colors["muted"],
            )
            return

        data_first_day = self._days[0].day
        data_first_monday = data_first_day - timedelta(days=data_first_day.weekday())
        last_day = self._days[-1].day
        last_week_monday = last_day - timedelta(days=last_day.weekday())
        available_weeks = ((last_week_monday - data_first_monday).days // 7) + 1
        num_weeks = max(1, min(self.weeks_for_width(self._chart_width), available_weeks))
        self.visible_weeks = num_weeks

        grid_monday = last_week_monday - timedelta(weeks=num_weeks - 1)
        visible_days = [d for d in self._days if d.day >= grid_monday]
        max_count = max((d.count for d in visible_days), default=0)

        cell_by_coord: dict[tuple[int, int], HeatmapDay] = {}
        for item in visible_days:
            week_idx = (item.day - grid_monday).days // 7
            row_idx = item.day.weekday()
            cell_by_coord[(week_idx, row_idx)] = item

        available_for_cells = self._chart_width - self._DAY_LABEL_WIDTH - 4
        cell_size = max(
            8.0,
            min(
                self._TARGET_CELL_SIZE,
                (available_for_cells - max(0, num_weeks - 1) * self._GAP) / max(num_weeks, 1),
            ),
        )
        grid_width = (
            self._DAY_LABEL_WIDTH
            + num_weeks * cell_size
            + num_weeks * self._GAP
        )

        if self._palette_name == "blue":
            level_colors = (
                colors["heat_0"],
                colors["heat_blue_1"],
                colors["heat_blue_2"],
                colors["heat_blue_3"],
                colors["heat_blue_4"],
            )
        else:
            level_colors = (
                colors["heat_0"],
                colors["heat_1"],
                colors["heat_2"],
                colors["heat_3"],
                colors["heat_4"],
            )

        # Month headers positioned on a Stack so 3-letter names never clip inside a 16px column
        stack_width = min(grid_width, self._chart_width)
        visible_first_day = visible_days[0].day if visible_days else grid_monday
        month_layers: list[ft.Control] = []
        last_month: int | None = None
        last_label_week = -3
        last_label_right = -1e9
        col_step = cell_size + self._GAP
        for w in range(num_weeks):
            week_ref = max(
                visible_first_day,
                min(grid_monday + timedelta(days=w * 7 + 3), last_day),
            )
            if week_ref.month == last_month:
                continue
            last_month = week_ref.month
            raw_left = self._DAY_LABEL_WIDTH + self._GAP + w * col_step
            overflows_right = (raw_left + self._ESTIMATED_MONTH_LABEL_WIDTH) > stack_width
            effective_left = (
                (stack_width - self._ESTIMATED_MONTH_LABEL_WIDTH)
                if overflows_right
                else raw_left
            )
            if (w - last_label_week < 2) or (
                effective_left < last_label_right + self._MIN_MONTH_LABEL_GAP
            ):
                continue
            last_label_week = w
            last_label_right = effective_left + self._ESTIMATED_MONTH_LABEL_WIDTH
            label_text = ft.Text(
                week_ref.strftime("%b"),
                size=9,
                color=colors["muted"],
                max_lines=1,
                no_wrap=True,
            )
            if overflows_right:
                month_layers.append(
                    ft.Container(
                        right=0,
                        top=0,
                        content=label_text,
                    )
                )
            else:
                month_layers.append(
                    ft.Container(
                        left=raw_left,
                        top=0,
                        content=label_text,
                    )
                )

        day_labels = ("Mon", "", "Wed", "", "Fri", "", "")
        grid_rows: list[ft.Control] = [
            ft.Stack(
                controls=month_layers,
                width=stack_width,
                height=13,
                clip_behavior=ft.ClipBehavior.NONE,
            )
        ]

        for row_idx in range(7):
            row_cells: list[ft.Control] = [
                ft.Container(
                    width=self._DAY_LABEL_WIDTH,
                    height=cell_size,
                    alignment=ft.Alignment.CENTER_LEFT,
                    content=ft.Text(
                        day_labels[row_idx],
                        size=9,
                        color=colors["muted"],
                        max_lines=1,
                        no_wrap=True,
                    ),
                )
            ]
            for w in range(num_weeks):
                entry = cell_by_coord.get((w, row_idx))
                if entry is None:
                    row_cells.append(ft.Container(width=cell_size, height=cell_size))
                    continue
                lvl = self._level_for_count(entry.count, max_count)
                if self._tooltip_formatter is not None:
                    tip = self._tooltip_formatter(entry)
                else:
                    noun = "card" if entry.count == 1 else "cards"
                    tip = f"{entry.day.strftime('%b %d, %Y')}: {entry.count} {noun}"
                row_cells.append(
                    ft.Container(
                        width=cell_size,
                        height=cell_size,
                        bgcolor=level_colors[lvl],
                        border_radius=2,
                        tooltip=tip,
                    )
                )
            grid_rows.append(
                ft.Row(row_cells, spacing=self._GAP, vertical_alignment=ft.CrossAxisAlignment.CENTER)
            )

        legend_squares = [
            ft.Container(width=10, height=10, border_radius=2, bgcolor=c)
            for c in level_colors
        ]
        legend = ft.Row(
            [
                ft.Text("Less", size=10, color=colors["muted"]),
                *legend_squares,
                ft.Text("More", size=10, color=colors["muted"]),
            ],
            spacing=3,
            alignment=ft.MainAxisAlignment.END,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            width=min(grid_width, self._chart_width),
        )
        grid_rows.append(ft.Container(height=2))
        grid_rows.append(legend)

        self._body.content = ft.Container(
            width=self._chart_width,
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                grid_rows,
                spacing=self._GAP,
                tight=True,
                width=min(grid_width, self._chart_width),
            ),
        )


class RetentionSummaryBar(ft.Column):
    """30-day retention percentage and 100% stacked rating distribution bar."""

    def __init__(self, retention: RetentionStats | None = None, *, width: float = 312):
        super().__init__()
        self._retention = retention or RetentionStats(window_days=30)
        self._chart_width = max(120.0, float(width))
        self.spacing = 8
        self.tight = True
        self.width = self._chart_width
        self._body = ft.Container(width=self._chart_width)
        self.controls = [self._body]
        self._rebuild()

    def set_data(self, retention: RetentionStats) -> None:
        self._retention = retention
        self._rebuild()
        _safe_update(self)

    def set_width(self, width: float) -> None:
        resolved = max(120.0, float(width))
        if abs(resolved - self._chart_width) < 0.5:
            return
        self._chart_width = resolved
        self.width = resolved
        self._body.width = resolved
        self._rebuild()
        _safe_update(self)

    def _rebuild(self) -> None:
        colors = _palette()
        r = self._retention
        rate_str = f"{round(r.retention_rate * 100)}%" if r.retention_rate is not None else "—"
        if r.total_reviews > 0:
            noun = "review" if r.total_reviews == 1 else "reviews"
            subtitle = f"{r.total_reviews} {noun} in the last {r.window_days} days"
        else:
            subtitle = f"No reviews in the last {r.window_days} days yet."

        header = ft.Row(
            [
                ft.Column(
                    [
                        ft.Text("Retention rate", size=14, weight=ft.FontWeight.W_600),
                        ft.Text(subtitle, size=12, color=colors["muted"]),
                    ],
                    spacing=2,
                    expand=True,
                ),
                ft.Text(
                    rate_str,
                    size=24,
                    weight=ft.FontWeight.BOLD,
                    color=colors["today_accent"] if r.retention_rate is not None else colors["muted"],
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            width=self._chart_width,
        )

        rating_specs = (
            ("Again", r.again_count, colors["again"]),
            ("Hard", r.hard_count, colors["hard"]),
            ("Good", r.good_count, colors["good"]),
            ("Easy", r.easy_count, colors["easy"]),
        )
        if r.total_reviews > 0:
            segments: list[ft.Control] = []
            for label, count, color in rating_specs:
                if count <= 0:
                    continue
                pct = round((count / r.total_reviews) * 100)
                segments.append(
                    ft.Container(
                        expand=count,
                        height=14,
                        bgcolor=color,
                        tooltip=f"{label}: {count} ({pct}%)",
                    )
                )
            bar_control: ft.Control = ft.Container(
                content=ft.Row(segments, spacing=1),
                width=self._chart_width,
                height=14,
                border_radius=7,
                clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            )
        else:
            bar_control = ft.Container(
                width=self._chart_width,
                height=14,
                bgcolor=colors["empty_bar"],
                border_radius=7,
            )

        breakdown_items: list[ft.Control] = []
        for label, count, color in rating_specs:
            pct = f"{round((count / r.total_reviews) * 100)}%" if r.total_reviews > 0 else "0%"
            breakdown_items.append(_legend_item(color, f"{label}: {count} ({pct})"))

        breakdown_row = ft.Row(
            controls=breakdown_items,
            wrap=True,
            spacing=12,
            run_spacing=4,
            width=self._chart_width,
        )

        self._body.content = ft.Column(
            [header, bar_control, breakdown_row],
            spacing=8,
            tight=True,
            width=self._chart_width,
        )


class ForecastBarChart(ft.Column):
    """14-day upcoming due and planned new card forecast bar chart with daily limit indicator."""

    _BAR_MAX_HEIGHT = 82.0
    _TOP_LABEL_HEIGHT = 15.0
    _MAX_PLOT_WIDTH = 420.0
    _MIN_SLOT_WIDTH_FOR_CAP_TAIL = 20.0
    _CAP_LABEL_CHAR_PX = 5.4
    _CAP_TAIL_PADDING_PX = 10.0
    _CAP_LABEL_HEIGHT = 13.0

    def __init__(
        self,
        forecast_days: tuple[ForecastDay, ...] = (),
        *,
        daily_review_limit: int = 50,
        upcoming_new_total: int = 0,
        width: float = 312,
    ):
        super().__init__()
        self._forecast = tuple(forecast_days)
        self._daily_review_limit = max(0, int(daily_review_limit))
        self._upcoming_new_total = max(0, int(upcoming_new_total))
        self._chart_width = max(140.0, float(width))
        self.spacing = 6
        self.tight = True
        self.width = self._chart_width
        self._body = ft.Container(width=self._chart_width)
        self.controls = [self._body]
        self._rebuild()

    def set_data(
        self,
        forecast_days: tuple[ForecastDay, ...],
        *,
        daily_review_limit: int,
        upcoming_new_total: int = 0,
    ) -> None:
        self._forecast = tuple(forecast_days)
        self._daily_review_limit = max(0, int(daily_review_limit))
        self._upcoming_new_total = max(0, int(upcoming_new_total))
        self._rebuild()
        _safe_update(self)

    def set_width(self, width: float) -> None:
        resolved = max(140.0, float(width))
        if abs(resolved - self._chart_width) < 0.5:
            return
        self._chart_width = resolved
        self.width = resolved
        self._body.width = resolved
        self._rebuild()
        _safe_update(self)

    def _resolve_cap_plot_layout(
        self,
        bar_count: int,
        *,
        show_cap_line: bool,
        cap_label: str,
    ) -> tuple[float, float, float]:
        """Return ``(bars_width, left_balance, cap_tail)`` for the forecast plot area."""
        base_width = min(self._chart_width, self._MAX_PLOT_WIDTH)
        if not show_cap_line:
            return base_width, 0.0, 0.0

        cap_tail_needed = max(
            36.0,
            len(cap_label) * self._CAP_LABEL_CHAR_PX + self._CAP_TAIL_PADDING_PX,
        )
        min_bars_width = max(120.0, bar_count * self._MIN_SLOT_WIDTH_FOR_CAP_TAIL)
        available_bars = self._chart_width - 2.0 * cap_tail_needed
        if available_bars >= min_bars_width:
            bars_width = min(self._MAX_PLOT_WIDTH, available_bars)
            return bars_width, cap_tail_needed, cap_tail_needed

        return base_width, 0.0, 0.0

    def _rebuild(self) -> None:
        colors = _palette()
        days = self._forecast
        if not days:
            self._body.content = ft.Text(
                "No upcoming flashcards scheduled.",
                size=12,
                color=colors["muted"],
            )
            return

        total_due = sum(d.due_count for d in days)
        total_planned_new = sum(d.planned_new_count for d in days)
        max_total = max((d.due_count + d.planned_new_count for d in days), default=0)
        show_cap_line = (
            self._daily_review_limit > 0
            and max_total >= self._daily_review_limit * 0.4
        )
        scale_max = max(max_total, self._daily_review_limit if show_cap_line else 1, 1)

        cap_label = f"Cap {self._daily_review_limit}"
        bars_width, left_balance, cap_tail = self._resolve_cap_plot_layout(
            len(days),
            show_cap_line=show_cap_line,
            cap_label=cap_label,
        )
        total_width = left_balance + bars_width + cap_tail
        slot_w = bars_width / max(len(days), 1)
        bar_w = max(8.0, min(18.0, slot_w - 5.0))
        label_font_size = 8 if slot_w < 20 else 9
        stage_h = self._BAR_MAX_HEIGHT + self._TOP_LABEL_HEIGHT

        bar_cols: list[ft.Control] = []
        x_labels: list[ft.Control] = []
        bar_tops: list[float] = []

        for idx, item in enumerate(days):
            day_total = item.due_count + item.planned_new_count
            over_cap = (
                self._daily_review_limit > 0
                and item.due_count > self._daily_review_limit
            )
            due_color = colors["warn"] if over_cap else colors["good"]
            scaled = _scale_segment_heights(
                [
                    (item.planned_new_count, colors["new_forecast_fill"]),
                    (item.due_count, due_color),
                ],
                scale_max,
                self._BAR_MAX_HEIGHT,
                min_segment_height=4.0,
            )
            bar_tops.append(
                (sum(seg_h for seg_h, _ in scaled) + self._TOP_LABEL_HEIGHT)
                if scaled
                else 3.0
            )
            segment_kinds = [
                kind
                for val, kind in (
                    (item.planned_new_count, "new"),
                    (item.due_count, "due"),
                )
                if val > 0
            ]
            if scaled:
                seg_controls: list[ft.Control] = []
                for seg_idx, ((seg_h, seg_fill), kind) in enumerate(
                    zip(scaled, segment_kinds)
                ):
                    seg_controls.append(
                        ft.Container(
                            width=bar_w,
                            height=seg_h,
                            bgcolor=seg_fill,
                            border=(
                                ft.Border.all(1.5, colors["new_forecast_border"])
                                if kind == "new"
                                else None
                            ),
                            border_radius=(
                                ft.BorderRadius.only(top_left=3, top_right=3)
                                if seg_idx == 0
                                else None
                            ),
                        )
                    )
                bar: ft.Control = (
                    seg_controls[0]
                    if len(seg_controls) == 1
                    else ft.Column(
                        controls=seg_controls,
                        spacing=0,
                        tight=True,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    )
                )
            else:
                bar = ft.Container(
                    width=bar_w,
                    height=3,
                    bgcolor=colors["empty_bar"],
                    border_radius=2,
                )

            day_title = "Tomorrow" if idx == 0 else item.day.strftime("%a, %b %d")
            cap_suffix = (
                f" (over {self._daily_review_limit} cap)"
                if over_cap
                else ""
            )
            if item.planned_new_count > 0:
                tip = (
                    f"{day_title}\n"
                    f"{item.due_count} due · {item.planned_new_count} planned new "
                    f"(Total: {day_total}){cap_suffix}"
                )
            else:
                noun = "card" if item.due_count == 1 else "cards"
                tip = f"{day_title}\n{item.due_count} {noun} due{cap_suffix}"

            bar_cols.append(
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Text(
                                str(day_total) if day_total > 0 else "",
                                size=label_font_size,
                                color=colors["warn"] if over_cap else colors["muted"],
                                text_align=ft.TextAlign.CENTER,
                                max_lines=1,
                                no_wrap=True,
                            ),
                            bar,
                        ],
                        spacing=1,
                        alignment=ft.MainAxisAlignment.END,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    height=stage_h,
                    expand=True,
                    tooltip=tip,
                )
            )

            if idx == 0:
                short_label = "Tom"
            elif item.day.day == 1:
                short_label = item.day.strftime("%b")
            else:
                short_label = str(item.day.day)
            x_labels.append(
                ft.Container(
                    content=ft.Text(
                        short_label,
                        size=label_font_size,
                        color=colors["warn"] if over_cap else colors["muted"],
                        weight=(
                            ft.FontWeight.W_600
                            if idx == 0 or item.day.day == 1
                            else ft.FontWeight.NORMAL
                        ),
                        text_align=ft.TextAlign.CENTER,
                        max_lines=1,
                        no_wrap=True,
                    ),
                    expand=True,
                )
            )

        stack_layers: list[ft.Control] = []
        if show_cap_line:
            cap_bottom = (self._daily_review_limit / scale_max) * self._BAR_MAX_HEIGHT
            cap_label_bottom = min(stage_h - self._CAP_LABEL_HEIGHT, cap_bottom + 2.0)
            stack_layers.append(
                ft.Container(
                    left=0,
                    right=0,
                    bottom=cap_bottom,
                    height=1,
                    bgcolor=colors["cap_line"],
                )
            )
            cap_text = ft.Text(
                cap_label,
                size=9,
                color=colors["warn"],
                max_lines=1,
                no_wrap=True,
            )
            if cap_tail > 0:
                cap_label_box = ft.Container(
                    right=0,
                    bottom=cap_label_bottom,
                    content=cap_text,
                )
            else:
                cap_label_w = max(32.0, len(cap_label) * self._CAP_LABEL_CHAR_PX + 4.0)
                n_bars = len(bar_tops)
                edge_slots = min(n_bars, max(1, math.ceil(cap_label_w / max(slot_w, 1.0))))

                def _span_collides(start: int, end: int) -> bool:
                    return any(bar_tops[i] > cap_label_bottom for i in range(start, end))

                if not _span_collides(n_bars - edge_slots, n_bars):
                    cap_label_box = ft.Container(
                        right=0,
                        bottom=cap_label_bottom,
                        content=cap_text,
                    )
                elif not _span_collides(0, edge_slots):
                    cap_label_box = ft.Container(
                        left=0,
                        bottom=cap_label_bottom,
                        content=cap_text,
                    )
                else:
                    interior_start: int | None = None
                    for start in range(n_bars - edge_slots - 1, 0, -1):
                        if not _span_collides(start, start + edge_slots):
                            interior_start = start
                            break
                    if interior_start is not None:
                        cap_label_box = ft.Container(
                            left=interior_start * slot_w,
                            bottom=cap_label_bottom,
                            content=cap_text,
                        )
                    else:
                        cap_label_box = ft.Container(
                            right=0,
                            bottom=max(2.0, cap_bottom - self._CAP_LABEL_HEIGHT),
                            content=cap_text,
                        )
            stack_layers.append(cap_label_box)
        stack_layers.append(
            ft.Row(
                controls=bar_cols,
                spacing=0,
                vertical_alignment=ft.CrossAxisAlignment.END,
                width=bars_width,
                left=left_balance,
                bottom=0,
            )
        )

        if total_due > 0 or total_planned_new > 0:
            peak = max(days, key=lambda d: d.due_count + d.planned_new_count)
            peak_total = peak.due_count + peak.planned_new_count
            peak_label = "Tomorrow" if peak == days[0] else peak.day.strftime("%b %d")
            if total_planned_new > 0:
                remaining_after = max(0, self._upcoming_new_total - total_planned_new)
                buffer_note = f" (+{remaining_after} later)" if remaining_after > 0 else ""
                caption = (
                    f"{total_due} due · {total_planned_new} planned new{buffer_note} "
                    f"over {len(days)} days · Peak: {peak_label} ({peak_total})"
                )
            else:
                noun = "card" if total_due == 1 else "cards"
                caption = (
                    f"{total_due} {noun} due over {len(days)} days · "
                    f"Peak: {peak_label} ({peak.due_count})"
                )
        else:
            caption = f"No flashcards scheduled in the next {len(days)} days."

        x_labels_row = ft.Row(controls=x_labels, spacing=0, width=bars_width)
        labels_layer: ft.Control = (
            ft.Container(
                content=x_labels_row,
                width=total_width,
                padding=ft.Padding.only(left=left_balance, right=cap_tail),
            )
            if (left_balance > 0 or cap_tail > 0)
            else x_labels_row
        )

        body_controls: list[ft.Control] = [
            ft.Container(
                width=self._chart_width,
                alignment=ft.Alignment.CENTER,
                content=ft.Column(
                    [
                        ft.Stack(controls=stack_layers, width=total_width, height=stage_h),
                        labels_layer,
                    ],
                    spacing=4,
                    tight=True,
                    width=total_width,
                ),
            ),
        ]
        if total_planned_new > 0:
            body_controls.append(
                ft.Row(
                    [
                        _legend_item(colors["good"], "Due"),
                        _legend_item(
                            colors["new_forecast_border"],
                            "Planned new",
                            outlined=True,
                            fill_color=colors["new_forecast_fill"],
                        ),
                    ],
                    spacing=10,
                    alignment=ft.MainAxisAlignment.CENTER,
                    width=self._chart_width,
                )
            )
        body_controls.append(
            ft.Text(
                caption,
                size=12,
                color=colors["muted"],
                text_align=ft.TextAlign.CENTER,
                width=self._chart_width,
            )
        )

        self._body.content = ft.Column(
            body_controls,
            spacing=6,
            tight=True,
            width=self._chart_width,
        )
