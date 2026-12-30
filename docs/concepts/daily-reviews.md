# Daily SRS reviews

Sources: `data/srs.py`, `data/review_service.py`, `ui/review_preferences.py`

Once a card reaches **Known** (`1/1/0`) in a learning set, it leaves that set's
practice queue and enters an Anki-style **daily spaced-repetition (SRS)**
flashcard queue across sets. Scheduling state and review history live in their
own SQLite tables (`card_review` and `review_log`), completely decoupled from
the set's `Card` learning columns.

```mermaid
flowchart LR
    Learn["Known (1/1/0)<br/>enroll_card_if_known"] --> CR["card_review table"]
    CR --> Queue["build_review_queue<br/>(daily caps)"]
    Queue --> Session["ReviewSessionControl<br/>+ SM-2 grading"]
    Session --> CR
    Session --> Stats["review_log &<br/>/review/stats"]
```

Set learning queue rules stay in [Learning algorithm](learning-algorithm.md).
Table schemas and foreign-key rules are in
[Data and storage](../architecture/data-and-storage.md).

## Enrollment and decoupling {#enrollment-and-decoupling}

- **Auto-enrollment on Known:** Whenever `save_card_answer()` saves a card in
  state `1/1/0`, `enroll_card_if_known()` creates a `card_review` row with
  `due_date = tomorrow` (using `local_review_day()`, which rolls over at
  `04:00` local time) and `interval_days = 0`, `repetitions = 0`,
  `ease_factor = 2.5`.
- **Pre-existing Known cards:** Cards already marked `1/1/0` without a
  `card_review` row (for example after an import with statistics or upgrading
  an older database) remain eligible and enter gradually under the daily
  new-card quota. Auto-enrolled cards whose `due_date` has arrived take
  priority ahead of pre-existing `Known` cards within that quota.
- **Survives edits, resets, and lapses:** Once a card has a `card_review` row,
  it stays in daily reviews across `EditSetMenu` edits (which preserve
  `card_id`), **Set default progress** (`reset_card_progress()`), and `Again`
  grades. Deleting the card or set cascades to `card_review` and `review_log`.
- **Manual exclusion:** Excluding a card (from `/review/session` or
  `/review/cards`) sets `card_review.excluded = True` so `enroll_card_if_known`
  never re-enrolls it automatically. Restoring it from `/review/cards` clears
  the flag.
- **Per-set inclusion:** Each `learning_set` row has `include_in_reviews`
  (default `True`), toggled on `/set/settings` or `/review/sets`. This is a
  set-level flag, not an app-settings override (`Use app settings` does not
  reset it). Cards in excluded sets stay hidden from daily queues and hub
  totals until the set is re-included.

## SM-2 scheduling rules {#sm-2-scheduling}

`data/srs.py` is pure Python with no database or UI dependencies. Every
function accepts an explicit `today: date` so study-day rollovers (`04:00`
local time via `local_review_day()`) and transitions are deterministic.

| Rating | Button key | Regular review effect | In-session / same-day retry (`is_retry=True`) |
| --- | --- | --- | --- |
| **Again** (`1`) | `1` | `reps = 0`, `interval = 0`, `lapses += 1`, `ef = max(1.3, ef - 0.20)`, requeued after ~3 cards | Keeps `due_date = today` and requeues without stacking extra `ef` or `lapses` penalties |
| **Hard** (`2`) | `2` | At `reps == 0`: `ef = max(1.3, ef - 0.15)`, requeued after ~7 cards. At `reps >= 1`: `ef = max(1.3, ef - 0.15)`, `interval = max(3 if reps == 1 else prev + 1, round((interval + overdue / 4) * 1.2))` | Keeps `due_date = today` and requeues after ~7 cards without extra `ef` penalty |
| **Good** (`3`) | `3` | At `reps == 0`: `1d`. At `reps == 1`: `>= 6d`. At `reps >= 2`: `round((interval + overdue / 2) * ef)`. Gently recovers depressed `ef` by `+0.05` up to `2.5` (anti-ease-hell) | Graduates to `1d` (`reps = 1`) without changing `ef` |
| **Easy** (`4`) | `4` | `ef += 0.15`. At `reps == 0`: `4d`. At `reps == 1`: `>= 8d`. At `reps >= 2`: `round((interval + overdue) * ef * 1.3)` | Graduates to `2d` (`reps = 1`) without changing `ef` |

Additional scheduling safeguards:

- **Monotonic intervals:** For `reps >= 1`, `Hard < Good < Easy` is enforced
  strictly (`good >= hard + 1`, `easy >= good + 1`).
- **Overdue scaling:** Cards reviewed late receive partial overdue credit
  (`overdue / 4` on Hard, `overdue / 2` on Good, full `overdue` on Easy).
- **Deterministic interval fuzzing:** Intervals of `4` days or longer are
  shifted by a small deterministic offset seeded from `"{card_id}:{study_day}"`
  (`review_fuzz_seed()`), spreading future review spikes while ensuring
  preview labels (`preview_intervals()`) match the persisted interval.

## Daily queue, caps, and Review more {#daily-queue}

`build_review_queue()` assembles a session queue using `ReviewPreferences`:

| Preference key | Range | Default | Role |
| --- | --- | --- | --- |
| `review_daily_new_limit` | 0–50 | 15 | Max never-reviewed Known cards introduced per study day |
| `review_daily_review_limit` | 10–200 | 50 | Soft cap on total cards reviewed in one study day |

Queue assembly order:

1. **Pending same-day retries** (`interval_days == 0`, `due_date == today`,
   previously graded today) always re-enter first so unfinished lapses are not
   lost if the user leaves and returns.
2. **Due reviews** (`last_reviewed_at is not None`, `due_date <= today`),
   grouped into priority buckets and shuffled within each bucket so cards from
   different sets interleave naturally.
3. **New Known cards** (auto-enrolled cards due today first, then pre-existing
   unenrolled `Known` cards), bounded by the remaining `daily_new_limit` and
   remaining `daily_review_limit`.

After hitting a daily cap, the hub and session summary offer separate **Review
more** actions (`extra="due"` for up to 15 extra due cards, `extra="new"` for
up to 10 extra new cards) so the user can study beyond the soft cap on demand.

## Session interactions and undo {#session-interactions}

`ReviewSessionControl` (`/review/session`) presents a centered flashcard stage
for both definition cards (prompt definition → revealed word + optional filled
example + TTS) and word-formation cards (prompt form → revealed remaining
parts of speech):

- **Show answer:** Tap the primary button or press **Space** / **Ctrl+Enter**
  on desktop. On definitions sets with auto-speak enabled, revealing the answer
  speaks the word automatically via `AppSession.speak()`.
- **Grade:** Tap **Again** / **Hard** / **Good** / **Easy** or press `1`–`4`
  on desktop. Each button previews its next interval (`Soon`, `Later`, `1d`,
  `6d`, `2w`, `1mo`, …).
- **Single-step undo:** Top-bar undo button or **Ctrl+Z** reverts the most
  recent grade (`undo_review_grade()`) or in-session card exclusion
  (`undo_card_review_exclusion()`), restoring the queue, database state, and
  `review_log`.
- **In-session exclude:** Removes the current card from daily reviews (with a
  brief accidental-double-tap cooldown) and can be undone immediately with
  **Ctrl+Z** or restored later on `/review/cards`.
- **Pronunciation & back:** **Ctrl+S** speaks the revealed definition word;
  **Ctrl+B** navigates back.
- **Deleted cards:** If a card (or its set) is deleted while a review session
  is open, `record_review_grade()` and `exclude_card_from_review()` return
  `None` and `ReviewSessionControl` skips that card cleanly instead of failing.

## Progress statistics and charts {#progress-statistics}

`get_review_progress_stats()` aggregates `card_review` and `review_log` into
`ReviewProgressStats` for the hub (`/review`) and dedicated stats screen
(`/review/stats`):

- **Current & longest streak** plus **30-day active days** (based on
  `review_log.reviewed_date`).
- **7-day progress chart (`WeeklyReviewBarChart`):** Daily stacked bars with a
  mode toggle (ratings breakdown vs New/Review split + daily cap line) and
  tomorrow's projected due + planned new workload.
- **Card maturity (`MaturityDonutChart`):** Active reviewable cards grouped
  into New (`repetitions == 0` / unenrolled Known), Young (`interval < 21d`),
  and Mature (`interval >= 21d`).
- **Consistency heatmap (`ActivityHeatmap`):** Calendar heatmap scaling its
  visible weeks in 3-week steps with viewport width.
- **30-day retention (`RetentionSummaryBar`):** Non-`Again` retention rate and
  rating split over the last 30 study days.
- **14-day forecast (`ForecastBarChart`):** Upcoming due reviews plus projected
  new cards scheduled under `daily_new_limit` and `daily_review_limit`.

## Ownership boundaries

| Concern | Owner |
| --- | --- |
| Pure SM-2 math & interval formatting | `data/srs.py` |
| Enrollment, queue building, grading, undo, stats queries | `data/review_service.py` |
| SQLite tables (`card_review`, `review_log`, `learning_set.include_in_reviews`) | `data/models.py`, `data/repository.py` |
| Daily new/review limits | `ui/review_preferences.py` (`SharedPreferences`) |
| Home entry tile & progress charts | `ui/components/daily_review_tile.py`, `ui/components/review_charts.py` |
| Review Hub, Session, Sets, Cards, Stats screens | `ui/screens/review_*_control.py` |

## Continue reading

- [Learning algorithm](learning-algorithm.md)
- [Data and storage](../architecture/data-and-storage.md)
- [Routing and screens](../architecture/routing-and-screens.md)
- [State and persistence](../guides/state-and-persistence.md#daily-reviews)
- [SRS API](../reference/srs.md)
- [Review service API](../reference/review_service.md)
- [Review preferences API](../reference/review_preferences.md)
