"""Home-screen summary tile that opens today's daily SRS flashcard review."""

from __future__ import annotations

import flet as ft

from learning_app.data.review_service import (
    ReviewDashboardSummary,
    get_review_dashboard_summary,
)
from learning_app.ui.app_session import AppSession
from learning_app.ui.navigation import navigate_to, push_view
from learning_app.ui.route_paths import REVIEW_ROUTE, REVIEW_SESSION_ROUTE


class DailyReviewTile(ft.Card):
    """Entry card shown above set tiles on Home for daily SRS flashcards."""

    def __init__(self, summary: ReviewDashboardSummary | None = None):
        super().__init__()
        self.summary = summary if summary is not None else get_review_dashboard_summary()
        self.margin = 5

        has_due = self.summary.today_queue_count > 0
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
        self.subtitle_text = ft.Text(self._subtitle_label(), size=13)
        self.list_tile = ft.ListTile(
            leading=leading_icon,
            title=self.title_text,
            subtitle=self.subtitle_text,
            trailing=self.manage_button,
            on_click=self.on_tile_click,
            content_padding=ft.Padding.only(left=12, right=4, top=4, bottom=4),
            horizontal_spacing=10,
            min_height=72,
        )
        self.content = self.list_tile

    def _title_label(self) -> str:
        count = self.summary.today_queue_count
        if count > 0:
            noun = "card" if count == 1 else "cards"
            return f"Daily review · {count} {noun}"
        return "Daily review"

    def _subtitle_label(self) -> str:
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
            return f"Tap to start flashcards ({breakdown})" if breakdown else "Tap to start flashcards"
        if s.extra_available_count > 0:
            if (
                s.reviewed_today == 0
                and s.extra_due_available == 0
                and s.daily_new_limit == 0
            ):
                return f"New cards paused · {s.extra_new_available} new available"
            extra_parts: list[str] = []
            if s.extra_due_available > 0:
                extra_parts.append(f"{s.extra_due_available} due")
            if s.extra_new_available > 0:
                extra_parts.append(f"{s.extra_new_available} new")
            detail = ", ".join(extra_parts) if extra_parts else f"{s.extra_available_count} more"
            return f"Daily goal reached ({s.reviewed_today} done) · {detail} waiting"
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
