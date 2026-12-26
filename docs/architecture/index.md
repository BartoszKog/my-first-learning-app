# Architecture

The application renders each URL as a Flet `ft.View`. Public navigation
helpers change the route, the router resolves a registered route definition,
and the selected screen factory supplies the view body. Route metadata keeps
screen construction, chrome, wrappers, and resize behavior separate.

**Start here for navigation:**
[Routing and screens](routing-and-screens.md) — routing flow, Shell versus
Deep, and the route → class map.

Learning-set content, progress, visits, and per-set overrides live outside
the routing layer in a local SQLite file. CSV is the import, export, and
demo format. See [Data and storage](data-and-storage.md).

How `app.py` wires storage, session, chrome, theme, TTS and learn
preferences, and the first Home route is described in
[Startup and lifecycle](startup.md).

## Module responsibilities

### Entrypoint

| Module | Responsibility |
| --- | --- |
| `app.py` | Creates the page and application-level services. See [Startup and lifecycle](startup.md). |

### Data & learning

| Module | Responsibility |
| --- | --- |
| `data/file_path_manager.py` | Resolves storage directories, the SQLite file, CSV paths, and the TTS cache root. |
| `data/models.py` | SQLite tables: set, card, visit, migrated CSV, `card_review`, and `review_log`. |
| `data/repository.py` | Engine, sessions, catalog CRUD, visits, and the startup CSV copy. |
| `data/app_data.py` | Public catalog and load/save API, plus in-memory learning session state. |
| `data/set_settings.py` | Per-set learning and TTS overrides on the set row. |
| `data/srs.py` | Pure SM-2 spaced-repetition scheduler and interval preview formatter. |
| `data/review_service.py` | SRS enrollment, daily queue assembly, grading, undo, exclusions, and progress stats. |
| `data/constants.py` | CSV column enums, `checks` / `card_id` names, row cap, and import messages. |
| `data/csv_processor.py` | Import validation and save into the database; leftover `files.csv` repair. |
| `data/demo_sets.py` | Bundled demo templates, reserved basenames, and install into the database. |
| `tts/` | Cached pronunciations, gTTS provider, and garbage collection. |

See [Data and storage](data-and-storage.md) for how these modules fit together.

### Routing & navigation

| Module | Responsibility |
| --- | --- |
| `ui/navigation.py` | Exposes the supported navigation operations. |
| `ui/route_paths.py` | Defines reusable route path constants. |
| `ui/route_url.py` | Parses, builds, and compares route URLs with query parameters. |
| `ui/route_registry.py` | Declares routes and their factories, layout, chrome, drawer, and fallback metadata. |
| `ui/router.py` | Builds and restores the view stack and dispatches layout updates. |

See [Routing and screens](routing-and-screens.md) for flow, Shell/Deep roles,
and the screen map.

### Layout & chrome

| Module | Responsibility |
| --- | --- |
| `ui/layout_host.py` | Wraps route bodies with the required sizing and safe-area behavior. |
| `ui/chrome_config.py` | Configures shared Shell chrome per route. |
| `ui/app_chrome.py` | Registry of live AppBar / bottom bar / FAB / drawer controls. |
| `ui/app_drawer.py` | Shared navigation drawer for Shell destinations. |
| `ui/layout_metrics.py` | Computes reusable responsive dimensions. |
| `ui/layout_tokens.py` | Shared layout ratios and sizing constants used by metrics. |
| `ui/routable_screen.py` | `apply_layout` protocol and active-view lookup for responsive screens. |

### Shared UI state

| Module | Responsibility |
| --- | --- |
| `ui/body_registry.py` | Shared Home and export `TilesContainer` accessors for in-place search. |
| `ui/app_session.py` | In-memory session bag for app-wide runtime UI services (including TTS playback). |
| `ui/preferences.py` | `SharedPreferences` factory for durable settings. |
| `ui/app_theme.py` | Theme mode and preference-backed page bgcolor. |
| `ui/tts_preferences.py` | App-default TTS language, auto-speak, and speaker flags, backed by preferences. A set may override them. |
| `ui/learn_preferences.py` | App-default retry flag and practice-queue sizes, backed by preferences. A set may override them. |
| `ui/review_preferences.py` | Daily SRS new-card and total-review limits, backed by preferences. |

### Screens

| Module | Responsibility |
| --- | --- |
| `ui/screens/` | Contains route-specific controls and behavior. |
| `ui/components/` | Reusable bodies used by routes (for example Home `TilesContainer`, `DailyReviewTile`, and review charts). |

## Continue reading

- [Routing and screens](routing-and-screens.md)
- [Data and storage](data-and-storage.md)
- [Startup and lifecycle](startup.md)
- [Learning algorithm](../concepts/learning-algorithm.md)
- [Daily SRS reviews](../concepts/daily-reviews.md)
- [UI components](../concepts/ui-components.md)
- [Import and export](../guides/import-export.md)
- [Add a screen](../guides/adding-a-screen.md)
- [Navigate and pass route data](../guides/navigation.md)
- [Implement responsive layout](../guides/layout.md)
- [Choose state and persistence](../guides/state-and-persistence.md)
- [Understand the body registry](../concepts/body-registry.md)
