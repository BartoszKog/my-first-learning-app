# Review preferences

Source: `ui/review_preferences.py`

Process-wide daily SRS review limits loaded from and saved to
`SharedPreferences`, edited from Settings and reset by **Restore defaults**.
Preference keys and ownership are in
[State and persistence](../guides/state-and-persistence.md#daily-reviews).
Startup restore order is in [Startup](../architecture/startup.md). Queue
behavior is in [Daily SRS reviews](../concepts/daily-reviews.md#daily-queue).

::: learning_app.ui.review_preferences
