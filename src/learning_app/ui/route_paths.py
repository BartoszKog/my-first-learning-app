"""Canonical path constants for every application route.

Shell-route constants identify destinations hosted by shared application
chrome. Deep-route constants identify views pushed above that shell.

Attributes:
    HOME_ROUTE: Learning-sets shell at ``/``.
    REVIEW_ROUTE: Daily SRS reviews hub shell at ``/review``.
    STATS_ROUTE: Unified statistics shell at ``/stats``.
    IMPORT_EXPORT_ROUTE: Import and export shell.
    SETTINGS_ROUTE: Settings shell with reduced chrome.
    INFO_ROUTE: Information shell with reduced chrome.
    CREATE_SET_ROUTE: Deep form for creating a new set.
    SET_EDIT_ROUTE: Deep form for editing an existing set.
    SET_SETTINGS_ROUTE: Deep form for one set's learning and TTS settings.
    SET_LEARN_ROUTE: Deep learn-mode entry for a set.
    SET_LEARN_SESSION_ROUTE: Deep active learn session for a set.
    SET_STATS_ROUTE: Deep statistics screen for one learning set.
    REVIEW_SETS_ROUTE: Deep selector for which sets participate in daily reviews.
    REVIEW_CARDS_ROUTE: Deep manager for searching, filtering, and excluding flashcards.
    REVIEW_STATS_ROUTE: Deep statistics screen with maturity, heatmap, retention, and forecast.
    REVIEW_SESSION_ROUTE: Deep active SRS flashcard review session.
"""

HOME_ROUTE = "/"
REVIEW_ROUTE = "/review"
STATS_ROUTE = "/stats"
IMPORT_EXPORT_ROUTE = "/import-export"
SETTINGS_ROUTE = "/settings"
INFO_ROUTE = "/info"
CREATE_SET_ROUTE = "/create-set"
SET_EDIT_ROUTE = "/set/edit"
SET_SETTINGS_ROUTE = "/set/settings"
SET_LEARN_ROUTE = "/set/learn"
SET_LEARN_SESSION_ROUTE = "/set/learn/session"
SET_STATS_ROUTE = "/set/stats"
REVIEW_SETS_ROUTE = "/review/sets"
REVIEW_CARDS_ROUTE = "/review/cards"
REVIEW_STATS_ROUTE = "/review/stats"
REVIEW_SESSION_ROUTE = "/review/session"
