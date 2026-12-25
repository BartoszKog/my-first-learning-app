---
name: mobile-ui-audit
description: >-
  Visually audit the Flet application UI at mobile phone screen sizes (360x800,
  390x844, and 320x568) plus a wide desktop regression viewport (1280x800) using
  seeded worst-case data, real PNG screenshots, scrolled/interactive states, and
  light/dark themes. Detects button wrapping, uneven button rows, orphan symbols
  on new lines, clipping, off-center asymmetric layouts, stretched pills,
  misaligned list icons, and Flutter overflow bars. Use whenever changing UI
  components/screens or when asked to verify mobile visuals.
---

# Mobile UI Visual Audit for Flet

## Why Screenshots + Seeded Data Are Mandatory

Flet web renders using **Flutter Web (CanvasKit / `<canvas>`)**, not standard HTML/CSS.
Reading the DOM or Python source code is **not sufficient** to detect:
- button labels unexpectedly wrapping onto two lines,
- uneven heights among sibling buttons in a `Row`,
- lines of text starting with an orphan symbol, counter slash, or punctuation mark,
- clipped text or Flutter yellow/black `RenderFlex overflow` stripes,
- wide-screen regressions caused by mobile fixes (stretched passive pills, off-center asymmetric headers/stages, or misaligned `ListTile` icons across stacked cards).

Additionally, **fresh cloud containers start with an empty SQLite database**. Auditing an empty database only shows empty states and misses set cards, learn sessions, review sessions, edit forms, and long-text stress cases.

## Step 1: Capture Mobile & Wide Regression Screenshots with Seeded Worst-Case Data

Use `scripts/ui_snapshot.py` (which uses `scripts/seed_ui_audit_data.py` to populate an **isolated** `FLET_APP_STORAGE_DATA` directory with demo sets plus long-copy stress sets `UiStressLongCopy_definitions.csv` and `UiStressLongWords_words.csv` — never touching real local storage):

- **Recommended full audit (seeded data + shell & deep routes + narrow 320px stress + wide 1280px regression viewport):**
  ```bash
  uv run python scripts/ui_snapshot.py --start --seed --include-deep --all-viewports
  ```
- **Targeted check on phones + desktop (`--include-desktop` adds `1280x800` without `320x568`):**
  ```bash
  uv run python scripts/ui_snapshot.py --start --seed --include-desktop --routes / /settings
  ```
- **Check scrolled lower sections** (Settings, Set Settings, Edit Set, long lists):
  ```bash
  uv run python scripts/ui_snapshot.py --start --seed --all-viewports \
      --scroll-steps 2 --routes /settings "/set/settings?file=UiStressLongCopy_definitions.csv"
  ```
- **Check both Light and Dark themes** (mandatory whenever colors, borders, backgrounds, chips, or badges change):
  ```bash
  uv run python scripts/ui_snapshot.py --start --seed --theme light dark --routes / /settings
  ```
- **Attach to an already running Flet web server** (e.g. port `8000` in Cursor cloud). This shows that server's own data, usually an empty database, and cannot be combined with `--seed`; prefer `--start --seed`, which uses its own port `8550`:
  ```bash
  uv run python scripts/ui_snapshot.py --url http://127.0.0.1:8000 --all-viewports
  ```

**Check the exit code and output.** The script exits with code `1` and prints `FAILED <route>` for every route the app did not open; those routes have no PNG and count as **not verified**. If Playwright is missing, run `uv pip install playwright && uv run playwright install chromium`.

> **Why `--all-viewports` matters:** Testing at `320x568` approximates a `360px` phone with Android/iOS system font scaling (`1.15x–1.3x`) and catches tight button rows before real users hit them, while `1280x800` catches wide-screen regressions (stretched chips/badges, asymmetric centering drift, or list icon misalignment) introduced while fixing mobile layouts.

### Dialogs, Search Bars & Post-Interaction States

`scripts/ui_snapshot.py` captures initial and scrolled route states, but many mobile wrapping bugs happen **after interaction**:
- `AlertDialog` action rows (e.g., two buttons side-by-side in confirmation/rename/delete dialogs),
- in-place search bars and filter chips,
- active learn/review sessions **after submitting an answer** (answer diff, hints, retry/next/rating button rows).

Whenever your task touches a dialog, search bar, form validation state, or post-answer session state, capture that **exact interactive state** (using a short Playwright script clicking through the flow at `320x568` / `360x800` and `1280x800` or the Browser Subagent) and inspect the resulting PNG too.

## Step 2: Inspect Every Screenshot Visually (Strict Checklist)

Open each generated PNG in `.ui_snapshots/` and inspect it visually. **Never summarize a screenshot as "looks fine" without first reporting concrete evidence.**

For **every** inspected screenshot (`<viewport> / <theme> / <route or state>`), explicitly report:

1. **Buttons, chips & sibling `Row` alignment**
   - List every visible button/chip label and whether it fits on **1 line** or wraps to **2+ lines**.
   - Flag any button whose text wraps awkwardly onto 2 lines or clips inside its bounds.
   - Flag **uneven sibling buttons in a `Row`** (e.g., 2–4 buttons side by side where one wraps to 2 lines and neighbors remain 1 line).
   - Quick code check: if a button or chip renders **dynamic text** (counters like `Repeat (124)`, intervals like `12 months`, set names), check the code to verify longer values won't break the layout.
2. **Wrapped text, counters & orphan symbols**
   - Check every multi-line heading, subtitle, card text, helper label, and badge.
   - Flag any line starting with a stray symbol, punctuation mark, dash (`-`/`–`), slash (`/`), percent (`%`), or single-character orphan.
   - Pay special attention to domain counters and badges like `12 / 30`, `85 %`, `(14)` breaking mid-token, and icon+text chips/badges (such as hardest-word or progress chips) where text drops under the icon or clips without `...`.
3. **Overflow, clipping & collisions**
   - Look for Flutter yellow/black overflow stripes (`RenderFlex overflowed`).
   - Look for truncated labels without ellipsis, overlapping controls, or colliding AppBar title + action icons at `320px–360px`.
4. **Theme legibility** (when `--theme light dark` is used)
   - Verify contrast of badges, secondary labels, borders, and disabled buttons in both light and dark modes.
5. **Wide-screen & alignment regression check (`1280x800` + sibling consistency)**
   - **Shrink-to-fit vs full-width:** Verify passive context pills, badges, and header chips size cleanly to their text on wide screens instead of stretching across the bar (while primary CTA buttons like `Show answer` or `Start daily review` remain full-width where intended).
   - **True geometric centering on asymmetric `Row` & `Column` layouts:** When a visually centered control has asymmetric siblings on opposite sides — horizontally in a `Row` (e.g., 1 icon left, 2 icons right) or vertically in a `Column` (e.g., header + progress bar above a centered card stage) — verify it aligns with the true center axis of the screen/card rather than drifting toward the lighter side.
   - **Sibling list-card alignment:** When cards are stacked in the same list (e.g., `DailyReviewTile` above set cards), verify leading and trailing icons line up in a straight vertical column across both phone and desktop widths.

## Step 3: Fix Defects Properly in Flet

Before editing Flet controls, verify control properties via `flet-mcp` or `uv run python scripts/flet_api.py api <Control>`.

Common clean fixes for mobile and responsive layout issues in Flet:
- **Prevent awkward symbol/counter breaks:** replace regular spaces inside counters or before symbols/units/short connectors with non-breaking spaces (`\u00A0`, e.g. `f"{done}\u00A0/\u00A0{total}"`, `f"{pct}\u00A0%"`).
- **Keep single-line labels tidy:** use `ft.Text(..., max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)` or `no_wrap=True`, tighten verbose button copy, adjust horizontal padding/font size, or switch a cramped `Row` into a stacked `Column` on narrow widths.
- **Shrink-to-fit pills with ellipsis:** wrap icon + text in `ft.Row(..., tight=True)` and bound `ft.Text(..., max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, max_width=...)` dynamically in `apply_layout()` instead of putting `expand=True` on the text (which stretches the pill across wide screens).
- **Balance asymmetric centering (`Row` & `Column`):** add an empty spacer or matching padding on the lighter side equal to the extra control(s) on the opposite side (for example, a matching `40px` left spacer balancing an extra right `IconButton` in a `Row`, or bottom balance padding matching the header height in a `Column`). Hide horizontal balance spacers on narrow viewports (`< 420 px`) when centered text needs the room.
- **Preserve sibling `ListTile` padding:** avoid overriding `content_padding` or `horizontal_spacing` on one card in a shared list; fix narrow-screen crowding via typography, compact badges, or responsive subtitle trimming instead.
- **Avoid hardcoded desktop widths** that exceed `320–360px` minus page padding.

## Step 4: Re-Capture and Re-Verify

After applying fixes:
1. Re-run `scripts/ui_snapshot.py` (with `--all-viewports` or `--include-desktop`, plus any interactive dialog/session capture) on the affected routes, viewports, and themes.
2. Visually inspect the updated mobile **and** desktop PNGs to confirm every flagged defect is resolved and no new regressions appeared on narrow or wide screens.
3. Run `uv run pytest` and `uv run ruff check <changed_files>` before finishing.
