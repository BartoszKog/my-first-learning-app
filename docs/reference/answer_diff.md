# Answer diff

Source: `data/answer_diff.py`

Letter-level diff and close-typo matching between a typed answer and the stored
answer. After a close or wrong non-blank Check, `WordField.feedback` shows the
typed text with `wrong` runs struck through and `missing` runs inserted. Below
`CLOSE_MATCH_RATIO` the typed text is shown without marks. Length-scaled
Damerau-Levenshtein helpers (`is_close_typo`, `max_typo_distance`,
`damerau_levenshtein_distance`) decide when a near-miss typo highlights in
orange and offers **Count as correct**. See
[UI components](../concepts/ui-components.md).

::: learning_app.data.answer_diff
