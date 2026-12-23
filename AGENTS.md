# Project Instructions (`AGENTS.md`)

Shared instructions for AI coding agents working on **Word Learning Application**
(compatible with Antigravity, Cursor, and other `AGENTS.md`-aware tools).

## Stack & Layout

- Python 3.12+ managed with `uv` (`pyproject.toml`, `uv.lock`).
- UI framework: **Flet >= 1.1.2** (`flet`, `flet-audio`), launched via `src/main.py` (`ft.run(learning_app.app.main)`).
- Application package: `src/learning_app/` (`data/`, `ui/components/`, `ui/screens/`, `utils/`).
- Tests: `tests/` (`pytest` with `asyncio_mode = "auto"`).
- Linter: `ruff`.

### Dependency Pinning Note

Do **not** casually bump `pydantic`, `sqlmodel`, `SQLAlchemy`, or `greenlet` in `pyproject.toml`:
they are pinned to versions that have compatible wheels on `pypi.flet.dev` for mobile builds.

## Common Commands

```bash
uv run pytest
uv run ruff check <changed_files>
uv run flet run .
```

## Mandatory Flet API Verification (No Guessing)

Flet 1.x has breaking changes compared to older 0.2x/0.8x releases, and some Flutter widget names do not exist in Flet. **Never guess Flet controls, properties, events, dataclasses, enums, icons, or CLI flags from memory.**

1. **If the `flet-mcp` MCP server is connected** (e.g., local Antigravity plugin or Cursor `.cursor/mcp.json`):
   use its tools (`get_api`, `list_controls`, `find_icon`, `enum_has_member`, `get_cli_help`).
2. **If `flet-mcp` MCP tools are NOT connected** (e.g., Antigravity Remote Agents in the cloud):
   use the bundled CLI wrapper `scripts/flet_api.py`, which queries the exact same installed `flet-mcp` database:
   ```bash
   uv run python scripts/flet_api.py api Button
   uv run python scripts/flet_api.py api Text --query overflow
   uv run python scripts/flet_api.py controls --category input --limit 30
   uv run python scripts/flet_api.py icon settings --family material
   uv run python scripts/flet_api.py enum Icons --has CHECK
   uv run python scripts/flet_api.py cli run
   ```
3. Treat a `"not found"` response as definitive for the installed Flet version.
4. Always check whether a method is `async` (must be awaited inside `async def`) and whether a symbol lives in an extension package (`package != "flet"`).

## Visual Mobile UI Verification

Whenever you modify layouts, typography, buttons, or responsive spacing — or when asked to check the UI on phone screens — follow the skill at `.agents/skills/mobile-ui-audit/SKILL.md`.
