---
name: mobile-ui-audit
description: >-
  Visually audit the Flet application UI at mobile phone screen sizes (360x800,
  390x844, and optional 320x568) by capturing real PNG screenshots and inspecting
  them for awkward button wrapping, orphan symbols on new lines, clipping, and
  Flutter overflow errors. Use whenever changing UI components/screens or when
  asked to verify mobile visuals.
---

# Mobile UI Visual Audit for Flet

## Why Screenshots Are Mandatory

Flet web renders using **Flutter Web (CanvasKit / `<canvas>`)**, not standard HTML/CSS.
Reading the DOM or Python source code is **not sufficient** to detect:
- button labels unexpectedly wrapping onto two lines,
- lines of text starting with an orphan symbol, punctuation mark, dash, or unit,
- clipped text or Flutter yellow/black `RenderFlex overflow` stripes.

You **must** capture PNG screenshots at phone viewports and inspect every image visually.

## Step 1: Capture Mobile Screenshots

Use `scripts/ui_snapshot.py` (requires `flet-web` and `playwright` + Chromium, installed automatically by `scripts/setup_cloud_env.sh` in cloud sandboxes).

- If a Flet web server is **already running** (for example on port `8000` in Cursor cloud):
  ```bash
  uv run python scripts/ui_snapshot.py --url http://127.0.0.1:8000
  ```
- Otherwise, let the script start and stop Flet web automatically:
  ```bash
  uv run python scripts/ui_snapshot.py --start
  ```
- Useful flags:
  - `--all-viewports` — adds a `320x568` narrow-phone stress test on top of `360x800` and `390x844`.
  - `--routes / /review /settings /create-set` — target specific screens (see `src/learning_app/ui/route_paths.py` for all routes).
  - `--theme dark` — capture dark mode as well as default `light`.

Screenshots are written to `.ui_snapshots/` (gitignored).

> **Alternative:** If Playwright is unavailable in the current environment but an interactive browser agent is available, start the app with `FLET_FORCE_WEB_SERVER=true uv run flet run --web --host 127.0.0.1 --port 8550 .`, resize the browser viewport to `360x800` and `390x844`, and take screenshots of each affected route.

## Step 2: Inspect Every Screenshot Visually (Strict Checklist)

Open each generated PNG file and inspect it carefully. **Never summarize a screenshot as "looks fine" without first reporting concrete evidence.**

For **every** screenshot (`<viewport> / <route>`), explicitly check and note:

1. **Buttons, chips & segmented controls**
   - List every visible button label and whether it fits on **1 line** or wraps to **2+ lines**.
   - Flag any button whose text wraps awkwardly onto 2 lines or clips inside the button bounds.
2. **Wrapped text & orphan symbols**
   - Check every multi-line heading, subtitle, card label, helper text, and badge.
   - Flag any line that starts with a stray symbol, punctuation mark, dash (`-`/`–`), slash, currency/unit sign, or single-character orphan.
3. **Overflow, clipping & collisions**
   - Look for Flutter yellow/black overflow bars (`RenderFlex overflowed`).
   - Look for truncated labels without ellipsis, overlapping controls, misaligned icons, or cramped tap targets.
4. **Header / bottom navigation / safe spacing**
   - Ensure app bar titles and action icons do not collide on `360px` width.

## Step 3: Fix Defects Properly in Flet

Before editing Flet controls, verify control properties via `flet-mcp` or `uv run python scripts/flet_api.py api <Control>`.

Common clean fixes for mobile text/button issues in Flet:
- **Prevent awkward symbol/orphan breaks:** replace regular spaces before symbols, numbers, units, or short connectors with non-breaking spaces (`\u00A0`).
- **Keep single-line labels tidy:** use `ft.Text(..., max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)` or `no_wrap=True`, shorten verbose button copy, adjust padding/font size, or let the control expand cleanly inside a `Row` (`expand=True`) / wrap into a `Column` on narrow widths.
- **Avoid hardcoded desktop widths** that exceed `320–360px` minus page padding.

## Step 4: Re-Capture and Re-Verify

After applying fixes:
1. Re-run `scripts/ui_snapshot.py` on the affected routes and viewports.
2. Visually inspect the new PNGs to confirm every flagged defect is resolved and no new regressions appeared.
3. Run `uv run pytest` and `uv run ruff check <changed_files>` before finishing.
