"""Reusable Flet 1.1.2 chart components for main learning sets and combined activity."""

from __future__ import annotations

import math
from collections.abc import Callable

import flet as ft
import flet.canvas as cv

from learning_app.data.learning_stats_service import (
    SCOPE_ALL,
    SCOPE_SETS,
    SCOPE_SRS,
    STATE_KNOWN,
    STATE_LEARNING,
    STATE_ONE_STEP,
    STATE_RETRY,
    STATE_TO_LEARN,
    CombinedDailyPoint,
    SessionActivityPoint,
    SetAccuracyStats,
    SetMasteryCounts,
)
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.components.review_charts import (
    _legend_item,
    _safe_update,
    _scale_segment_heights,
)

RETRY_COLOR_DARK = "#D87A90"
RETRY_COLOR_LIGHT = "#B84A62"


def learning_palette() -> dict[str, str]:
    """Return theme-aware colors for the 5 learning states and combined charts."""
    dark = AppTheme.is_dark_mode()
    retry_color = RETRY_COLOR_DARK if dark else RETRY_COLOR_LIGHT
    return {
        "known": ft.Colors.TEAL_400 if dark else ft.Colors.TEAL_600,
        "one_step": ft.Colors.BLUE_400 if dark else ft.Colors.BLUE_600,
        "learning": ft.Colors.ORANGE_400 if dark else ft.Colors.ORANGE_700,
        "retry": retry_color,
        "to_learn": ft.Colors.BLUE_GREY_400 if dark else ft.Colors.BLUE_GREY_600,
        "to_learn_border": ft.Colors.BLUE_GREY_700 if dark else ft.Colors.BLUE_GREY_500,
        "to_learn_track": (
            ft.Colors.with_opacity(0.32, ft.Colors.BLUE_GREY_700)
            if dark
            else ft.Colors.BLUE_GREY_200
        ),
        "sets": ft.Colors.BLUE_400 if dark else ft.Colors.BLUE_600,
        "srs": ft.Colors.TEAL_400 if dark else ft.Colors.TEAL_600,
        "correct": ft.Colors.TEAL_400 if dark else ft.Colors.TEAL_600,
        "mistakes": retry_color,
        "muted": ft.Colors.BLUE_GREY_400 if dark else ft.Colors.BLUE_GREY_600,
        "empty_bar": ft.Colors.BLUE_GREY_800 if dark else ft.Colors.BLUE_GREY_200,
        "today_accent": ft.Colors.TEAL_300 if dark else ft.Colors.TEAL_700,
    }


def state_color(state: str, *, for_border: bool = False) -> str:
    """Return the theme-aware color for one of the five canonical learning states."""
    colors = learning_palette()
    mapping = {
        STATE_KNOWN: colors["known"],
        STATE_ONE_STEP: colors["one_step"],
        STATE_LEARNING: colors["learning"],
        STATE_RETRY: colors["retry"],
        STATE_TO_LEARN: colors["to_learn_border"] if for_border else colors["to_learn"],
    }
    return mapping.get(state, colors["muted"])


def make_dot_chip(
    label: str | ft.Text,
    *,
    dot_color: str,
    selected: bool = False,
    on_select=None,
) -> ft.Chip:
    """Build a compact filter ``ft.Chip`` using a colored dot instead of a checkmark."""
    label_control = label if isinstance(label, ft.Text) else ft.Text(label)
    dot = ft.Container(
        width=8,
        height=8,
        border_radius=4,
        bgcolor=dot_color,
    )
    return ft.Chip(
        label=label_control,
        leading=dot,
        leading_size_constraints=ft.BoxConstraints(
            min_width=10,
            min_height=10,
            max_width=10,
            max_height=10,
        ),
        show_checkmark=False,
        selected=selected,
        on_select=on_select,
    )


def _sized_legend_item(
    color: str,
    label: str,
    *,
    font_size: float,
    swatch_size: float,
    gap: float,
    muted_color: str,
) -> ft.Row:
    swatch = ft.Container(
        width=swatch_size,
        height=swatch_size,
        border_radius=max(2, round(swatch_size * 0.25)),
        bgcolor=color,
    )
    return ft.Row(
        [
            swatch,
            ft.Text(
                label,
                size=font_size,
                color=muted_color,
                max_lines=1,
                no_wrap=True,
            ),
        ],
        spacing=gap,
        tight=True,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


class SetMasteryBar(ft.Column):
    """Bordered 5-state mastery card with smooth scroll-collapsible compact mode."""

    _BAR_HEIGHT = 10.0
    _BAR_HEIGHT_COLLAPSED = 6.0
    _CARD_PADDING_H = 10.0
    _CARD_PADDING_V = 10.0
    _HEADER_HEIGHT = 22.0
    _LEGEND_SINGLE_ROW_HEIGHT = 22.0
    _LEGEND_TWO_ROW_HEIGHT = 48.0
    _ANIM_MS = 300
    _FADE_MS = 200
    # (font_size, swatch_size, gap, est_char_px, single_row_spacing, two_row_spacing)
    _LEGEND_TIERS: tuple[tuple[float, float, float, float, float, float], ...] = (
        (14.0, 11.0, 5.0, 7.4, 14.0, 8.0),
        (12.0, 10.0, 4.0, 6.5, 10.0, 8.0),
        (11.0, 9.0, 4.0, 5.9, 10.0, 6.0),
    )

    def __init__(
        self,
        mastery: SetMasteryCounts | None = None,
        *,
        width: float = 312,
        on_expand_request: Callable[[], None] | None = None,
    ):
        super().__init__()
        self._mastery = mastery or SetMasteryCounts()
        self._chart_width = max(140.0, float(width))
        self._on_expand_request = on_expand_request
        self._collapsed = False
        self._inner_width = self._compute_inner_width()
        self.spacing = 0
        self.tight = True
        self.width = self._chart_width
        self.legend_rows: list[ft.Row] = []
        self.legend_font_size: float = 14.0

        size_anim = ft.Animation(self._ANIM_MS, ft.AnimationCurve.EASE_IN_OUT_CUBIC)
        fade_anim = ft.Animation(self._FADE_MS, ft.AnimationCurve.EASE_OUT)

        self._header_wrap = ft.Container(
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            alignment=ft.Alignment.TOP_CENTER,
            animate=size_anim,
            animate_opacity=fade_anim,
        )
        self._bar_host = ft.Container(
            height=self._BAR_HEIGHT,
            border_radius=5,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            animate=size_anim,
        )
        self._legend_wrap = ft.Container(
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            alignment=ft.Alignment.BOTTOM_CENTER,
            animate=size_anim,
            animate_opacity=fade_anim,
        )
        self._inner_column = ft.Column(
            controls=[self._header_wrap, self._bar_host, self._legend_wrap],
            spacing=0,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        )
        # Keep on_click permanently attached and avoid toggling tooltip on _body:
        # adding/removing GestureDetector or Tooltip wrappers recreates Flutter's
        # AnimatedContainer state and cancels implicit animations.
        self._body = ft.Container(
            content=self._inner_column,
            width=self._chart_width,
            border_radius=5,
            animate=size_anim,
            on_click=self._handle_body_click,
        )
        self.controls = [self._body]
        self._rebuild()

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    def _compute_inner_width(self) -> float:
        border_width = 1.5 if AppTheme.is_dark_mode() else 3.0
        return max(
            100.0,
            self._chart_width - 2.0 * self._CARD_PADDING_H - 2.0 * border_width,
        )

    def _handle_body_click(self, _e=None) -> None:
        try:
            _ = ft.context.page
        except RuntimeError:
            pass
        else:
            ft.context.mark_update_called()
        if not self._collapsed:
            return
        self.set_collapsed(False)
        if self._on_expand_request is not None:
            self._on_expand_request()

    def set_collapsed(self, collapsed: bool) -> None:
        target = bool(collapsed)
        if target == self._collapsed:
            return
        self._collapsed = target
        self._apply_collapse_style()
        _safe_update(self)

    def set_data(self, mastery: SetMasteryCounts) -> None:
        self._mastery = mastery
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
    def _estimate_item_width(label: str, swatch: float, gap: float, char_px: float) -> float:
        return swatch + gap + len(label) * char_px

    @classmethod
    def _estimate_row_width(
        cls,
        labels: list[str],
        *,
        swatch: float,
        gap: float,
        char_px: float,
        spacing: float,
    ) -> float:
        if not labels:
            return 0.0
        return (
            sum(cls._estimate_item_width(lbl, swatch, gap, char_px) for lbl in labels)
            + spacing * max(0, len(labels) - 1)
        )

    def _build_balanced_legend(
        self,
        specs: list[tuple[str, str]],
        inner_width: float,
        muted_color: str,
    ) -> tuple[ft.Control, list[ft.Row], float]:
        """Render legend at 14px (matching card text) when space allows; 1 row (5) or balanced 3 + 2."""
        labels = [label for _, label in specs]
        split_at = (len(specs) + 1) // 2

        # 1. Prefer 1 single row at 14px (wide screens / desktop).
        f14, sw14, gap14, ch14, sp1_14, _sp2_14 = self._LEGEND_TIERS[0]
        if (
            self._estimate_row_width(
                labels, swatch=sw14, gap=gap14, char_px=ch14, spacing=sp1_14
            )
            <= inner_width
        ):
            row = ft.Row(
                controls=[
                    _sized_legend_item(
                        color,
                        label,
                        font_size=f14,
                        swatch_size=sw14,
                        gap=gap14,
                        muted_color=muted_color,
                    )
                    for color, label in specs
                ],
                spacing=sp1_14,
                alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                width=inner_width,
            )
            return row, [row], f14

        # 2. Otherwise pick the largest tier (14px -> 12px -> 11px) that fits balanced 3 + 2 rows.
        chosen = self._LEGEND_TIERS[-1]
        for tier in self._LEGEND_TIERS:
            _fs, sw, gap, ch, _sp1, sp2 = tier
            top_w = self._estimate_row_width(
                labels[:split_at], swatch=sw, gap=gap, char_px=ch, spacing=sp2
            )
            bot_w = self._estimate_row_width(
                labels[split_at:], swatch=sw, gap=gap, char_px=ch, spacing=sp2
            )
            if max(top_w, bot_w) <= inner_width:
                chosen = tier
                break

        font_size, swatch_size, gap, _ch, _sp1, row_spacing = chosen
        top_row = ft.Row(
            controls=[
                _sized_legend_item(
                    color,
                    label,
                    font_size=font_size,
                    swatch_size=swatch_size,
                    gap=gap,
                    muted_color=muted_color,
                )
                for color, label in specs[:split_at]
            ],
            spacing=row_spacing,
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            width=inner_width,
        )
        bottom_row = ft.Row(
            controls=[
                _sized_legend_item(
                    color,
                    label,
                    font_size=font_size,
                    swatch_size=swatch_size,
                    gap=gap,
                    muted_color=muted_color,
                )
                for color, label in specs[split_at:]
            ],
            spacing=row_spacing,
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            width=inner_width,
        )
        column = ft.Column(
            controls=[top_row, bottom_row],
            spacing=4,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            width=inner_width,
        )
        return column, [top_row, bottom_row], font_size

    def _apply_collapse_style(self) -> None:
        border_width = 1.5 if AppTheme.is_dark_mode() else 3.0
        legend_expanded_h = (
            self._LEGEND_SINGLE_ROW_HEIGHT
            if len(self.legend_rows) <= 1
            else self._LEGEND_TWO_ROW_HEIGHT
        )
        if self._collapsed:
            self._body.padding = ft.Padding.symmetric(horizontal=0, vertical=2)
            self._body.border = ft.Border.all(0, ft.Colors.TRANSPARENT)
            self._inner_column.width = self._chart_width

            self._header_wrap.height = 0
            self._header_wrap.opacity = 0.0
            self._header_wrap.margin = ft.Margin.all(0)

            self._bar_host.width = self._chart_width
            self._bar_host.height = self._BAR_HEIGHT_COLLAPSED
            self._bar_host.border_radius = 4

            self._legend_wrap.height = 0
            self._legend_wrap.opacity = 0.0
            self._legend_wrap.margin = ft.Margin.all(0)
        else:
            self._body.padding = ft.Padding.symmetric(
                horizontal=self._CARD_PADDING_H,
                vertical=self._CARD_PADDING_V,
            )
            self._body.border = ft.Border.all(border_width, ft.Colors.OUTLINE_VARIANT)
            self._inner_column.width = self._inner_width

            self._header_wrap.height = self._HEADER_HEIGHT
            self._header_wrap.opacity = 1.0
            self._header_wrap.margin = ft.Margin.only(bottom=6)

            self._bar_host.width = self._inner_width
            self._bar_host.height = self._BAR_HEIGHT
            self._bar_host.border_radius = 5

            self._legend_wrap.height = legend_expanded_h
            self._legend_wrap.opacity = 1.0
            self._legend_wrap.margin = ft.Margin.only(top=8)

    def _rebuild(self) -> None:
        colors = learning_palette()
        m = self._mastery
        total = m.total
        pct_known = round(m.known_ratio * 100) if total > 0 else 0
        inner_width = self._compute_inner_width()
        self._inner_width = inner_width

        legend_specs = [
            (colors["known"], "Known"),
            (colors["one_step"], "1 step"),
            (colors["learning"], "Learning"),
            (colors["retry"], "Retry"),
            (colors["to_learn"], "To learn"),
        ]
        legend_control, self.legend_rows, resolved_font_size = self._build_balanced_legend(
            legend_specs,
            inner_width,
            colors["muted"],
        )
        self.legend_font_size = resolved_font_size

        header_size = 14 if resolved_font_size >= 14 else 13
        header = ft.Row(
            controls=[
                ft.Text(
                    f"Mastery: {m.known} / {total} Known",
                    size=header_size,
                    weight=ft.FontWeight.W_600,
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                    expand=True,
                ),
                ft.Text(
                    f"{pct_known}%",
                    size=header_size,
                    weight=ft.FontWeight.BOLD,
                    color=colors["known"] if m.known > 0 else colors["muted"],
                    max_lines=1,
                    no_wrap=True,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            width=inner_width,
        )

        bar_specs = (
            (STATE_KNOWN, m.known, colors["known"]),
            (STATE_ONE_STEP, m.one_step_left, colors["one_step"]),
            (STATE_LEARNING, m.learning, colors["learning"]),
            (STATE_RETRY, m.retry, colors["retry"]),
            (STATE_TO_LEARN, m.to_learn, colors["to_learn_track"]),
        )
        if total > 0:
            segments: list[ft.Control] = []
            for label, count, color in bar_specs:
                if count <= 0:
                    continue
                pct_val = round((count / total) * 100)
                segments.append(
                    ft.Container(
                        expand=count,
                        height=self._BAR_HEIGHT,
                        bgcolor=color,
                        tooltip=f"{label}: {count} ({pct_val}%)",
                    )
                )
            self._bar_host.content = ft.Row(segments, spacing=1)
            self._bar_host.bgcolor = colors["to_learn_track"]
        else:
            self._bar_host.content = None
            self._bar_host.bgcolor = colors["empty_bar"]

        self._header_wrap.width = inner_width
        self._header_wrap.content = header
        self._legend_wrap.width = inner_width
        self._legend_wrap.content = legend_control
        self._apply_collapse_style()


class SetMasteryDonutChart(ft.Column):
    """Donut chart showing the 5 learning-state counts for a set or across all sets."""

    _RING_SIZE = 116.0
    _STROKE_WIDTH = 16.0
    _MAX_CONTENT_WIDTH = 360.0
    _STACK_WIDTH_THRESHOLD = 280.0
    _MAX_STACKED_LEGEND_WIDTH = 216.0

    def __init__(
        self,
        mastery: SetMasteryCounts | None = None,
        *,
        width: float = 312,
        empty_hint: str = "Add cards to this set to track mastery progress.",
    ):
        super().__init__()
        self._mastery = mastery or SetMasteryCounts()
        self._chart_width = max(120.0, float(width))
        self._empty_hint = empty_hint
        self.spacing = 8
        self.tight = True
        self.width = self._chart_width
        self._body = ft.Container(width=self._chart_width)
        self.controls = [self._body]
        self._rebuild()

    def set_data(self, mastery: SetMasteryCounts) -> None:
        self._mastery = mastery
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
        colors = learning_palette()
        m = self._mastery
        total = m.total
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
                (m.known, colors["known"]),
                (m.one_step_left, colors["one_step"]),
                (m.learning, colors["learning"]),
                (m.retry, colors["retry"]),
                (m.to_learn, colors["to_learn"]),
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

        center_label = f"{m.known}/{total}" if total > 0 else "0"
        center_size = 16 if len(center_label) >= 6 else 18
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
                            ft.Text(
                                center_label,
                                size=center_size,
                                weight=ft.FontWeight.BOLD,
                                max_lines=1,
                                no_wrap=True,
                            ),
                            ft.Text("known", size=11, color=colors["muted"]),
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
            (colors["known"], STATE_KNOWN, m.known),
            (colors["one_step"], STATE_ONE_STEP, m.one_step_left),
            (colors["learning"], STATE_LEARNING, m.learning),
            (colors["retry"], STATE_RETRY, m.retry),
            (colors["to_learn"], STATE_TO_LEARN, m.to_learn),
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
                    ft.Column(legend_rows, spacing=6, expand=True),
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
                    self._empty_hint,
                    size=12,
                    color=colors["muted"],
                    text_align=ft.TextAlign.CENTER,
                    width=self._chart_width,
                )
            )
        self._body.content = ft.Column(content_controls, spacing=8, tight=True)


class SetAccuracyBar(ft.Column):
    """Accuracy percentage and 100% stacked Correct vs Mistakes bar."""

    def __init__(
        self,
        accuracy: SetAccuracyStats | None = None,
        *,
        sessions_count: int = 0,
        width: float = 312,
        on_show_hardest: Callable | None = None,
    ):
        super().__init__()
        self._accuracy = accuracy or SetAccuracyStats()
        self._sessions_count = max(0, int(sessions_count))
        self._chart_width = max(120.0, float(width))
        self._on_show_hardest = on_show_hardest
        self.spacing = 8
        self.tight = True
        self.width = self._chart_width
        self._body = ft.Container(width=self._chart_width)
        self.controls = [self._body]
        self._rebuild()

    def set_data(
        self,
        accuracy: SetAccuracyStats,
        *,
        sessions_count: int = 0,
    ) -> None:
        self._accuracy = accuracy
        self._sessions_count = max(0, int(sessions_count))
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
        colors = learning_palette()
        acc = self._accuracy
        rate_str = f"{round(acc.accuracy_rate * 100)}%" if acc.accuracy_rate is not None else "—"
        if acc.total_checks > 0:
            check_noun = "check" if acc.total_checks == 1 else "checks"
            if self._sessions_count > 0:
                sess_noun = "session" if self._sessions_count == 1 else "sessions"
                subtitle = f"{acc.total_checks} {check_noun} across {self._sessions_count} {sess_noun}"
            else:
                subtitle = f"{acc.total_checks} {check_noun} recorded"
        else:
            subtitle = "Complete a practice session to see accuracy here."

        header = ft.Row(
            [
                ft.Column(
                    [
                        ft.Text("Accuracy rate", size=14, weight=ft.FontWeight.W_600),
                        ft.Text(subtitle, size=12, color=colors["muted"]),
                    ],
                    spacing=2,
                    expand=True,
                ),
                ft.Text(
                    rate_str,
                    size=24,
                    weight=ft.FontWeight.BOLD,
                    color=colors["today_accent"] if acc.accuracy_rate is not None else colors["muted"],
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            width=self._chart_width,
        )

        if acc.total_checks > 0:
            segments: list[ft.Control] = []
            for label, count, color in (
                ("Correct", acc.correct_answers, colors["correct"]),
                ("Mistakes", acc.mistakes, colors["mistakes"]),
            ):
                if count <= 0:
                    continue
                pct_val = round((count / acc.total_checks) * 100)
                segments.append(
                    ft.Container(
                        expand=count,
                        height=14,
                        bgcolor=color,
                        tooltip=f"{label}: {count} ({pct_val}%)",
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

        corr_pct = (
            f"{round((acc.correct_answers / acc.total_checks) * 100)}%"
            if acc.total_checks > 0
            else "0%"
        )
        miss_pct = (
            f"{round((acc.mistakes / acc.total_checks) * 100)}%"
            if acc.total_checks > 0
            else "0%"
        )
        breakdown_items: list[ft.Control] = [
            _legend_item(colors["correct"], f"Correct: {acc.correct_answers} ({corr_pct})"),
            _legend_item(colors["mistakes"], f"Mistakes: {acc.mistakes} ({miss_pct})"),
        ]
        breakdown_row = ft.Row(
            controls=breakdown_items,
            wrap=True,
            spacing=12,
            run_spacing=4,
            width=self._chart_width,
        )

        body_controls: list[ft.Control] = [header, bar_control, breakdown_row]
        if acc.hard_cards_count > 0 and self._on_show_hardest is not None:
            body_controls.append(
                ft.Row(
                    controls=[
                        ft.TextButton(
                            content=f"Show Hardest ({acc.hard_cards_count})",
                            icon=ft.Icons.ARROW_FORWARD,
                            on_click=self._on_show_hardest,
                        )
                    ],
                    alignment=ft.MainAxisAlignment.END,
                    width=self._chart_width,
                )
            )

        self._body.content = ft.Column(
            body_controls,
            spacing=8,
            tight=True,
            width=self._chart_width,
        )


class RecentSessionsBarChart(ft.Column):
    """Bar chart of up to 7 recent set sessions with Correct / Mistakes and Accuracy % toggle."""

    MODE_COUNTS = "counts"
    MODE_ACCURACY = "accuracy"

    _BAR_MAX_HEIGHT = 86.0
    _TOP_LABEL_HEIGHT = 16.0
    _MAX_PLOT_WIDTH = 380.0

    def __init__(
        self,
        sessions: tuple[SessionActivityPoint, ...] = (),
        *,
        mode: str = MODE_COUNTS,
        width: float = 312,
    ):
        super().__init__()
        self._sessions = tuple(sessions)
        self.mode = mode if mode in {self.MODE_COUNTS, self.MODE_ACCURACY} else self.MODE_COUNTS
        self._chart_width = max(120.0, float(width))

        self.spacing = 8
        self.tight = True
        self.width = self._chart_width

        colors = learning_palette()
        self.mode_chips: dict[str, ft.Chip] = {
            self.MODE_COUNTS: make_dot_chip(
                ft.Text("Correct / Mistakes", size=11),
                dot_color=colors["correct"],
                selected=(self.mode == self.MODE_COUNTS),
                on_select=self._make_mode_handler(self.MODE_COUNTS),
            ),
            self.MODE_ACCURACY: make_dot_chip(
                ft.Text("Accuracy %", size=11),
                dot_color=colors["one_step"],
                selected=(self.mode == self.MODE_ACCURACY),
                on_select=self._make_mode_handler(self.MODE_ACCURACY),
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
            "Complete a learning session to see your recent sessions here.",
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
        if mode not in {self.MODE_COUNTS, self.MODE_ACCURACY}:
            return
        self.mode = mode
        for key, chip in self.mode_chips.items():
            chip.selected = key == self.mode
        self._rebuild()
        _safe_update(self)

    def set_data(self, sessions: tuple[SessionActivityPoint, ...]) -> None:
        self._sessions = tuple(sessions)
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

    def _rebuild(self) -> None:
        colors = learning_palette()
        for key, chip in self.mode_chips.items():
            chip.selected = key == self.mode

        sessions = self._sessions
        if not sessions:
            self.plot_holder.content = None
            self.legend_row.controls = []
            self.empty_hint.color = colors["muted"]
            self.empty_hint.visible = True
            return

        self.empty_hint.visible = False
        plot_width = min(self._chart_width, self._MAX_PLOT_WIDTH)
        slot_width = plot_width / max(len(sessions), 1)
        bar_width = max(14.0, min(30.0, slot_width - 10.0))
        stage_height = self._BAR_MAX_HEIGHT + self._TOP_LABEL_HEIGHT

        scale_max = (
            100
            if self.mode == self.MODE_ACCURACY
            else max((s.checks for s in sessions), default=1)
        )
        scale_max = max(scale_max, 1)

        bar_columns: list[ft.Control] = []
        label_cells: list[ft.Control] = []

        for point in sessions:
            acc_pct = round(point.accuracy_rate * 100) if point.accuracy_rate is not None else 0
            if self.mode == self.MODE_ACCURACY:
                bar_color = (
                    colors["correct"]
                    if acc_pct >= 80
                    else (colors["learning"] if acc_pct >= 60 else colors["mistakes"])
                )
                bar_h = max(4.0, (acc_pct / 100.0) * self._BAR_MAX_HEIGHT)
                bar_visual: ft.Control = ft.Container(
                    width=bar_width,
                    height=bar_h,
                    bgcolor=bar_color,
                    border_radius=ft.BorderRadius.only(top_left=4, top_right=4),
                )
                top_label = f"{acc_pct}%"
            else:
                segments = [
                    (point.mistakes, colors["mistakes"]),
                    (point.correct_answers, colors["correct"]),
                ]
                scaled = _scale_segment_heights(segments, scale_max, self._BAR_MAX_HEIGHT)
                if scaled:
                    seg_controls = [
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
                        for idx, (seg_h, seg_color) in enumerate(scaled)
                    ]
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
                top_label = str(point.checks) if point.checks > 0 else ""

            check_noun = "check" if point.checks == 1 else "checks"
            tip = (
                f"{point.label}\n"
                f"{point.checks} {check_noun}: {point.correct_answers} correct · "
                f"{point.mistakes} mistakes ({acc_pct}%)"
            )
            bar_columns.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Text(
                                top_label,
                                size=10,
                                color=colors["muted"],
                                text_align=ft.TextAlign.CENTER,
                                max_lines=1,
                                no_wrap=True,
                            ),
                            bar_visual,
                        ],
                        spacing=2,
                        alignment=ft.MainAxisAlignment.END,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    height=stage_height,
                    expand=True,
                    tooltip=tip,
                )
            )
            short_lbl = (
                "Today"
                if point.is_today
                else point.opened_at.strftime("%m/%d")
                if slot_width < 46
                else point.label
            )
            label_cells.append(
                ft.Container(
                    content=ft.Text(
                        short_lbl,
                        size=10 if slot_width < 46 else 11,
                        color=colors["today_accent"] if point.is_today else colors["muted"],
                        weight=ft.FontWeight.BOLD if point.is_today else ft.FontWeight.NORMAL,
                        text_align=ft.TextAlign.CENTER,
                        max_lines=1,
                        no_wrap=True,
                    ),
                    expand=True,
                )
            )

        self.plot_holder.content = ft.Container(
            width=self._chart_width,
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=bar_columns,
                        spacing=0,
                        vertical_alignment=ft.CrossAxisAlignment.END,
                        width=plot_width,
                    ),
                    ft.Row(
                        controls=label_cells,
                        spacing=0,
                        width=plot_width,
                    ),
                ],
                spacing=4,
                tight=True,
                width=plot_width,
            ),
        )

        if self.mode == self.MODE_ACCURACY:
            self.legend_row.controls = [
                _legend_item(colors["correct"], "≥80%"),
                _legend_item(colors["learning"], "60–79%"),
                _legend_item(colors["mistakes"], "<60%"),
            ]
        else:
            self.legend_row.controls = [
                _legend_item(colors["correct"], "Correct"),
                _legend_item(colors["mistakes"], "Mistakes"),
            ]


class CombinedWeeklyBarChart(ft.Column):
    """7-day stacked activity bar chart combining Learning sets and SRS reviews."""

    _BAR_MAX_HEIGHT = 86.0
    _TOP_LABEL_HEIGHT = 16.0
    _MAX_PLOT_WIDTH = 380.0

    def __init__(
        self,
        days: tuple[CombinedDailyPoint, ...] = (),
        *,
        scope: str = SCOPE_ALL,
        width: float = 312,
    ):
        super().__init__()
        self._days = tuple(days)
        self._scope = scope if scope in {SCOPE_ALL, SCOPE_SETS, SCOPE_SRS} else SCOPE_ALL
        self._chart_width = max(120.0, float(width))

        self.spacing = 8
        self.tight = True
        self.width = self._chart_width
        self.plot_holder = ft.Container(width=self._chart_width)
        self.legend_row = ft.Row(
            wrap=True,
            spacing=12,
            run_spacing=4,
            alignment=ft.MainAxisAlignment.CENTER,
            width=self._chart_width,
        )
        self.empty_hint = ft.Text(
            "Practice a learning set or complete an SRS review to see daily activity.",
            size=12,
            visible=False,
        )
        self.controls = [
            self.plot_holder,
            self.legend_row,
            self.empty_hint,
        ]
        self._rebuild()

    def set_data(
        self,
        days: tuple[CombinedDailyPoint, ...],
        *,
        scope: str = SCOPE_ALL,
    ) -> None:
        self._days = tuple(days)
        self._scope = scope if scope in {SCOPE_ALL, SCOPE_SETS, SCOPE_SRS} else SCOPE_ALL
        self._rebuild()
        _safe_update(self)

    def set_width(self, width: float) -> None:
        resolved = max(120.0, float(width))
        if abs(resolved - self._chart_width) < 0.5:
            return
        self._chart_width = resolved
        self.width = resolved
        self.plot_holder.width = resolved
        self.legend_row.width = resolved
        self._rebuild()
        _safe_update(self)

    def _rebuild(self) -> None:
        colors = learning_palette()
        days = self._days
        if not days:
            self.plot_holder.content = None
            self.legend_row.controls = []
            self.empty_hint.color = colors["muted"]
            self.empty_hint.visible = True
            return

        values = [d.value_for(self._scope) for d in days]
        has_any = any(v > 0 for v in values)
        scale_max = max(max(values, default=0), 1)

        plot_width = min(self._chart_width, self._MAX_PLOT_WIDTH)
        slot_width = plot_width / max(len(days), 1)
        bar_width = max(14.0, min(30.0, slot_width - 10.0))
        stage_height = self._BAR_MAX_HEIGHT + self._TOP_LABEL_HEIGHT

        bar_columns: list[ft.Control] = []
        label_cells: list[ft.Control] = []

        for point, val in zip(days, values):
            sets_val = 0 if self._scope == SCOPE_SRS else point.learning_checks
            srs_val = 0 if self._scope == SCOPE_SETS else point.srs_reviews
            segments = [
                (sets_val, colors["sets"]),
                (srs_val, colors["srs"]),
            ]
            scaled = _scale_segment_heights(segments, scale_max, self._BAR_MAX_HEIGHT)
            if scaled:
                seg_controls = [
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
                    for idx, (seg_h, seg_color) in enumerate(scaled)
                ]
                bar_visual: ft.Control = ft.Column(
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

            prefix = "Today" if point.is_today else point.day.strftime("%a")
            date_str = point.day.strftime("%b %d")
            if self._scope == SCOPE_SETS:
                tip = f"{prefix} ({date_str})\n{sets_val} learning checks"
            elif self._scope == SCOPE_SRS:
                tip = f"{prefix} ({date_str})\n{srs_val} SRS reviews"
            else:
                tip = (
                    f"{prefix} ({date_str})\n"
                    f"{sets_val} learning checks · {srs_val} SRS reviews"
                )

            bar_columns.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Text(
                                str(val) if val > 0 else "",
                                size=10,
                                color=colors["muted"],
                                text_align=ft.TextAlign.CENTER,
                                max_lines=1,
                                no_wrap=True,
                            ),
                            bar_visual,
                        ],
                        spacing=2,
                        alignment=ft.MainAxisAlignment.END,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    height=stage_height,
                    expand=True,
                    tooltip=tip,
                )
            )
            label_cells.append(
                ft.Container(
                    content=ft.Text(
                        "Today" if point.is_today else point.day.strftime("%a"),
                        size=11,
                        color=colors["today_accent"] if point.is_today else colors["muted"],
                        weight=ft.FontWeight.BOLD if point.is_today else ft.FontWeight.NORMAL,
                        text_align=ft.TextAlign.CENTER,
                        max_lines=1,
                        no_wrap=True,
                    ),
                    expand=True,
                )
            )

        self.plot_holder.content = ft.Container(
            width=self._chart_width,
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=bar_columns,
                        spacing=0,
                        vertical_alignment=ft.CrossAxisAlignment.END,
                        width=plot_width,
                    ),
                    ft.Row(
                        controls=label_cells,
                        spacing=0,
                        width=plot_width,
                    ),
                ],
                spacing=4,
                tight=True,
                width=plot_width,
            ),
        )

        legend_controls: list[ft.Control] = []
        if self._scope != SCOPE_SRS:
            legend_controls.append(_legend_item(colors["sets"], "Learning sets"))
        if self._scope != SCOPE_SETS:
            legend_controls.append(_legend_item(colors["srs"], "SRS reviews"))
        self.legend_row.controls = legend_controls

        self.empty_hint.color = colors["muted"]
        self.empty_hint.visible = not has_any
