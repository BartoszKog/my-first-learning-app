---
name: pr-review-audit
description: >-
  Audit a branch or pull request for real bugs, edge cases, async/Flet
  regressions, and security issues before merging. Read-only by default;
  inspects main...HEAD (or a specified PR via gh), verifies Flet 1.x APIs,
  checks CI parity (pytest, ruff, mkdocs), and produces a severity-ordered
  review report. Use whenever reviewing a PR, checking branch safety with a
  second agent/model, or auditing changes before merge.
---

# PR Bug & Security Review Audit

Conduct a skeptical, **read-only** review of a branch or pull request before
merging into `main`. Focus strictly on real bugs, security risks, regressions,
and missing tests — do **not** report cosmetic nits or suggest drive-by
refactors.

> **Read-only by default:** Do not edit files, commit, or push unless the user
> explicitly asks to apply fixes after reading your report.

## Step 1: Gather Full Diff and Surrounding Context

Determine the review target:

- **Current branch vs `main`:**
  ```bash
  git log --oneline main..HEAD
  git diff --stat main...HEAD
  git diff main...HEAD
  ```
- **Specific PR number or URL** (when the user names a PR):
  ```bash
  gh pr view <PR> --json number,title,body,baseRefName,headRefName,files,statusCheckRollup
  gh pr diff <PR>
  ```

Do not review diff hunks in isolation. Open the surrounding functions/classes in
every modified source file so you catch broken invariants, missed sibling
callers, and lifecycle mismatches.

## Step 2: Project-Specific Bug & Edge-Case Audit

Check every area touched by the diff:

1. **Data layer, SQLite, SRS & timezones (`src/learning_app/data/`)**
   - Foreign-key safety: verify writes against `Card`, `CardReview`, `ReviewLog`,
     and `SetOpened` handle missing/deleted parent rows cleanly instead of
     crashing with `IntegrityError`.
   - Set & card invariants: no duplicate `card_id` overwrites, no gapped
     positions, no 0-card sets persisted, and `checks` / SRS state preserved
     across edits and repair imports.
   - Timezones & study day: aware vs naive UTC handling in SQLAlchemy/SQLite,
     local `04:00` study-day rollover, DST transitions, and overdue/requeue math.
   - Migrations & backward compatibility: existing SQLite databases upgrade
     cleanly at startup without losing progress or overrides.
2. **CSV import/export & set editing**
   - Malformed CSVs, uppercase `.CSV` extensions, whitespace-only cells,
     numeric/bool columns mistakenly treated as index, and filename sanitization.
   - Double-click / rapid `Ctrl+S` save races (especially on first create save).
   - Bytes-only file picks (`with_data=True`): temporary files always deleted on
     error, replacement, Cancel, save, and unmount.
3. **Routing, back stack, shortcuts & session state (`src/learning_app/ui/`)**
   - `page.views` push/pop consistency, open learning-visit synchronization, and
     `BodyRegistry` / `TilesContainer` refresh when sets are added, renamed, or
     deleted (including active in-place search).
   - Keyboard shortcuts: every screen registration passes `owner=self` and pops
     cleanly in `will_unmount()`; AltGr (`Ctrl+Alt`) stays ignored; hidden views
     underneath active views cannot intercept shortcuts.
4. **Async races & Flet 1.x lifecycle**
   - After every `await`, guard `self.page` / `self.update()` with
     `control_is_on_page(self)` (or `update_if_mounted()`) and handle controls
     unmounted mid-task without leaving global chrome (menu/buttons) stuck
     disabled.
   - Background tasks (TTS, timers, cooldowns) cancel or check generation
     counters on card advance and `will_unmount()`.
   - High-frequency / mostly-no-op event handlers (`on_scroll`, `on_hover`,
     `on_pan_update`, `on_change`) call `suppress_event_auto_update()` (via
     `ft.context.mark_update_called()`, never `disable_auto_update()`) so Flet's
     `after_event` does not run full-page diffs on every event; implicit
     `ft.Container(animate=...)` animations must not toggle `on_click` or
     `tooltip` between `None` and a value (which recreates Flutter's
     `AnimatedContainer` and cancels the animation).
   - **Mandatory Flet 1.x API check:** verify any newly introduced or changed
     Flet control, property, event, enum, or async method using `flet-mcp` or
     `uv run python scripts/flet_api.py api <Symbol>`. Never trust memory.
5. **TTS & offline error handling (`src/learning_app/tts/`)**
   - Parity between `collect_speakable_texts()` (cache GC) and
     `TtsService.resolve_paths()` (playback), including `/`-separated phrases.
   - Network, audio playback, and disk cache errors wrapped as `TtsNetworkError`
     or `TtsError` and handled gracefully in UI without unhandled exceptions.
6. **Mobile & desktop UI guardrails**
   - Dynamic lists use `ft.ListView(expand=True)`, never `ft.Column(scroll=...)`
     and never nested `ListView` inside scrollable `Column`.
   - Narrow phone widths (`320x568`, `360x800`) and wide desktop (`1280x800`):
     watch for clipping, button wrapping, uneven sibling heights, stretched
     context pills, and off-center asymmetric headers/stages.
   - If UI layouts/components changed, note whether `mobile-ui-audit` visual
     verification was performed (or flag it if unverified).

## Step 3: Security & Safety Audit

Explicitly check the diff for:

- **Path boundaries:** all storage/CSV/TTS paths go through `FilePathManager`
  with strict directory boundary checks (`os.path.commonpath`), never bare
  CWD-relative paths or substring checks vulnerable to `..` or sibling-prefix
  bypass.
- **Untrusted input:** CSV content, uploaded filenames, route query params, and
  user strings cannot cause path traversal, unhandled parser crashes, or
  corrupted DB state.
- **Temp files & resource leaks:** `tempfile` files, open handles, audio
  players, and async tasks are cleaned up on every exit path.
- **Secrets & logs:** no hardcoded API keys, tokens, or sensitive paths leaked
  into code, tests, logs, or docs.
- **Dependencies & mobile wheels:** `pyproject.toml` does not casually bump
  pinned mobile wheel packages (`pydantic`, `sqlmodel`, `SQLAlchemy`,
  `greenlet`), and any new dependency is pure-Python or has wheels on
  `pypi.flet.dev`.

## Step 4: Verify CI Parity Locally

Run the exact verification checks used by `.github/workflows/ci.yml` (without
modifying files):

```bash
uv run pytest -q
uv run ruff check $(git diff --name-only main...HEAD -- '*.py')
NO_MKDOCS_2_WARNING=1 uv run mkdocs build 2>&1 | tee /tmp/mkdocs.log
```

Confirm:
- `pytest` passes with 0 failures.
- `ruff check` reports 0 errors on **all** Python files touched in the PR (CI
  lints entire changed files, including pre-existing issues in them).
- `mkdocs build` produces 0 non-griffe warnings (and no new griffe warnings on
  touched files).

## Step 5: Report Format

Return a concise, concrete report ordered by severity:

1. **Blockers (Bugs & Security)** — each item with `file:line`, concrete
   reproduction / failure scenario, impact, and minimal recommended fix. Write
   "None found." if clean.
2. **Edge Cases & Design Risks** — non-blocking caveats or ambiguous product
   decisions worth confirming before merge.
3. **Missing Test Coverage** — specific untested code paths or regressions in
   the diff.
4. **Verification & Verdict** — exact outputs of `pytest`, PR-scoped `ruff`,
   `mkdocs build`, and UI audit status, ending with a clear verdict:
   **Ready to merge** or **Needs fixes before merge**.
