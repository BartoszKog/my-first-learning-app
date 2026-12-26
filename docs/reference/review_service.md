# Review service

Source: `data/review_service.py`

SQLite persistence, enrollment, queue assembly, grading, single-step undo,
card/set exclusion toggles, and progress statistics for daily SRS flashcard
reviews. Screens call this module directly rather than querying `card_review`
or `review_log` themselves. Concepts and queue rules are in
[Daily SRS reviews](../concepts/daily-reviews.md); table schemas are in
[Data and storage](../architecture/data-and-storage.md).

::: learning_app.data.review_service
