# Learning algorithm

Source: `data/app_data.py` (`AppData`)

Learn sessions keep one set in memory as an `AppData` instance. The four
statistics columns on each row drive which items are drawn next. After every
graded Check that card is written by id, so progress survives leaving the
screen. The whole frame is not saved: `draw_index_group` sorts rows, and a
full save would store that order as new positions.

```mermaid
flowchart LR
    DB[Card rows in SQLite] --> Load[AppData.__init__ / refresh]
    Load --> Group[draw_index_group]
    Group --> Row[current row]
    Row --> Answer[good / bad answer]
    Answer --> DB
```

Catalog CRUD and path resolution stay outside this class. See
[Data and storage](../architecture/data-and-storage.md). UI learn controls such
as `BaseWordField` in `ui/components/base_word_field.py` construct `AppData`
when a learn session starts; they do not reimplement queue rules.

## Statistics columns

Each set row stores four columns from `StatsColumns`, plus `checks` and three
scheduling columns (`streak`, `last_checked_step`, `last_checked_at`). `checks`
counts graded Checks on that card (bad answers are `checks - correct_answers`),
used by both the queue/mastery rules and `WordListMenu`'s **Hardest** chip.
Each `LearningSet` also stores a monotonic `practice_step` counter that
advances on every graded Check in that set. Both answer helpers update these
fields, then write that card, the set's `practice_step`, and the open visit
when one exists.

| Column | Type | Meaning in the algorithm |
| --- | --- | --- |
| `correct_answers` | int | Lifetime count of correct answers for the row |
| `good_answer` | bool | Whether the latest answer was correct |
| `good_answers_in_a_row` | bool | Whether at least two consecutive answers were correct |
| `word_to_learn` | bool | Whether the row still needs the 3-streak confirmation path |
| `checks` | int | Graded Checks (`mistakes = checks - correct_answers`) |
| `streak` | int | Consecutive correct answers; reset to `0` on a wrong Check |
| `last_checked_step` | int | Set `practice_step` of the last graded Check (`0` if never checked) |
| `last_checked_at` | datetime | UTC timestamp of the last graded Check (daily SRS schedules live separately in `card_review`) |

Developers often write the three booleans as `good_answer` /
`good_answers_in_a_row` / `word_to_learn`, abbreviated `G/S/W` or as a
`0/0/0` triple in user-facing copy.

| Named state | `G/S/W` | Typical meaning |
| --- | --- | --- |
| Unknown | `0/0/1` | Failed recently; marked to learn (`streak == 0`) |
| Unverified | `0/0/0` | Not yet confirmed through practice (`streak == 0`) |
| Unconfirmed known | `1/0/0`, `1/0/1`, `1/1/1` | Correct recently (`streak` 1 or 2) but not yet Known |
| Known | `1/1/0` | Required consecutive streak reached (2 without mistakes, 3 after a mistake); auto-enrolled into [Daily SRS reviews](daily-reviews.md) starting tomorrow |

`number_of_known_words()` counts the Known triple. Progress reset uses
module-level `set_default_progress(file_name)`, which sets the four columns,
`checks`, `streak`, `last_checked_step`, `last_checked_at`, and the set's
`practice_step` back to their defaults. Visit rows and existing `card_review`
SRS schedules stay.

## Drawing a practice group

`draw_index_group()` builds the row indexes for the current round without
mutating row order in `self.words`. Group size is that set's effective
`queue_size`. A `NULL` override uses the Settings slider for the set's kind
(`LearnPreferences`); a stored value is clamped to the same range:

| Kind | Settings label | Range | Default |
| --- | --- | --- | --- |
| `words` | Word formations | 3–10 | 5 |
| `definitions` | Definitions | 4–15 | 10 |

`AppData.__init__` sets `kind` and loads `practice_step` before the first draw,
so a new session uses the set's limit. A change on Settings or on
`/set/settings` applies the next time `draw_index_group` runs (session start
and a new `AppData`). The group already drawn stays as it is.

To avoid burying confirmations behind dozens of unseen cards in larger sets,
`draw_index_group()` caps the active in-progress working set at
`working_cap = 3 * queue_size` and applies difficulty-based cooldowns measured
against `practice_step - last_checked_step`:

- `0/0/1` (failed): cooldown `0` (due immediately on the next round).
- `1/0/1` (hard, `streak == 1`): cooldown `queue_size` (~1 round later).
- `1/0/0` (easy, `streak == 1`) and `1/1/1` (hard, `streak == 2`): cooldown
  `2 * queue_size` (~2 rounds later).

Selection fills up to `queue_size` in three steps:

1. Add due active rows (`elapsed >= cooldown`), prioritizing `0/0/1`, then
   hard `1/0/1` / `1/1/1`, then easy `1/0/0` (breaking ties by more mistakes,
   more overdue steps, and fewer `correct_answers`).
2. While `active_count < working_cap`, fill remaining slots with Unverified
   rows (`0/0/0`), preferring lower `correct_answers`.
3. If the group is still shorter than `queue_size` (for example, `working_cap`
   is full or the set is small), fill from remaining waiting active rows
   ordered by oldest `last_checked_step` first.
4. Shuffle the selected indexes into `current_group_of_indexes`.

```python
count = self.words.draw_index_group(save_indexes_in_class_art=True)
if count == 0:
    # nothing left to practice in this session setup
    ...
```

When `save_indexes_in_class_art=True`, a snapshot of the initially drawn unique
indexes is also stored on `AppData.last_group_of_indexes` for UI helpers such
as `was_this_index_drawn()` (the learn menu **Previous session** chip). That
list is kept when leaving a session — including forced back — so the chip still
reflects the queue the user had started. Leaving the learn menu via its Back
button clears the list through `delete_last_group_of_indexes()`.

`draw_new_row()` advances through the group. `it_is_not_last_index_of_group()`
reports whether more indexes remain before the group is cleared.
`requeue_current_row(offset)` inserts the current row index later in
`current_group_of_indexes` for deferred retries.

## Answer transitions

Both answer helpers mutate the current row, advance `practice_step`, and
persist that card immediately.

### Correct: `good_answer_at_current_row()`

- Increments `correct_answers`, `checks`, `streak`, and `practice_step`.
- Records `last_checked_step` and UTC `last_checked_at`.
- Sets `required_streak = 3` when the card has any lifetime mistakes
  (`checks - correct_answers >= 1`) or entered with `word_to_learn == True`;
  otherwise `required_streak = 2`.
- Sets `good_answer = True`, `good_answers_in_a_row = (streak >= 2)`, and
  `word_to_learn = (required_streak == 3 and streak < required_streak)`.
  - Clean card path: `0/0/0` -> `1/0/0` -> `1/1/0` (Known in 2).
  - Hard card path: `0/0/1` -> `1/0/1` -> `1/1/1` -> `1/1/0` (Known in 3).

### Incorrect: `bad_answer_at_current_row()`

- Resets `streak` to `0`, increments `checks` and `practice_step`, and records
  `last_checked_step` and UTC `last_checked_at`.
- Sets `G/S/W` to `0/0/1` so the next round prioritizes the row.

```python
if answer_ok:
    self.words.good_answer_at_current_row()
else:
    self.words.bad_answer_at_current_row()
```

Those helpers run only on the **first** graded Check of a card in a session.
When a Check is a close typo (orange highlight), grading, progress, and retry
scheduling wait until the user picks **Next** (wrong) or **Count as correct**
(correct); leaving the session before choosing does not write statistics.

## Retry until correct {#retry-until-correct}

Retry is a session-level UI rule driven by the set's effective
`retry_until_correct` (a stored override, or `LearnPreferences` when `NULL`).
Check always becomes **Next** so the session never blocks on one card. When
retry is on:

1. The first wrong Check (or choosing **Next** on a close typo) calls
   `bad_answer_at_current_row()` once and marks the card as already graded for
   this session.
2. The card is re-inserted later in the session queue via
   `AppData.requeue_current_row(offset)`. Base offset is `3` for cards with no
   prior mistakes and `2` for cards with prior mistakes; repeated misses of the
   same card in the same session shorten the offset down to `1` (`3 -> 2 -> 1`
   or `2 -> 1`). If no other cards remain, Next returns to the card directly.
3. Subsequent Checks of that card in the same session only compare the typed
   answer and do not write statistics or visit counters again.
4. On definition cards the session progress bar increments by `1` only when
   the card is finally answered correctly (or on Check when retry is off). On
   word-formation cards while retry is on, each Check adds the share of fields
   newly answered correctly on that attempt (one of four fields is `0.25`);
   fields already locked from an earlier attempt are not counted again, close
   fields count when accepted via **Count as correct**, and all attempts on one
   card still add up to `1`.

On word-formation sets, `WordFields` saves the card's prompt word and already-
green fields per session so that when the card returns later, correct fields
stay filled and locked while only missed fields need typing again. On
definition sets, a returning card renders identically to its first appearance.

The app default is loaded at startup and edited from Settings. One set can
store its own value from `/set/settings` — see
[Learning](../guides/state-and-persistence.md#learning) and
[Per-set settings](../architecture/data-and-storage.md#per-set-settings).

## Example sentences {#example-sentences}

`WordDefinitionField` reads the card's `example_sentence` and the set's
effective `example_mode` when the card is drawn. A card without a valid
example shows nothing.

| Mode | Before Check | After Check |
| --- | --- | --- |
| `off` | hidden | hidden |
| `after_check` | hidden | full sentence, answers highlighted |
| `hint` (default) | sentence with each gap as `_____` | full sentence, answers highlighted |

Each pair is one blank `_____`, so `{precious time}` is a single blank.

A filled gap shows its first `/` form. When a card returns later in the session
under `retry_until_correct`, it follows the same rule as its first appearance:
`hint` shows blank gaps before Check and `after_check` keeps the example hidden
until Check.

A Check is also correct when the blank gaps are on screen (`hint` mode) and the
typed text is every gap in order, separated by spaces, commas, or semicolons.
For `I {keep} him {in line}.` the gap answer is `keep in line` or
`keep, in line`. Each gap accepts any of its `/` forms. The field then shows
the card's `word`. A correct first Check records the same statistics as typing
the word. A correct deferred retry does not write statistics again.

The word list shows that filled sentence on a definition card whenever the
card has an example. Its speaker is on by default and can be turned off in
Settings or in that set's settings.

## Progress helpers

| Method | Use |
| --- | --- |
| `number_of_known_words()` | Count Known rows (`1/1/0`) |
| `number_of_learning_words()` | Count rows still in the learning mix |
| `number_of_all_words()` | Total rows in the loaded set |
| `progress_points()` / `max_progress_points()` | Weighted learn-menu bar value and its maximum, in tenth-word units |
| `are_all_words_learned()` | `True` when known count equals total |
| `is_one_correct_from_known(index=None)` | `True` when one more correct answer would mark the row Known (`1/0/0` or `1/1/1`), used for the blue Known hint |
| `get_set_learn_progress(file_name)` | Module helper: `(units, max_units)` in tenth-word weights for Home tiles and the learn-menu bar |
| `refresh()` | Reload the set and `practice_step` from the database into `words` after an external reset |
| `set_default_progress(file_name)` | Module helper: wipe card stats, scheduling fields, and `practice_step`; visits and SRS schedules stay |

`get_set_learn_progress` does not start a learn session. Both it and
`progress_points()` call `count_progress_units`: Known `1/1/0` rows count as
`1` (`10` units), `1/0/0` and `1/1/1` rows (one confirmation left to Known)
count as `0.5` (`5` units), `1/0/1` rows (hard cards with one consecutive
correct answer) count as `0.3` (`3` units), other checked rows (`0/0/1`) count
as `0.1` (`1` unit), and unverified `0/0/0` as `0`, stored as
`known * 10 + one_step_left * 5 + relearning_one * 3 + checked` over
`total * 10`. A wrong answer on an unconfirmed-known row lowers the bar. Home
`ContentTile` bars use this helper; returning to Home refreshes the tile list
so the strip matches the database.

Learn UI uses `are_all_words_learned()` before starting a session and may offer
`set_default_progress` when every row is Known.

## Ownership boundaries

| Concern | Owner |
| --- | --- |
| Path and catalog | `FilePathManager`, `repository`, module-level `app_data` helpers |
| Queue and answer rules | `AppData` |
| Retry-until-correct flag | Effective set value; `NULL` uses `LearnPreferences` |
| Practice-queue size | Effective set `queue_size`; `NULL` uses `LearnPreferences`; `draw_index_group` reads it |
| Example sentence mode | Effective set `example_mode`; `NULL` uses `LearnPreferences`; `WordDefinitionField` reads it |
| Open visit counters | `set_opened`, updated with the graded card while `/set/learn` is on the stack |
| Daily SRS schedules after Known | `data/srs.py` and `data/review_service.py` — see [Daily SRS reviews](daily-reviews.md) |
| Presenting fields / buttons | `ui/components/` learn controls and `WordListMenu` |
| Transient UI chrome lock | `AppSession` — never learning statistics |

Do not keep a second copy of row statistics in screen fields or session bags.
Reload with `refresh()` or construct a new `AppData` when the set may have
changed outside the session.

## Continue reading

- [Daily SRS reviews](daily-reviews.md)
- [Data and storage](../architecture/data-and-storage.md)
- [UI components](ui-components.md)
- [State and persistence](../guides/state-and-persistence.md)
- [App data API](../reference/app_data.md)
- [Learn preferences API](../reference/learn_preferences.md)
- [Constants API](../reference/constants.md)
