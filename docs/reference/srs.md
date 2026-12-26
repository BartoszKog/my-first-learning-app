# SRS scheduler

Source: `data/srs.py`

Pure SM-2 spaced-repetition scheduler with no database or UI dependencies:
rating enum (`ReviewRating`), immutable state/transition dataclasses, local
study-day calculation (`local_review_day`), interval scheduling with overdue
scaling, ease recovery, and deterministic fuzzing (`schedule_next`), and
button preview formatting (`preview_intervals`, `format_interval`). Rules are
explained in [Daily SRS reviews](../concepts/daily-reviews.md#sm-2-scheduling).

::: learning_app.data.srs
