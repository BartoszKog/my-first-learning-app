# API Reference

The API reference documents generated signatures and contracts for the UI
routing layer and the local data layer. Read
[Architecture](../architecture/index.md) and the
[Guides](../guides/adding-a-screen.md) first; use this tab while implementing
to confirm types, parameters, and return values.

## Routing & navigation

| Module | Source | Purpose | Use when | Related docs |
| --- | --- | --- | --- | --- |
| [Route paths](route_paths.md) | `ui/route_paths.py` | Canonical `"/…"` constants for every route. | Declaring or comparing paths without string typos. | [Adding a screen](../guides/adding-a-screen.md) |
| [Route URLs](route_url.md) | `ui/route_url.py` | Parse, build, and compare route URLs with query params. | Encoding `file_name` or `mode` in navigation calls. | [Navigation guide](../guides/navigation.md) |
| [Route registry](route_registry.md) | `ui/route_registry.py` | `RouteDef` entries, enums, drawer builder, `get_route`. | Registering a route or inspecting registry metadata. | [Routing concept](../concepts/routing.md) |
| [Navigation](navigation.md) | `ui/navigation.py` | `navigate_to`, `push_view`, `go_back`, `go_search`. | Moving between routes from screen and control code. | [Navigation guide](../guides/navigation.md) |
| [In-place search](inplace_search.md) | `ui/inplace_search.py` | Host `SearchControl` in the AppBar over shared tile bodies. | Debugging search chrome or calling search outside `go_search`. | [Body registry](../concepts/body-registry.md), [Navigation guide](../guides/navigation.md#open-search) |
| [Router](router.md) | `ui/router.py` | Route-change handlers, view construction, layout dispatch. | Wiring `app.py` or debugging stack replacement and push. | [Routing concept](../concepts/routing.md), [Startup](../architecture/startup.md) |

## Layout & chrome

| Module | Source | Purpose | Use when | Related docs |
| --- | --- | --- | --- | --- |
| [Routable screens](routable_screen.md) | `ui/routable_screen.py` | `apply_layout` protocol and active-view lookup. | Implementing responsive shell or deep controls. | [Layout guide](../guides/layout.md) |
| [Chrome configuration](chrome_config.md) | `ui/chrome_config.py` | `ShellChromeConfig` and per-route chrome map. | Tuning app bar, FAB, or bottom bar for a shell route. | [Chrome and wrappers](../concepts/chrome-and-wrappers.md) |
| [App chrome](app_chrome.md) | `ui/app_chrome.py` | Registry of live AppBar / bottom bar / FAB / drawer refs. | Applying Shell chrome or attaching shared controls to views. | [Chrome and wrappers](../concepts/chrome-and-wrappers.md), [Startup](../architecture/startup.md) |
| [App drawer](app_drawer.md) | `ui/app_drawer.py` | Shared `NavigationDrawer` for Shell destinations. | Changing drawer navigation or lock behavior. | [Chrome and wrappers](../concepts/chrome-and-wrappers.md) |
| [Layout host](layout_host.md) | `ui/layout_host.py` | Body-wrapper builders and width sync helpers. | Choosing or extending `BodyWrapperKind` hosts. | [Chrome and wrappers](../concepts/chrome-and-wrappers.md) |
| [Layout metrics](layout_metrics.md) | `ui/layout_metrics.py` | `LayoutMetrics`, store, and field-width helpers. | Reading breakpoints and computed widths in `apply_layout`. | [Layout guide](../guides/layout.md) |

## Shared state

| Module | Source | Purpose | Use when | Related docs |
| --- | --- | --- | --- | --- |
| [Body registry](body_registry.md) | `ui/body_registry.py` | Shared home and export `TilesContainer` accessors. | Search, export, or navigation that reuses tile bodies. | [Body registry concept](../concepts/body-registry.md) |
| [App session](app_session.md) | `ui/app_session.py` | Shared `Page`, export `FilePicker`, TTS playback, and navigation lock. | Wiring chrome/export/TTS at startup or locking navigation briefly. | [State and persistence](../guides/state-and-persistence.md) |
| [Preferences](preferences.md) | `ui/preferences.py` | `SharedPreferences` factory for durable settings. | Reading or writing user settings outside a screen instance. | [State and persistence](../guides/state-and-persistence.md) |
| [App theme](app_theme.md) | `ui/app_theme.py` | Theme mode and preference-backed page bgcolor. | Applying or persisting content background / mode. | [State and persistence](../guides/state-and-persistence.md#theming), [Startup](../architecture/startup.md) |
| [TTS preferences](tts_preferences.md) | `ui/tts_preferences.py` | App-default TTS language, auto-speak, and speaker flags. | Applying or persisting pronunciation defaults. | [State and persistence](../guides/state-and-persistence.md#text-to-speech), [Startup](../architecture/startup.md) |
| [Learn preferences](learn_preferences.md) | `ui/learn_preferences.py` | App-default retry flag and practice-queue sizes. | Applying or persisting learn-session defaults. | [State and persistence](../guides/state-and-persistence.md#learning), [Startup](../architecture/startup.md) |
| [Review preferences](review_preferences.md) | `ui/review_preferences.py` | Daily SRS new-card and review-card limits. | Applying or persisting daily review limits. | [State and persistence](../guides/state-and-persistence.md#daily-reviews), [Daily SRS reviews](../concepts/daily-reviews.md#daily-queue) |

## Data & learning

| Module | Source | Purpose | Use when | Related docs |
| --- | --- | --- | --- | --- |
| [File path manager](file_path_manager.md) | `data/file_path_manager.py` | Storage roots, `learning.sqlite`, `csv_files/`, and `tts_cache/`. | Resolving where the database, leftover CSVs, and TTS files live. | [Data and storage](../architecture/data-and-storage.md) |
| [Models](models.md) | `data/models.py` | `LearningSet`, `Card`, `SetOpened`, `MigratedCsvFile`, `CardReview`, `ReviewLog`. | Reading the SQLite table shape. | [Data and storage](../architecture/data-and-storage.md) |
| [Repository](repository.md) | `data/repository.py` | Engine, CRUD, visits, export bytes, startup CSV copy. | Tracing a write that `app_data` delegates. | [Data and storage](../architecture/data-and-storage.md) |
| [App data](app_data.md) | `data/app_data.py` | Public catalog API, load/save, empty sets, `AppData`. | Creating, listing, or learning a set. | [Data and storage](../architecture/data-and-storage.md), [Learning algorithm](../concepts/learning-algorithm.md) |
| [Set naming](set_naming.md) | `data/set_naming.py` | Set suffixes, `capitalize_first`, export filenames, import title suggestions. | Formatting titles/subtitles or building/parsing set CSV filenames. | [Import and export](../guides/import-export.md), [Data and storage](../architecture/data-and-storage.md) |
| [Set settings](set_settings.md) | `data/set_settings.py` | Per-set learning and TTS overrides on the set row. | Reading or storing one set's language, speakers, retry, or queue size. | [Per-set settings](../architecture/data-and-storage.md#per-set-settings) |
| [SRS scheduler](srs.md) | `data/srs.py` | Pure SM-2 scheduling math, study-day rollover, interval previews. | Changing interval rules, overdue scaling, fuzzing, or button labels. | [Daily SRS reviews](../concepts/daily-reviews.md#sm-2-scheduling) |
| [Review service](review_service.md) | `data/review_service.py` | SRS enrollment, daily queue, grading, undo, exclusions, and progress stats. | Reading or writing daily flashcard reviews or stats charts. | [Daily SRS reviews](../concepts/daily-reviews.md), [Data and storage](../architecture/data-and-storage.md) |
| [Constants](constants.md) | `data/constants.py` | Column enums, `checks`, `card_id`, `MAX_ROWS`, import messages. | Matching CSV schemas or import error text. | [Data and storage](../architecture/data-and-storage.md), [Import and export](../guides/import-export.md) |
| [CSV processor](csv_processor.md) | `data/csv_processor.py` | Validate an import and save it into the database. | Importing a set. Leftover `files.csv` repair stays here too. | [Import and export](../guides/import-export.md) |
| [Answer diff](answer_diff.md) | `data/answer_diff.py` | Wrong, missing, and matching letter runs of a typed answer. | Changing the marks shown under a field after a wrong Check. | [UI components](../concepts/ui-components.md) |
| [Demo sets](demo_sets.md) | `data/demo_sets.py` | Bundled demos, reserved names, install into the database. | Adding sample sets or protecting demo basenames. | [Data and storage](../architecture/data-and-storage.md#demo-sets) |
| [TTS](tts.md) | `tts/` | Providers, MP3 cache, live phrases, and `TtsService`. | Synthesizing audio, swapping providers, or pruning the cache. | [Data and storage](../architecture/data-and-storage.md#tts-cache), [App session](app_session.md) |

## Suggested order for new contributors

1. [Route paths](route_paths.md) and [Route URLs](route_url.md) — vocabulary for paths and parameters.
2. [Route registry](route_registry.md) — where routes are declared.
3. [Navigation](navigation.md) — what screen code calls day to day.
4. [In-place search](inplace_search.md) — when tracing search UI without a route.
5. [Routable screens](routable_screen.md), [Layout metrics](layout_metrics.md), and [Layout host](layout_host.md) — responsive behavior.
6. [Chrome configuration](chrome_config.md) and [App chrome](app_chrome.md) — declarative Shell chrome vs live control registry ([App drawer](app_drawer.md) when changing drawer navigation).
7. [File path manager](file_path_manager.md), [Models](models.md), [App data](app_data.md), and [Set settings](set_settings.md) — where sets live and how one set overrides app defaults; read [Learning algorithm](../concepts/learning-algorithm.md) with `AppData`. [Repository](repository.md) is the layer underneath.
8. [SRS scheduler](srs.md) and [Review service](review_service.md) — daily spaced-repetition math, queues, undo, and stats; read [Daily SRS reviews](../concepts/daily-reviews.md) alongside them.
9. [CSV processor](csv_processor.md) and [Demo sets](demo_sets.md) — CSV import and bundled sample install.
10. [TTS](tts.md) — pronunciation cache and providers; [TTS preferences](tts_preferences.md) for the app language and auto-speak, [Set settings](set_settings.md) when a set stores its own.
11. [Preferences](preferences.md), [App theme](app_theme.md), [Learn preferences](learn_preferences.md), and [Review preferences](review_preferences.md) — durable settings, content background, learn-queue defaults, and daily SRS limits.
12. [Router](router.md) — only when you change startup wiring or trace a route event.

Private `_build_*` factories and internal layout dispatchers are hidden from
these pages. They remain in source for router maintainers.
