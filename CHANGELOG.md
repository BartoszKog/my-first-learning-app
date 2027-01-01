# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

When bumping `project.version` in `pyproject.toml`, add a matching `## [x.y.z]`
section here. The release workflow publishes that section as the GitHub Release
body and fails if it is missing.

## [Unreleased]

### Added
- Learning statistics, 5-state mastery visualization, and unified activity charts:
  - Per-check `practice_log` SQLite table (with historical fallback to `set_opened` visits) and `data/learning_stats_service.py` providing canonical 5-state card classification (`Known`, `1 step left`, `Learning`, `Retry`, `To learn`), per-set accuracy/session stats, and combined Learning + SRS activity aggregation
  - Upgraded `WordListMenu` with `SetMasteryBar` (bordered 5-state segmented mastery bar with card-sized balanced 1-row or 3+2 legend), dot-led filter chips with live counts (`All`, `Previous session`, `Hardest`, `Retry`, `Learning`, `To learn`, `Known` — grouping `1 step left` and `Learning` under one `Learning` chip and shared orange border so users cannot peek at 1-step-left cards), and a responsive 4-button action bar that collapses **Back** to an icon button on narrow phones while keeping **Start** prominent beside **Set statistics** and **Set settings**
  - Upgraded Home `ContentTile` bottom 5 px progress strip to display proportional 5-state mastery segments
  - New Deep **Set statistics** screen (`/set/stats`, `SetStatsControl`) with overview KPIs, 5-state mastery donut, accuracy bar with a **Show Hardest** jump-back shortcut, and a 7-session stacked bar chart (`Correct / Mistakes` vs `Accuracy %`)
  - New Shell **Statistics** screen (`/stats`, `GlobalStatsControl`, in the navigation drawer) unifying Learning sets and SRS reviews behind `All`, `Learning sets`, and `SRS reviews` scope chips (combined streak & consistency heatmap, 7-day stacked activity bar, global 5-state mastery, overall accuracy, and SRS charts)
  - Hide scrollbars globally on Android and iOS via `Theme.scrollbar_theme` in `app.py` so scrollable `Column`/`Row` screens (such as Statistics, Set statistics, and Daily reviews) stay clean on mobile while keeping scrollbars on desktop
- Contributor and repository governance files: `CONTRIBUTING.md`, Individual Contributor License Agreement (`CLA.md`), `SECURITY.md`, pull request template (`.github/PULL_REQUEST_TEMPLATE.md`), and structured bug/feature issue templates (`.github/ISSUE_TEMPLATE/`)
- Daily SRS flashcard reviews for `Known` (`1/1/0`) cards across learning sets:
  - Decoupled SM-2 scheduling tables (`card_review`, `review_log`) and per-set `learning_set.include_in_reviews` flag with automatic SQLite startup migration; cards auto-enroll due tomorrow when reaching `Known` and keep their SRS schedule across `EditSetMenu` edits (`card_id` preservation), **Set default progress** resets, and `Again` lapses
  - SM-2 scheduler (`data/srs.py`) with `04:00` local study-day rollover, `Again` / `Hard` / `Good` / `Easy` ratings, in-session re-queueing (`Again` ~3 cards, `Hard` at `reps == 0` ~7 cards) without stacking penalties, overdue interval scaling, anti-ease-hell `Good` ease recovery, deterministic interval fuzzing, and interval button previews
  - Daily reviews Shell hub (`/review`, in navigation drawer) and pinned Home `DailyReviewTile` with responsive due/new breakdown, tomorrow forecast, and **Review more** split for extra due and extra new cards
  - Flashcard review session (`/review/session`) supporting both definition cards (with optional filled example and TTS) and word-formation cards, single-step **Undo** (`Ctrl+Z`), in-session card exclude with undo, and desktop shortcuts (`Space` / `Ctrl+Enter` to reveal, `1`–`4` to grade, `Ctrl+S` to speak, `Ctrl+Z` to undo, `Ctrl+B` back)
  - Dedicated review management screens: per-set inclusion toggles (`/review/sets`, also on `/set/settings`) and searchable `ListView` card manager (`/review/cards`) with exclude/restore actions and default-on **Hide excluded sets** filter
  - SRS progress charts on `/review` and `/review/stats`: 7-day stacked progress chart (Ratings vs New/Review mode with daily cap line and tomorrow forecast), maturity donut (New / Young / Mature >= 21d), responsive consistency heatmap, 30-day retention bar, and 14-day workload forecast
  - **Daily reviews** settings section on `/settings` (`review_daily_new_limit` 0–50 default 15, `review_daily_review_limit` 10–200 default 50, included in **Restore defaults**) with an inline warning when daily new cards exceed the daily review cap
- Close-typo override in learn sessions: near-miss typos (length-scaled Damerau-Levenshtein distance, supporting `/` alternatives and definition Hint gap answers) highlight in orange instead of red and show a **Count as correct** button below **Next** (with a desktop **Ctrl+Shift+Enter** shortcut and footer hint). Grading, session progress, and deferred retry wait for the choice (**Next** / **Ctrl+Enter** counts as wrong; **Count as correct** / **Ctrl+Shift+Enter** counts the whole card as correct; leaving before choosing writes nothing). On word-formation cards, the override appears for the whole card only when no field is clearly wrong or blank
- Learn sessions show a blue line, "A correct answer will mark this card as Known.", above the progress bar before Check when one more correct answer would mark the card Known (`1/0/0`, or `1/1/1` after a mistake). Desktop sessions also show a shortcut bar at the bottom (Ctrl+Enter follows Check / Next, Ctrl+B back, Ctrl+S speak on definitions after Check, Ctrl+Shift+Enter Count as correct on close typos). Phones and tablets hide that bar and do not register those session shortcuts
- Local SQLite store (`learning.sqlite`) for sets, cards, per-set overrides, and a visit log opened from the learn screen; graded Checks update that card and the open visit
- One-time startup copy of existing `files.csv` sets into the database, without importing the same file again or bringing a deleted set back
- Optional example sentence on definition cards. One `{}` is one gap and can hold a word or a phrase (`{on purpose}`); another pair is for sentence words between the answers (`I {keep} him {in line}.`). A sentence can hold up to four gaps, and `/` inside a gap is another accepted form
- Definition learn mode shows that example as Hint by default (one `_____` per gap before Check), after Check, or not at all (Off). Typing the gap texts in order counts as correct while the blanks are on screen. The word list shows the filled sentence and can speak it
- Example field on the definition edit card, with a preview that highlights the gaps
- After a wrong Check, the typed answer appears under the field with wrong letters struck through in red and missing letters inserted in green. Blank fields show nothing
- **Hardest** filter chip on the word list (after Previous session), showing every card with at least one mistake (`checks - correct_answers >= 1`, including Known cards) sorted by most mistakes first and then lower accuracy, with a muted mistake/accuracy footer (`3 mistakes · 40% correct`) in that view only and a `No mistakes yet.` message when none qualify
- SQLite scheduling columns (`learning_set.practice_step`, `card.streak`, `card.last_checked_step`, `card.last_checked_at`) with automatic startup migration and streak backfill for existing databases
- Transparent light and dark learning-algorithm state graphs (`graph_light.png`, `graph_dark.png`) that match every app background shade on the Info screen and follow `prefers-color-scheme` in `README.md`

### Changed
- Relicense the project from MIT to GNU Affero General Public License v3.0 (`AGPL-3.0-or-later`) starting with the upcoming release (`LICENSE`, `pyproject.toml`, `README.md`)
- Capitalize only the first character of set titles and subtitles (keeping subsequent uppercase letters such as acronyms intact, without imposing a character limit on subtitles), and unify set-naming and suffix helpers in `data/set_naming.py`
- Derive exported CSV filenames from each set's current title with spaces and letter casing preserved (for example `Demo EN-PL_definitions.csv`), and suggest import titles from both `*_words.csv` / `*_definitions.csv` and plain `.csv` filenames with underscores converted to spaces
- Improve the learning queue and mastery threshold: cap the active in-progress working set at `3 × queue_size`, schedule due active cards by difficulty cooldown (immediately for `0/0/1`, after ~1 round for `1/0/1`, and after ~2 rounds for `1/0/0` and `1/1/1`), and require 2 consecutive correct answers to reach Known without mistakes or 3 consecutive correct answers after any mistake
- With **Retype until correct** on, a wrong answer advances via **Next** instead of blocking on Try again and re-queues the card later in the same session (3 -> 2 -> 1 cards later, or 2 -> 1 for cards with prior mistakes) until typed correctly; word-formation cards keep already-correct fields filled and locked when they return, definition cards in After check mode keep the example hidden until Check, stats record once per card per session, and the session progress bar advances only on a correct answer. On word-formation cards that credit is per field: one newly correct field out of four adds 0.25, already-locked fields are not counted again, and the card still totals 1 when every field is correct
- Default **Example sentences** mode to Hint for new installs and Restore defaults (existing saved preference is unchanged)
- Delete and Set default progress confirmations name the set. The title is teal, without quotation marks, and the sentence still says whether the set is words or definitions
- Progress bars count cards one step from Known (`1/0/0`, `1/1/1`) as `0.5`, a 1-streak relearning card (`1/0/1`) as `0.3`, and a checked card with a wrong last answer (`0/0/1`) as `0.1`
- Update the learning algorithm documentation, `README.md`, and in-app Info screen for the working-set queue, 2/3 mastery path, deferred retry flow, and scheduling schema columns
- CSV is the import, export, and demo-template format. Home, create, edit, learn, reset, and delete read and write the database
- Tile use count is the old catalog balance plus later visits. Opening a set records a visit and does not increment that balance
- Document the SQLite store, visit log, `checks`, and the CSV migration
- Raise the per-set card limit from 40 to 80 for import, create, and edit
- Changed theme seed to teal and changed some buttons to filled ones
- Group adjacent words into one gap in the demo definition examples
- Document example sentences in the developer docs, README, and in-app Info, including a sample `example_sentence` column

### Fixed
- Strip existing `.csv` and mismatched set suffixes when building internal basenames during CSV import so filenames no longer bake `csv` into the stem, and fall back to a default stem when no alphanumeric characters remain
- Harden set storage and daily review safety: allocate fresh IDs when duplicate `card_id` rows appear on save, reject saving 0-card learning sets (removing the unused `AppData.create_data_file_words()` helper), enforce the `csv_files/` directory boundary in `FilePathManager.get_csv_path()`, and skip externally deleted cards cleanly when grading or excluding in a daily review session instead of raising `IntegrityError`
- Fix CSV import and set-editing edge cases: preserve `checks` during repair imports when keeping statistics, accept uppercase `.CSV` extensions, treat whitespace-only cells as empty, stop treating known or boolean first columns as indexes, prevent duplicate cards on rapid double-Save or Save-and-leave after creating a set, and clean up temporary files from bytes-only uploads while keeping the bottom menu button enabled if unmounted during file picking
- Fix navigation, shortcut, and search synchronization: close open learning visits when navigating back via in-app Back, scope screen keyboard shortcuts to the active view so hidden views underneath cannot intercept them, and keep in-place search synchronized (closing it automatically when no sets remain) when sets are modified or deleted during search
- Improve TTS reliability: retain `/`-separated phrases from filled example sentences during TTS cache garbage collection, cancel active speech and ignore stale completions when advancing or unmounting a definitions learn session, and wrap audio playback and cache-write failures as `TtsError`
- Polish mobile and desktop layouts: wrap `EditSetMenu` action buttons within `form_width` on narrow phones and scale `EditCard` text fields responsively on wide screens, stack `MaturityDonutChart` legend below the donut on narrow cards with uniform compact `Consistency` metric tile heights, and tighten `ReviewSessionControl` spacing, bottom balance padding, and long-definition font size on very short screens so **Show answer** stays above the fold

## [1.0.8] - 2026-11-05

### Added
- Per-set learning and speech settings from the set tile menu: a set can keep its own language, speakers, retype-until-correct rule, and queue size, while empty catalog cells still follow the app defaults; deleting a set drops TTS audio for languages no remaining set still uses
- Set settings screen with a top bar (back, set title, kind chip) and Source / Text to speech / Learning section cards, including a Use app settings switch
- Icon-only shortcut beside Start on the word list that opens that set's settings
- Icons on set tile popup menu items (Edit, Set settings, Change title, Set default progress, Delete)
- Ctrl+S shortcut to Save on the edit-set screen, with Save (Ctrl+S) and Back (Ctrl+B) button tooltips
- Ctrl+B on the edit-set screen uses the same Back path as the button (unsaved-changes dialog when needed)
- Settings sliders for the practice-queue size of word formations (3–10, default 5) and definitions (4–15, default 10)
- Defaults section at the top of Settings with Restore defaults, which resets every preference on that page to the original values; a snackbar offers Undo for 4 seconds, and if settings are already default the snackbar only says so and has no Undo; learning sets, demo data, and CSV progress are not changed
- Home empty state when there are no set tiles, with a two-line prompt to create a set with the + button or add the demo sets, and an Add demo sets button (playlist-add icon) that installs the same demo sets as Settings; the prompt and button disappear once tiles exist and return if every set is deleted; Import/Export does not show this empty state

### Changed
- Require Flet 1.1.0+ and flet-audio 1.1.0+; migrate TextField / Dropdown borders to `OutlineInputBorder` (including focused-state maps where needed)
- TTS Audio sets `AudioContext(focus=DUCK_OTHERS)`, so other phone audio is ducked for the pronunciation instead of stopped
- Document per-set learning and speech settings, and that app Settings values are the defaults for sets without overrides
- Navigational back shortcut from Ctrl+Left Arrow to Ctrl+B (Meta/Cmd+B); word-list Back button tooltip shows the shortcut
- Accept a typed answer of several slash-separated forms when every piece is a stored alternative; order does not matter, and one unknown or empty piece fails the whole answer

### Fixed
- Update the empty-home patch test for the Flet 1.0 `Message` API so pytest collection succeeds after the upgrade
- Ignore AltGr (Ctrl+Alt) in Ctrl shortcuts so typing Polish ś with AltGr+S does not trigger Save / speak
- Strip spaces around `/` when splitting a stored answer into alternatives, so `to rely on STH / SB` accepts `to rely on STH` or `SB`

## [1.0.7] - 2026-09-23

### Added
- Speaker buttons on set word-list cards, with Settings switches for word formations, word, and definition fields
- Separate Word formations and Definitions speaker controls in Settings, with always-visible sample cards under each group and a note that definition TTS uses the global language
- Ctrl+Enter shortcut for Start on the word list and for Check / Try again / Next in a learn session, with focus moved to the first empty answer field afterward
- Ctrl+Left Arrow shortcut for navigational back (same as system back / in-app Back)
- Ctrl+S shortcut to pronounce the revealed word in a definitions learn session

### Changed
- Default **Retype until correct** to on for new installs (existing saved preference is unchanged)

### Fixed
- Use the word-list card border color on Settings and Create set text fields and dropdowns so outlines stay visible in dark mode

## [1.0.6] - 2026-09-14

### Added
- Learn progress bars on Home set tiles, using the same Known / Learned weights as the learn session
- Settings switch to retype until correct: after a wrong Check, stay on the same card until the answer is typed correctly; extra attempts do not change set statistics
- On word-formation retries, keep green fields filled so only missed forms need to be typed again

### Changed
- Restyle in-place search on Home and Export: host the field in the app bar, use a slightly lighter teal fill with white text and icon buttons, enlarge the actions, and match tile width on wide screens
- Update developer documentation for in-place search chrome, learn-queue retry, Home tile progress, and CSV text loading

### Fixed
- Replay a pronunciation immediately when the speaker is pressed after auto-speak of the same word
- Keep numeric-looking card text and catalog titles or subtitles such as None, null, or NA when loading CSVs

## [1.0.5] - 2026-08-17

### Added
- Pronounce the revealed word on definition sets (speaker next to Check, optional auto-speak)
- Text-to-speech language and auto-speak switches in Settings
- Cached gTTS pronunciations, pruned when a set is deleted or its content is rewritten

### Changed
- Separate Settings sections with horizontal dividers
- Document TTS playback, preferences, and the pronunciation cache

## [1.0.4] - 2026-08-15

### Added
- In-place search on Home and Export, replacing the dedicated search screen
- Sorting for set tiles, shared between Home and Export
- Rename a set title and subtitle from the set tile menu
- Add bundled demo sets from Settings (word formation, English definitions, English–Polish)
- Swap cards while editing a set, save without leaving the editor, and go back when creating a set

### Changed
- Move the app into a `src/` layout for Flet packaging
- Match Export set tiles to the Home list width and center wrapped tile labels
- Match the search field color to the app bar and add spacing above it
- Point the README Download APK button at the latest `learning-app.apk` asset
- Drop the parenthetical build number from GitHub Release titles
- Update developer documentation for the new screens, demo sets, and packaging layout

### Fixed
- Recreate a missing `files.csv` catalog during repair and close stacked catalog dialogs
- Restore Home chrome after Android Back from a newly created set

[Unreleased]: https://github.com/BartoszKog/my-first-learning-app/compare/v1.0.8...HEAD
[1.0.8]: https://github.com/BartoszKog/my-first-learning-app/compare/v1.0.7...v1.0.8
[1.0.7]: https://github.com/BartoszKog/my-first-learning-app/compare/v1.0.6...v1.0.7
[1.0.6]: https://github.com/BartoszKog/my-first-learning-app/compare/v1.0.5...v1.0.6
[1.0.5]: https://github.com/BartoszKog/my-first-learning-app/compare/v1.0.4...v1.0.5
[1.0.4]: https://github.com/BartoszKog/my-first-learning-app/compare/v1.0.3...v1.0.4
