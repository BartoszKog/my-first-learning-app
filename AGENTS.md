# Project Instructions (`AGENTS.md`)

Shared instructions for AI coding agents working on **Word Learning Application**
(compatible with Antigravity, Cursor, and other `AGENTS.md`-aware tools).

## Stack & Layout

- Python 3.12+ managed with `uv` (`pyproject.toml`, `uv.lock`).
- UI framework: **Flet >= 1.1.2** (`flet`, `flet-audio`), launched via `src/main.py` (`ft.run(learning_app.app.main)`).
- Application package: `src/learning_app/` (`data/`, `ui/components/`, `ui/screens/`, `utils/`).
- Tests: `tests/` (`pytest` with `asyncio_mode = "auto"`).
- Linter: `ruff`.

## Documentation Map (Read Before Editing)

| Area | Reference |
| --- | --- |
| Adding or wiring a screen | `docs/guides/adding-a-screen.md`, `docs/architecture/routing-and-screens.md` |
| Wrappers, responsive sizing, `LayoutMetrics` | `docs/guides/layout.md` |
| Navigation, routes, drawers, back stack | `docs/guides/navigation.md` |
| Preferences, SQLite store, app session | `docs/guides/state-and-persistence.md`, `docs/architecture/data-and-storage.md` |
| CSV import / export validation | `docs/guides/import-export.md` |
| Queuing & learning algorithm | `docs/concepts/learning-algorithm.md` |
| Daily SRS flashcard reviews | `docs/concepts/daily-reviews.md` |

## Project & Mobile Guardrails

- **List performance (`ListView` vs `Column`):** For dynamic or potentially long lists (sets, words, cards, search results), use `ft.ListView` (`expand=True`, default `build_controls_on_demand=True`) — never `ft.Column(scroll=...)` — and never nest a `ListView` inside a scrollable `Column`. Reserve `ft.Column` for small, fixed sections.
- **High-frequency Flet 1.x event handlers (`on_scroll`, `on_hover`, `on_pan_update`, `on_change`):** In Flet 1.x, returning without calling `.update()` triggers `Session.after_event` → a full-page `page.update()` diff (30–50+ ms on large lists), which queues clicks and freezes the UI. Call `suppress_event_auto_update()` (`src/learning_app/ui/layout_host.py`, backed by `ft.context.mark_update_called()` — never `disable_auto_update()`, which can leak across same-task dispatches) at the top of high-frequency/no-op handlers and explicitly call `.update()` only on the specific target control when its state actually changes (enforced for `on_scroll` by `tests/test_flet_event_guardrails.py`).
- **True geometric centering on asymmetric `Row` & `Column` layouts:** When visually centering a control relative to the screen or card while opposite sides have asymmetric controls or sizes — horizontally in an `ft.Row` (e.g., 1 button on the left vs 2 on the right) **or** vertically in an `ft.Column` (e.g., a top bar + progress bar above a centered card stage) — centering inside the *remaining* `expand=True` space shifts the element off-center. Balance the shorter side with an empty spacer or matching padding equal to the extra control(s) on the opposite side. On narrow phones (e.g., `< 420 px`), hide horizontal balance spacers when they would starve centered text of room.
- **Shrink-to-fit vs full-width controls:** Context pills, badges, and passive header chips (such as a set-title chip in a session header) should wrap their content tightly (`ft.Row(..., tight=True)`) and only truncate (`max_lines=1`, `overflow=ft.TextOverflow.ELLIPSIS`, bounded `max_width`) when space runs out — do not stretch them across wide screens with `expand=True`. Reserve full-width styling for primary action CTAs (e.g., `Show answer`, `Start daily review`) that intentionally span the form or card.
- **Vertical alignment across sibling list cards:** Cards stacked in the same list (such as `DailyReviewTile` above `ContentTile`) should keep matching `ListTile` padding and horizontal spacing so leading and trailing icons stay aligned in straight vertical columns on both mobile and desktop.
- **Storage paths:** Resolve user files, SQLite DB, and TTS cache strictly through `FilePathManager` (`src/learning_app/data/file_path_manager.py`), never bare CWD-relative paths.
- **Dependencies & mobile wheels:** Do **not** casually bump `pydantic`, `sqlmodel`, `SQLAlchemy`, or `greenlet` in `pyproject.toml` (pinned to wheels on `pypi.flet.dev` for mobile builds). When adding any new dependency, verify it is pure-Python or ships a compatible wheel on `pypi.flet.dev`.
- **Docs verification:** Whenever you edit `docs/` or Python docstrings referenced by `mkdocstrings`, run `uv run mkdocs build` and ensure zero new warnings (no broken links, missing nav entries, or new `griffe` warnings on touched files).
- **Mermaid diagrams (`docs/`):** Keep overview diagrams concise — prefer a compact `flowchart LR` of at most 5 short nodes (enforced by `tests/test_docs_mermaid.py`) by grouping minor steps rather than listing every helper call; use `flowchart TD` for branching trees or flows that genuinely need > 5 steps, avoiding tall single-column towers (tall diagrams are auto-scaled by `docs/javascripts/mermaid-fit.js`).

## Common Commands

```bash
uv run pytest
uv run ruff check <changed_files>
uv run mkdocs build
uv run flet run .
```

`flet-web`, `flet-mcp`, and `playwright` are installed on top of `uv.lock`, so a plain `uv sync` removes them. In cloud environments always use `uv sync --all-groups --frozen --inexact`.

## Mandatory Flet API Verification (No Guessing)

Flet 1.x has breaking changes compared to older 0.2x/0.8x releases, and some Flutter widget names do not exist in Flet. **Never guess Flet controls, properties, events, dataclasses, enums, icons, or CLI flags from memory.**

1. **If the `flet-mcp` MCP server is connected** (e.g., local Antigravity plugin or Cursor `.cursor/mcp.json`):
   use its tools (`get_api`, `list_controls`, `find_icon`, `enum_has_member`, `get_cli_help`).
2. **If `flet-mcp` MCP tools are NOT connected** (e.g., Antigravity Remote Agents in the cloud):
   use the bundled CLI wrapper `scripts/flet_api.py`, which queries the exact same installed `flet-mcp` database:
   ```bash
   uv run python scripts/flet_api.py api Button
   uv run python scripts/flet_api.py api Text --query overflow
   uv run python scripts/flet_api.py controls --query slider
   uv run python scripts/flet_api.py icon settings --family material
   uv run python scripts/flet_api.py enum Icons --has CHECK
   uv run python scripts/flet_api.py cli run
   ```
3. Treat a `"not found"` response for a **symbol name** (`api <Name>` / `get_api(name)`) as definitive for the installed Flet version. A `"has no member"` response to `--member` / `member=` is **not** definitive, because it ignores inherited members (e.g. `Button.expand`): check properties, events, and methods with `--query` / `query=`, which also searches base classes.
4. Always check whether a method is `async` (must be awaited inside `async def`) and whether a symbol lives in an extension package (`package != "flet"`).

## Visual Mobile & Desktop UI Verification

Whenever you modify layouts, typography, buttons, dialogs, or responsive spacing — or when asked to check the UI on phone screens — follow `.agents/skills/mobile-ui-audit/SKILL.md` (use `scripts/ui_snapshot.py --start --seed --include-deep --all-viewports` so cloud runs audit seeded worst-case data across narrow/standard phones **and** a wide desktop regression viewport `1280x800`, ensuring mobile fixes do not stretch or misalign wide screens). A route reported as `FAILED` was not captured and must not be described as verified.
