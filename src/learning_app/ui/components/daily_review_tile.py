"""Home-screen summary tile that opens today's daily SRS flashcard review."""

from __future__ import annotations

import flet as ft

from learning_app.data.review_service import (
    ReviewDashboardSummary,
    get_review_dashboard_summary,
)
from learning_app.ui.app_session import AppSession
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.navigation import navigate_to, push_view
from learning_app.ui.route_paths import REVIEW_ROUTE, REVIEW_SESSION_ROUTE


class DailyReviewTile(ft.Card):
    """Entry card shown above set tiles on Home for daily SRS flashcards."""

    _LIST_TILE_CHROME_PX = 170.0
    _SUBTITLE_CHAR_PX = 7.0

    def __init__(
        self,
        summary: ReviewDashboardSummary | None = None,
        *,
        body_width: float | None = None,
    ):
        super().__init__()
        self.summary = summary if summary is not None else get_review_dashboard_summary()
        self._body_width: float | None = body_width
        self.margin = 5

        has_due = self.summary.today_queue_count > 0
        dark = AppTheme.is_dark_mode()
        accent = ft.Colors.TEAL_300 if dark else ft.Colors.TEAL_700
        leading_icon = ft.Icon(
            ft.Icons.STYLE if has_due else ft.Icons.CHECK_CIRCLE_OUTLINE,
            color=ft.Colors.TEAL if has_due else ft.Colors.BLUE_GREY_400,
        )
        self.manage_button = ft.IconButton(
            icon=ft.Icons.TUNE,
            tooltip="Open Daily reviews",
            on_click=self.on_manage_click,
        )
        self.title_text = ft.Text(self._title_label(), size=16, weight=ft.FontWeight.BOLD)
        self.count_badge_text = ft.Text(
            self._count_badge_label(),
            size=12,
            weight=ft.FontWeight.W_600,
            color=accent,
            no_wrap=True,
        )
        self.count_badge = ft.Container(
            content=self.count_badge_text,
            padding=ft.Padding.symmetric(horizontal=8, vertical=2),
            border_radius=12,
            bgcolor=ft.Colors.with_opacity(0.14 if dark else 0.10, accent),
            border=ft.Border.all(1, ft.Colors.with_opacity(0.45 if dark else 0.35, accent)),
            visible=has_due,
        )
        self.title_row = ft.Container(
            content=ft.Row(
                [self.title_text, self.count_badge],
                wrap=True,
                spacing=6,
                run_spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.only(bottom=2),
        )
        self.subtitle_text = ft.Text(self._subtitle_label(body_width), size=13)
        self.list_tile = ft.ListTile(
            leading=leading_icon,
            title=self.title_row,
            subtitle=self.subtitle_text,
            trailing=self.manage_button,
            on_click=self.on_tile_click,
            min_height=72,
        )
        self.content = self.list_tile

    def apply_width(self, body_width: float | None) -> None:
        """Show the full breakdown only when it fits on one line at ``body_width``."""
        self._body_width = body_width
        self.subtitle_text.value = self._subtitle_label(body_width)

    def _fits_single_line(self, text: str, body_width: float | None) -> bool:
        if body_width is None:
            return True
        available_px = max(0.0, float(body_width) - self._LIST_TILE_CHROME_PX)
        return (len(text) * self._SUBTITLE_CHAR_PX) <= available_px

    def _title_label(self) -> str:
        return "Daily review"

    def _count_badge_label(self) -> str:
        count = self.summary.today_queue_count
        if count > 0:
            noun = "card" if count == 1 else "cards"
            return f"{count} {noun}"
        return ""

    def _subtitle_label(self, body_width: float | None = None) -> str:
        s = self.summary
        if s.today_queue_count > 0:
            parts: list[str] = []
            if s.today_due_count > 0:
                parts.append(f"{s.today_due_count} due")
            if s.today_new_count > 0:
                parts.append(f"{s.today_new_count} new")
            if s.extra_available_count > 0:
                parts.append(f"{s.extra_available_count} more waiting")
            breakdown = " · ".join(parts)
            full_label = (
                f"Tap to start flashcards ({breakdown})"
                if breakdown
                else "Tap to start flashcards"
            )
            if breakdown and not self._fits_single_line(full_label, body_width):
                return "Tap to start flashcards"
            return full_label
        if s.extra_available_count > 0:
            if (
                s.reviewed_today == 0
                and s.extra_due_available == 0
                and s.daily_new_limit == 0
            ):
                full_label = f"New cards paused · {s.extra_new_available} new available"
                if not self._fits_single_line(full_label, body_width):
                    return "New cards paused"
                return full_label
            extra_parts: list[str] = []
            if s.extra_due_available > 0:
                extra_parts.append(f"{s.extra_due_available} due")
            if s.extra_new_available > 0:
                extra_parts.append(f"{s.extra_new_available} new")
            detail = ", ".join(extra_parts) if extra_parts else f"{s.extra_available_count} more"
            full_label = f"Daily goal reached ({s.reviewed_today} done) · {detail} waiting"
            if not self._fits_single_line(full_label, body_width):
                return f"Daily goal reached ({s.reviewed_today} done)"
            return full_label
        if s.total_in_reviews > 0:
            return "All caught up for today"
        return "Mark words as Known to start daily flashcards"

    def on_tile_click(self, e):
        if AppSession.is_navigation_disabled():
            return
        page = getattr(e, "page", None) or AppSession.get_page()
        if page is None:
            return
        if self.summary.today_queue_count > 0:
            push_view(page, REVIEW_SESSION_ROUTE)
        else:
            navigate_to(page, REVIEW_ROUTE)

    def on_manage_click(self, e):
        if AppSession.is_navigation_disabled():
            return
        page = getattr(e, "page", None) or AppSession.get_page()
        if page is None:
            return
        navigate_to(page, REVIEW_ROUTE)
