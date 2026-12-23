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

## Project & Mobile Guardrails

- **List performance (`ListView` vs `Column`):** For dynamic or potentially long lists (sets, words, cards, search results), use `ft.ListView` (`expand=True`, default `build_controls_on_demand=True`) — never `ft.Column(scroll=...)` — and never nest a `ListView` inside a scrollable `Column`. Reserve `ft.Column` for small, fixed sections.
- **Storage paths:** Resolve user files, SQLite DB, and TTS cache strictly through `FilePathManager` (`src/learning_app/data/file_path_manager.py`), never bare CWD-relative paths.
- **Dependencies & mobile wheels:** Do **not** casually bump `pydantic`, `sqlmodel`, `SQLAlchemy`, or `greenlet` in `pyproject.toml` (pinned to wheels on `pypi.flet.dev` for mobile builds). When adding any new dependency, verify it is pure-Python or ships a compatible wheel on `pypi.flet.dev`.
- **Docs verification:** Whenever you edit `docs/` or Python docstrings referenced by `mkdocstrings`, run `uv run mkdocs build` and ensure zero new warnings (no broken links, missing nav entries, or new `griffe` warnings on touched files).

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

## Visual Mobile UI Verification

Whenever you modify layouts, typography, buttons, dialogs, or responsive spacing — or when asked to check the UI on phone screens — follow `.agents/skills/mobile-ui-audit/SKILL.md` (use `scripts/ui_snapshot.py --start --seed --include-deep --all-viewports` so cloud runs audit seeded worst-case data instead of an empty database). A route reported as `FAILED` was not captured and must not be described as verified.
