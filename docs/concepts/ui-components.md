# UI components

Reusable controls under `ui/components/` build the bodies that routes host.
Screens and factories compose these pieces; they should not reimplement tile
lists, learn-session loops, or edit cards.

Route ownership is in
[Routing and screens](../architecture/routing-and-screens.md). Shared Home and
export tile instances are in [Body registry](body-registry.md). Learn-queue
rules are in [Learning algorithm](learning-algorithm.md).

## When to open this page

| Need | Look at |
| --- | --- |
| List sets, daily review entry, and tile actions | Tiles |
| Learn menu / session UI | Learn fields |
| Create or edit set rows | Edit cards |
| SRS progress and forecast charts | Review charts |
| Search bar over tiles | Search control |

There is no per-component API Reference page. Prefer this map plus the source
files under `ui/components/`.

## Tiles

| Class | Source | Role |
| --- | --- | --- |
| `TilesContainer` | `ui/components/tiles_container.py` | Scrollable list of set tiles; Home and export modes |
| `DailyReviewTile` | `ui/components/daily_review_tile.py` | Pinned Home entry card summarizing today's SRS queue and opening `/review` |
| `ContentTile` | `ui/components/content_tile.py` | One catalog entry and its actions |

`TilesContainer` loads the catalog through `get_file_names_and_titles`, builds
`ContentTile` children, and supports search filtering / focus used by Search
(refreshing while search is active re-syncs matching tiles and closes in-place
search automatically when no sets remain).
In Home mode it pins a `DailyReviewTile` above the set cards (hidden during
in-place search and in export mode) showing the ready count, compact due/new
pills on narrow phones or breakdown text on wider screens, and opening
`/review` (or launching a session directly). Keep `DailyReviewTile` and
`ContentTile` `ListTile` padding aligned so leading and trailing icons form
straight vertical columns.
A session-scoped sort dropdown (last used, date created newest-first, title,
use count) sits above the tiles outside search mode; Home and export stay in
sync via `BodyRegistry` when both are on-page. Home registers the container
with `BodyRegistry`; Import/Export does the same for export mode.

On Home, `ContentTile` also draws a 5 px bottom mastery strip from
`get_set_mastery_counts()` showing proportional segments across the five
learning states (`Known`, `1 step left`, `Learning`, `Retry`, `To learn`).
Export tiles omit the strip. Returning to Home refreshes the shared
`TilesContainer` so both `DailyReviewTile` and those strips stay current
after a learn or review session.

`ContentTile` opens learn, edit, or set settings via `push_view`, and offers
menu actions such as reset progress (`set_default_progress`), delete
(`delate_set`), and export through `AppSession.get_export_csv_picker()` with
`save_file(..., src_bytes=...)`. In export mode the tile is oriented toward
picking a set to save out rather than full Home management. Export copies the
set CSV only (built from the database, including `checks`). Per-set overrides stay on the set row.

```text
learning.sqlite → TilesContainer → DailyReviewTile (/review) + ContentTile (learn / edit / set settings / delete / export)
```

## Learn fields

| Class | Source | Role |
| --- | --- | --- |
| `BaseWordField` | `ui/components/base_word_field.py` | Shared learn menu/session loop over `AppData` |
| `WordFields` | `ui/components/word_fields.py` | Words-set UI (`*_words.csv`) |
| `WordDefinitionField` | `ui/components/word_definition_field.py` | Definitions-set UI (`*_definitions.csv`) |
| `ProgressBar` | `ui/components/controls.py` | Session progress display |
| `WordField` | `ui/components/controls.py` | Styled text field used in learn/edit forms |

Route factories construct `WordFields` or `WordDefinitionField` with
`session=False` (learn menu) or `session=True` (active session). Subclasses
supply the visible fields; `BaseWordField` owns starting/stopping the session,
calling `good_answer_at_current_row` / `bad_answer_at_current_row` on the
**first** Check of a card, and resetting progress when all words are learned.

When the set's effective **Retype until correct** is on, Check still turns into
**Next** after a wrong answer and re-inserts the missed card later in the same
session via `AppData.requeue_current_row()` until it is typed correctly. A
`NULL` override uses `LearnPreferences`. Extra attempts do not call the answer
helpers. On word-formation cards, `WordFields` saves the prompt and already-
green fields per session so returning cards keep correct fields filled and
locked while only resetting missed forms, and `session_progress_delta()` adds
the share of newly correct fields (`1 / answerable`) to the session
`ProgressBar` without double-counting locked fields.

A wrong Check replaces the typed text with the stored answer. When the field
was not blank, `WordField.feedback` (a `Text` each screen places right under
its field) shows `Your answer:` with the typed letters. Wrong letters are red
and struck through, and missing letters are inserted in green and
underlined. The diff comes from `answer_diff.diff_answer` against the closest
slash alternative. Text too different from the answer is shown without marks.
`reset`, `disable`, and a correct answer hide it, so Next starts clean.

When every non-exact field on a card is a close typo (evaluated by
`answer_diff.is_close_typo` using length-scaled Damerau-Levenshtein distance,
plus `example_sentence.closest_gap_typo` when definition blank gaps are shown),
those fields highlight in orange instead of red and a secondary **Count as
correct** button appears below **Next**. Grading, session progress, and retry
scheduling wait for the user's choice: **Next** (or **Ctrl+Enter**) counts the
card as wrong, while **Count as correct** (or **Ctrl+Shift+Enter** on desktop)
counts the whole card as correct and advances to the next card. On
word-formation cards, if any field is clearly wrong (or blank), the whole card
is graded wrong immediately without offering **Count as correct**.

`WordDefinitionField` adds a speaker button to the right of Check. It stays
disabled until Check reveals the word, then `AppSession.speak` plays the
**word** column (not the definition) in the set's effective language. An
`NULL` `tts_language` uses `TtsPreferences`. Optional auto-speak after
Check uses the set's effective flag and does not show error snackbars.
Repeating the same cached file skips the load wait so the speaker can replay
immediately. Advancing to the next card (`set_next_word`) or unmounting
cancels in-flight speech (`AppSession.cancel_speech`) and ignores stale TTS
completions via a generation counter. During a definitions session, **Ctrl+S**
triggers the same pronunciation as the speaker button (only while the word is
revealed).

When the card is one correct answer from Known (`1/0/0`, or `1/1/1` on the
3-streak path), the session shows a blue line above the progress bar before
Check: "A correct answer will mark this card as Known." The line hides after
Check, including while the button says Next. On a desktop session a shortcut
bar sits at the bottom of the view: **Ctrl+Enter** follows Check / Next,
**Ctrl+B** is Back, **Ctrl+S** appears for definitions only after the word is
revealed, and **Ctrl+Shift+Enter** appears only while **Count as correct** is
available. Phones and tablets (Android, iOS) omit that bar and do not register
those session shortcuts.

`WordListMenu` in `ui/screens/word_list_menu.py` sits beside these controls for
the learn menu list; it is a screen helper, not under `components/`. It renders
`SetMasteryBar` (5-state segmented bar with a balanced 1-row or 3+2 legend),
dot-led filter chips with live counts (`All`, `Previous session`, `Hardest`,
`Retry`, `Learning`, `To learn`, `Known` — where `Learning` groups both
`Learning` and `1 step left` cards under a shared orange border so users cannot
peek at which specific cards are one step away from `Known`), and a responsive
bottom bar (`Back` collapses to an icon button on narrow screens while `Start`
stays full alongside `/set/stats` and `/set/settings` icon buttons). **Hardest** includes every card with at least
one mistake (`checks - correct_answers >= 1`, including `Known` cards), sorted
by most mistakes first and then lower accuracy (`correct_answers / checks`),
shows a muted mistake/accuracy footer on cards in that view only, and displays
`No mistakes yet.` when none qualify. Speaker buttons on the list follow the
set's effective speaker flags. A definition card also shows its example with
the gaps filled when the card has one. The example speaker follows
`speakers_example` and reads that filled sentence.

**Ctrl+Enter** activates the primary action on these screens: **Start** on the
word list, and **Check** / **Next** during a learn session on a non-mobile
device. When **Count as correct** is shown for a close typo,
**Ctrl+Shift+Enter** accepts the card as correct and advances.
After either shortcut (and when a session starts), focus moves to the first
empty editable answer field so typing can continue without a mouse click. Learn
and Deep screens push those actions through `ui/keyboard_shortcuts.py` with
`owner=self` while mounted so covered views underneath the active view cannot
intercept shortcuts. App-wide **Ctrl+B** calls a screen-registered back handler
when its owner is in the active view (edit-set: same as **Back**, including
unsaved-changes confirm), otherwise `go_back`; see
[Navigation](../guides/navigation.md). The word-list and edit-set **Back**
button tooltips show that shortcut. **Ctrl+S** is registered while mounted for
edit-set **Save**, and for pronunciation in definitions sessions while the word
is revealed.

Responsive widths for learn fields come from
[Layout](../guides/layout.md) (`form_width` and field-width helpers).

## Edit cards

| Class | Source | Role |
| --- | --- | --- |
| `EditCardBase` | `ui/components/edit_cards.py` | Shared card validation and field wiring |
| `EditCardWords` | same | Words-set row editor |
| `EditCardDefinitions` | same | Definitions-set row editor |

`EditSetMenu` builds a list of edit cards for the open set. Cards wrap the
content columns for the set kind, track whether the user has edited them
before save, and scale their field widths responsively via `set_field_width()`
(`EDIT_CARD_FIELD_MIN_WIDTH` on narrow phones and `EDIT_CARD_FIELD_WIDTH_RATIO`
of `form_width` on wide screens), while the action button row wraps within
`form_width` on narrow screens. While mounted it registers **Ctrl+B** for
**Back** and **Ctrl+S** for **Save** (same paths as those buttons, including
the unsaved-changes dialog on back); the buttons show shortcut tooltips. Prefer
extending `EditCardBase` over copying field layout into a new screen.

`EditCardDefinitions` adds an example field. The help text asks for 1 to 4
`{}` with a word or phrase inside. The preview highlights each gap. A blank
field means the card has no example.

## Review and learning charts

| Class | Source | Role |
| --- | --- | --- |
| `WeeklyReviewBarChart` | `ui/components/review_charts.py` | 7-day stacked SRS progress chart (Ratings vs New/Review mode with daily cap line + tomorrow forecast) |
| `MaturityDonutChart` | same | Donut breakdown of active SRS cards (New, Young, Mature >= 21d) |
| `ActivityHeatmap` | same | Calendar consistency heatmap scaling in 3-week steps with viewport width (teal or blue palette + custom tooltips) |
| `RetentionSummaryBar` | same | 30-day non-`Again` retention rate and rating split bar |
| `ForecastBarChart` | same | 14-day projected due + planned new workload chart |
| `SetMasteryBar` | `ui/components/learning_charts.py` | Compact 5-state mastery bar with balanced 1-row (5) or 2-row (3+2) legend for `WordListMenu` |
| `SetMasteryDonutChart` | same | 5-state mastery donut (`Known`, `1 step left`, `Learning`, `Retry`, `To learn`) |
| `SetAccuracyBar` | same | Accuracy percentage bar with optional `Show Hardest` shortcut |
| `RecentSessionsBarChart` | same | Up to 7 recent set sessions with `Correct / Mistakes` and `Accuracy %` toggle |
| `CombinedWeeklyBarChart` | same | 7-day stacked activity bar combining `Learning sets` and `SRS reviews` |

`ReviewHubControl` (`/review`) embeds `WeeklyReviewBarChart`, while
`ReviewStatsControl` (`/review/stats`) composes the SRS charts.
`SetStatsControl` (`/set/stats`) composes the per-set learning charts, and
`GlobalStatsControl` (`/stats`) unifies Learning sets and SRS activity behind
`All` / `Learning sets` / `SRS reviews` scope chips. All charts adapt colors to
`AppTheme`.

## Search control

| Class | Source | Role |
| --- | --- | --- |
| `SearchControl` | `ui/components/search_control.py` | Search field plus next/previous match over a `TilesContainer` |

In-place search (`ui/inplace_search.py`) hosts `SearchControl` as the shared
AppBar title over the Home or export `TilesContainer` from `BodyRegistry`.
The field uses a slightly lighter teal fill with white text and icon buttons.
On roomy screens its width matches the tiles (`body_width`); on compact
screens it fills the AppBar. Filtering stays on that existing instance; the
control only drives the pattern and focus. Closing restores the greeting or
route title, bottom bar, and FAB (and the Import/Export tab bar plus export
tip when searching export). System back closes in-place search the same way
as the search close button, without popping the shell route.

## Ownership checklist

| Concern | Owner |
| --- | --- |
| Which route hosts which body | `route_registry` / screen map |
| Shared Home/export tile instance | `BodyRegistry` |
| Practice queue and stats | `AppData` |
| Daily SRS schedules, queues, and stats | `data/srs.py` and `data/review_service.py` |
| Learn-session retry and queue size | Effective set value on the set row; `NULL` uses `LearnPreferences`. Check and `draw_index_group` read it |
| Daily SRS new/review caps | `ReviewPreferences` (`SharedPreferences`); per-set inclusion lives on `learning_set.include_in_reviews` |
| TTS language, auto-speak, word-list speakers | Effective set value; `NULL` uses `TtsPreferences` |
| Tile list / learn loop / edit cards / review charts | `ui/components/` |
| Screen chrome and navigation | Shell chrome + navigation helpers |

## Continue reading

- [Routing and screens](../architecture/routing-and-screens.md)
- [Body registry](body-registry.md)
- [Learning algorithm](learning-algorithm.md)
- [Daily SRS reviews](daily-reviews.md)
- [Layout](../guides/layout.md)
- [Import and export](../guides/import-export.md)
