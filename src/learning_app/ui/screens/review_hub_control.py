"""Shell hub screen (/review) for daily SRS flashcard reviews."""

from __future__ import annotations

import flet as ft

from learning_app.data.review_service import (
    extra_due_batch_size,
    extra_new_batch_size,
    get_review_dashboard_summary,
    get_review_progress_stats,
)
from learning_app.ui.app_session import AppSession
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.components.review_charts import WeeklyReviewBarChart
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.navigation import navigate_to, push_view
from learning_app.ui.routable_screen import RoutableScreenMixin
from learning_app.ui.route_paths import (
    HOME_ROUTE,
    REVIEW_CARDS_ROUTE,
    REVIEW_SESSION_ROUTE,
    REVIEW_SETS_ROUTE,
    REVIEW_STATS_ROUTE,
)

_MUTED_COLOR = ft.Colors.BLUE_GREY_400
_CARD_PADDING = 14
_COMPACT_CARD_STACK_THRESHOLD = 420
_ACTION_BUTTON_STYLE = ft.ButtonStyle(
    padding=ft.Padding.symmetric(horizontal=12, vertical=10),
)
_COMPACT_HEADER_BUTTON_STYLE = ft.ButtonStyle(
    padding=ft.Padding.symmetric(horizontal=12, vertical=8),
)


def format_tomorrow_forecast(summary) -> tuple[str, bool]:
    """Return ``(message, is_over_cap)`` describing tomorrow's due and planned new cards."""
    over_cap = summary.due_tomorrow_total > summary.daily_review_limit
    if over_cap:
        return (
            (
                f"Due tomorrow: {summary.due_tomorrow_total} / {summary.daily_review_limit} daily limit"
                " — over cap; extra cards will roll over"
            ),
            True,
        )
    if summary.planned_new_tomorrow > 0:
        total_tom = summary.due_tomorrow_total + summary.planned_new_tomorrow
        msg = (
            f"Tomorrow: {summary.due_tomorrow_total} due + "
            f"{summary.planned_new_tomorrow} new "
            f"({total_tom} / {summary.daily_review_limit} daily limit)"
        )
        capped_by_review_limit = (
            total_tom >= summary.daily_review_limit
            and summary.planned_new_tomorrow
            < min(summary.upcoming_new_total, summary.daily_new_limit)
        )
        if capped_by_review_limit:
            msg += " · new cards capped by daily limit"
        elif summary.upcoming_new_total > summary.planned_new_tomorrow:
            msg += f" · {summary.upcoming_new_total} new queued"
        return msg, False
    msg = f"Due tomorrow: {summary.due_tomorrow_total} / {summary.daily_review_limit} daily limit"
    if summary.daily_new_limit > 0 and summary.upcoming_new_total > 0:
        if summary.due_tomorrow_total >= summary.daily_review_limit:
            msg += " · new cards capped by daily limit"
        else:
            msg += f" · {summary.upcoming_new_total} new queued"
    return msg, False


class ReviewHubControl(RoutableScreenMixin, ft.Column):
    """Dedicated Daily reviews screen reachable from the navigation drawer."""

    def __init__(self, page=None, width: float = 340):
        super().__init__()
        self._app_page = page
        self._content_width = width

        self.expand = True
        self.scroll = ft.ScrollMode.AUTO
        self.alignment = ft.MainAxisAlignment.START
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.spacing = 14

        inner = max(0, width - 2 * _CARD_PADDING)

        self.summary_title = ft.Text("", size=20, weight=ft.FontWeight.BOLD)
        self.summary_subtitle = ft.Text("", size=14, color=_MUTED_COLOR)
        self.summary_meta = ft.Text("", size=13, color=_MUTED_COLOR)
        self.tomorrow_forecast_text = ft.Text("", size=13, color=_MUTED_COLOR, visible=False)
        self.start_review_button = ft.Button(
            content="Start daily review",
            icon=ft.Icons.PLAY_ARROW,
            on_click=self.on_start_review_click,
            width=inner,
            style=_ACTION_BUTTON_STYLE,
        )
        self.review_more_due_button = ft.OutlinedButton(
            content="Review more due cards",
            icon=ft.Icons.PLAY_ARROW,
            on_click=self.on_review_more_due_click,
            width=inner,
            style=_ACTION_BUTTON_STYLE,
            visible=False,
        )
        self.review_more_new_button = ft.OutlinedButton(
            content="Add more new cards",
            icon=ft.Icons.ADD_CIRCLE_OUTLINE,
            on_click=self.on_review_more_new_click,
            width=inner,
            style=_ACTION_BUTTON_STYLE,
            visible=False,
        )
        self.extra_new_warning_text = ft.Text(
            "",
            size=12,
            color=_MUTED_COLOR,
            width=inner,
            visible=False,
        )
        self._no_new_cards_action_target: str | None = None
        self.no_new_cards_hint_text = ft.Text(
            "",
            size=12,
            color=_MUTED_COLOR,
            width=inner,
        )
        self.no_new_cards_action_button = ft.TextButton(
            content="Learning sets",
            icon=ft.Icons.BOOK,
            on_click=self.on_no_new_cards_action_click,
            visible=False,
        )
        self.no_new_cards_hint_row = ft.Column(
            [
                self.no_new_cards_hint_text,
                self.no_new_cards_action_button,
            ],
            spacing=2,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.START,
            width=inner,
            visible=False,
        )
        self.summary_card = ft.Container(
            content=ft.Column(
                [
                    self.summary_title,
                    self.summary_subtitle,
                    self.summary_meta,
                    self.tomorrow_forecast_text,
                    self.start_review_button,
                    self.review_more_due_button,
                    self.review_more_new_button,
                    self.extra_new_warning_text,
                    self.no_new_cards_hint_row,
                ],
                spacing=10,
                width=inner,
            ),
            padding=_CARD_PADDING,
            border=ft.Border.all(1.5, ft.Colors.TEAL_700),
            border_radius=8,
            width=width,
        )

        self.sets_heading = ft.Text("Included sets", size=16, weight=ft.FontWeight.BOLD)
        self.sets_summary_text = ft.Text("", size=14)
        self.manage_sets_button = ft.OutlinedButton(
            content="Choose sets",
            icon=ft.Icons.CHECKLIST,
            on_click=self.on_manage_sets_click,
            style=_ACTION_BUTTON_STYLE,
        )
        self.sets_card = ft.Container(
            content=self._build_action_card_content(
                self.sets_heading,
                self.sets_summary_text,
                self.manage_sets_button,
                width,
            ),
            padding=_CARD_PADDING,
            border=ft.Border.all(1.5, ft.Colors.BLUE_GREY_700),
            border_radius=8,
            width=width,
        )

        self.cards_heading = ft.Text("Flashcards in reviews", size=16, weight=ft.FontWeight.BOLD)
        self.cards_summary_text = ft.Text("", size=14)
        self.manage_cards_button = ft.OutlinedButton(
            content="Manage cards",
            icon=ft.Icons.TUNE,
            on_click=self.on_manage_cards_click,
            style=_ACTION_BUTTON_STYLE,
        )
        self.cards_card = ft.Container(
            content=self._build_action_card_content(
                self.cards_heading,
                self.cards_summary_text,
                self.manage_cards_button,
                width,
            ),
            padding=_CARD_PADDING,
            border=ft.Border.all(1.5, ft.Colors.BLUE_GREY_700),
            border_radius=8,
            width=width,
        )

        self.streak_summary_text = ft.Text("", size=13, color=_MUTED_COLOR)
        self.view_stats_button = ft.OutlinedButton(
            content="Stats",
            icon=ft.Icons.BAR_CHART,
            on_click=self.on_view_stats_click,
            style=_COMPACT_HEADER_BUTTON_STYLE,
        )
        self.weekly_chart = WeeklyReviewBarChart(
            width=inner,
        )
        self.progress_header_row = ft.Row(
            [
                ft.Column(
                    [
                        ft.Text("Progress", size=16, weight=ft.FontWeight.BOLD),
                        self.streak_summary_text,
                    ],
                    spacing=2,
                    expand=True,
                ),
                self.view_stats_button,
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            width=inner,
        )
        self.progress_card = ft.Container(
            content=ft.Column(
                [
                    self.progress_header_row,
                    self.weekly_chart,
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

        self.controls = [
            ft.Container(height=12),
            self.summary_card,
            self.sets_card,
            self.cards_card,
            self.progress_card,
            ft.Container(height=24),
        ]

        self.refresh_content()

    @staticmethod
    def _build_action_card_content(
        heading: ft.Text,
        summary_text: ft.Text,
        button: ft.OutlinedButton,
        width: float,
    ) -> ft.Control:
        inner = max(0, width - 2 * _CARD_PADDING)
        if width < _COMPACT_CARD_STACK_THRESHOLD:
            button.width = inner
            return ft.Column(
                [
                    ft.Column([heading, summary_text], spacing=2, tight=True, width=inner),
                    button,
                ],
                spacing=10,
                tight=True,
                width=inner,
            )
        button.width = None
        return ft.Row(
            [
                ft.Column([heading, summary_text], spacing=2, expand=True),
                button,
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            width=inner,
        )

    def _get_page(self):
        if control_is_on_page(self):
            return self.page
        return self._app_page or AppSession.get_page()

    def refresh_content(self) -> None:
        summary = get_review_dashboard_summary()
        self._last_summary = summary

        warning_color = ft.Colors.AMBER_300 if AppTheme.is_dark_mode() else ft.Colors.ORANGE_800
        if summary.today_queue_count > 0:
            noun = "card" if summary.today_queue_count == 1 else "cards"
            self.summary_title.value = f"{summary.today_queue_count} {noun} ready today"
            queue_detail = (
                f"{summary.today_due_count} due · {summary.today_new_count} new in today's queue"
            )
            if summary.extra_available_count > 0:
                extra_parts: list[str] = []
                if summary.extra_due_available > 0:
                    extra_parts.append(f"{summary.extra_due_available} due")
                if summary.extra_new_available > 0:
                    extra_parts.append(f"{summary.extra_new_available} new")
                waiting_detail = (
                    ", ".join(extra_parts)
                    if extra_parts
                    else f"{summary.extra_available_count} more"
                )
                self.summary_subtitle.value = (
                    f"{queue_detail} · {waiting_detail} waiting beyond your daily cap"
                )
            else:
                self.summary_subtitle.value = queue_detail
            self.start_review_button.disabled = False
        elif summary.extra_available_count > 0:
            new_cards_paused = (
                summary.reviewed_today < summary.daily_review_limit
                and summary.extra_due_available == 0
                and summary.daily_new_limit == 0
            )
            if new_cards_paused:
                self.summary_title.value = "New cards paused"
                if summary.reviewed_today > 0:
                    self.summary_subtitle.value = (
                        f"{summary.reviewed_today} reviewed today · "
                        f"Daily new cards limit is 0 · "
                        f"{summary.extra_new_available} new available"
                    )
                else:
                    self.summary_subtitle.value = (
                        f"Daily new cards limit is 0 · "
                        f"{summary.extra_new_available} new available"
                    )
            else:
                self.summary_title.value = "Daily goal reached"
                extra_parts: list[str] = []
                if summary.extra_due_available > 0:
                    extra_parts.append(f"{summary.extra_due_available} due")
                if summary.extra_new_available > 0:
                    extra_parts.append(f"{summary.extra_new_available} new")
                waiting_detail = (
                    ", ".join(extra_parts)
                    if extra_parts
                    else f"{summary.extra_available_count} more"
                )
                self.summary_subtitle.value = (
                    f"{summary.reviewed_today} reviewed today · "
                    f"{waiting_detail} waiting beyond your daily cap"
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
            f"Active in reviews:\u00A0{summary.total_in_reviews} · "
            f"Manually removed:\u00A0{summary.total_excluded}"
        )

        if (
            summary.total_in_reviews > 0
            or summary.due_tomorrow_total > 0
            or summary.planned_new_tomorrow > 0
        ):
            forecast_msg, over_cap = format_tomorrow_forecast(summary)
            self.tomorrow_forecast_text.value = forecast_msg
            self.tomorrow_forecast_text.color = warning_color if over_cap else _MUTED_COLOR
            self.tomorrow_forecast_text.visible = True
        else:
            self.tomorrow_forecast_text.visible = False

        show_extra = summary.today_queue_count == 0
        show_extra_due = show_extra and summary.extra_due_available > 0
        show_extra_new = show_extra and summary.extra_new_available > 0

        self.review_more_due_button.visible = show_extra_due
        if show_extra_due:
            due_batch = min(
                summary.extra_due_available,
                extra_due_batch_size(summary.daily_review_limit),
            )
            noun = "card" if due_batch == 1 else "cards"
            if summary.extra_due_available > due_batch:
                self.review_more_due_button.content = (
                    f"Review {due_batch} more due ({summary.extra_due_available}\u00A0left)"
                )
            else:
                self.review_more_due_button.content = f"Review {due_batch} more due {noun}"

        self.review_more_new_button.visible = show_extra_new
        if show_extra_new:
            new_batch = min(
                summary.extra_new_available,
                extra_new_batch_size(summary.daily_new_limit),
            )
            noun = "card" if new_batch == 1 else "cards"
            if summary.extra_new_available > new_batch:
                self.review_more_new_button.content = (
                    f"Add {new_batch} more new {noun} ({summary.extra_new_available})"
                )
            else:
                self.review_more_new_button.content = f"Add {new_batch} more new {noun}"
            if summary.due_tomorrow_total + new_batch > summary.daily_review_limit:
                self.extra_new_warning_text.value = (
                    f"Adding new cards will push tomorrow's queue above your "
                    f"{summary.daily_review_limit}-card daily limit."
                )
                self.extra_new_warning_text.color = warning_color
                self.extra_new_warning_text.visible = True
            else:
                self.extra_new_warning_text.visible = False
        else:
            self.extra_new_warning_text.visible = False

        if (
            summary.total_in_reviews > 0
            and summary.new_known_available == 0
            and summary.upcoming_new_total == 0
        ):
            self.no_new_cards_hint_row.visible = True
            if summary.unlearned_in_included_sets > 0:
                self.no_new_cards_hint_text.value = (
                    "No new cards queued for upcoming reviews. Practice a learning set "
                    "to mark more words as Known."
                )
                self.no_new_cards_action_button.content = "Learning sets"
                self.no_new_cards_action_button.icon = ft.Icons.BOOK
                self.no_new_cards_action_button.visible = True
                self._no_new_cards_action_target = "home"
            elif summary.excluded_sets_new_or_unlearned > 0:
                self.no_new_cards_hint_text.value = (
                    "No new cards queued in included sets. Enable more sets to bring in "
                    "additional cards."
                )
                self.no_new_cards_action_button.content = "Choose sets"
                self.no_new_cards_action_button.icon = ft.Icons.CHECKLIST
                self.no_new_cards_action_button.visible = True
                self._no_new_cards_action_target = "sets"
            else:
                self.no_new_cards_hint_text.value = (
                    "All words from your sets are already in daily reviews."
                )
                self.no_new_cards_action_button.visible = False
                self._no_new_cards_action_target = None
        else:
            self.no_new_cards_hint_row.visible = False
            self.no_new_cards_action_button.visible = False
            self._no_new_cards_action_target = None

        self.sets_summary_text.value = (
            f"{summary.included_sets_count} of {summary.total_sets_count} sets included"
        )
        self.cards_summary_text.value = (
            f"{summary.total_in_reviews} in reviews · {summary.total_excluded} removed"
        )

        progress = get_review_progress_stats(
            daily_new_limit=summary.daily_new_limit,
            daily_review_limit=summary.daily_review_limit,
        )
        self._last_progress = progress
        if progress.current_streak > 0:
            day_noun = "day" if progress.current_streak == 1 else "days"
            self.streak_summary_text.value = (
                f"Streak: {progress.current_streak} {day_noun} · "
                f"{progress.active_days_30d}/30\u00A0active\u00A0days"
            )
        elif progress.active_days_30d > 0:
            self.streak_summary_text.value = (
                f"No active streak · {progress.active_days_30d}/30\u00A0active\u00A0days"
            )
        else:
            self.streak_summary_text.value = "Start a daily review to begin your streak"
        self.weekly_chart.set_data(
            progress.weekly_bars,
            daily_review_limit=progress.daily_review_limit,
        )
        self.update_if_mounted()

    def on_start_review_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            push_view(page, REVIEW_SESSION_ROUTE)

    def on_review_more_due_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            push_view(page, REVIEW_SESSION_ROUTE, extra="due")

    def on_review_more_new_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            push_view(page, REVIEW_SESSION_ROUTE, extra="new")

    def on_review_more_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            push_view(page, REVIEW_SESSION_ROUTE, extra="all")

    def on_manage_sets_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            push_view(page, REVIEW_SETS_ROUTE)

    def on_manage_cards_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            push_view(page, REVIEW_CARDS_ROUTE)

    def on_view_stats_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is not None:
            push_view(page, REVIEW_STATS_ROUTE)

    def on_no_new_cards_action_click(self, e=None) -> None:
        page = getattr(e, "page", None) or self._get_page()
        if page is None:
            return
        if self._no_new_cards_action_target == "home":
            navigate_to(page, HOME_ROUTE)
        elif self._no_new_cards_action_target == "sets":
            push_view(page, REVIEW_SETS_ROUTE)

    def apply_layout(self, metrics: LayoutMetrics | None = None) -> None:
        metrics = self.resolve_layout_metrics(metrics)
        width = metrics.settings_width
        inner = max(0, width - 2 * _CARD_PADDING)
        self._content_width = width
        self.summary_card.width = width
        self.summary_card.content.width = inner
        self.start_review_button.width = inner
        self.review_more_due_button.width = inner
        self.review_more_new_button.width = inner
        self.extra_new_warning_text.width = inner
        self.no_new_cards_hint_text.width = inner
        self.no_new_cards_hint_row.width = inner
        self.sets_card.width = width
        self.sets_card.content = self._build_action_card_content(
            self.sets_heading,
            self.sets_summary_text,
            self.manage_sets_button,
            width,
        )
        self.cards_card.width = width
        self.cards_card.content = self._build_action_card_content(
            self.cards_heading,
            self.cards_summary_text,
            self.manage_cards_button,
            width,
        )
        self.progress_card.width = width
        self.progress_card.content.width = inner
        self.progress_header_row.width = inner
        self.weekly_chart.set_width(inner)
        self.update_if_mounted()
