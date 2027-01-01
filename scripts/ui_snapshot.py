"""Capture mobile-viewport PNG screenshots of the Flet web app for visual UI audits.

Flet web renders via Flutter CanvasKit (<canvas>), so DOM inspection alone cannot
detect button wrapping, awkward line breaks, orphan symbols, or Flutter overflow
bars. This script captures deterministic PNG screenshots across phone viewports
that an AI agent (or human) can inspect visually.

Examples:
    # Seed an isolated DB with demo + long-text stress sets, start Flet web,
    # and capture shell + deep routes across 360x800 and 390x844:
    uv run python scripts/ui_snapshot.py --start --seed --include-deep

    # Stress-test narrow phones (320x568), dark mode, and scrolled lower sections:
    uv run python scripts/ui_snapshot.py --start --seed --all-viewports \
        --theme light dark --scroll-steps 2 --routes / /settings

    # Attach to an already running Flet web server (shows that server's own data):
    uv run python scripts/ui_snapshot.py --url http://127.0.0.1:8000

Routes that the app did not actually open are reported as FAILED, produce no PNG,
and make the script exit with code 1.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, NamedTuple


class Viewport(NamedTuple):
    label: str
    width: int
    height: int


DEFAULT_VIEWPORTS = [
    Viewport("phone-small-360x800", 360, 800),
    Viewport("phone-standard-390x844", 390, 844),
]

NARROW_VIEWPORT = Viewport("phone-narrow-320x568", 320, 568)
DESKTOP_VIEWPORT = Viewport("desktop-wide-1280x800", 1280, 800)

REPO_ROOT = Path(__file__).resolve().parents[1]
ROUTE_TIMEOUT_S = 10.0


def _discover_routes(include_deep: bool, stress_file: str) -> list[str]:
    """Read canonical routes from ``learning_app.ui.route_paths`` for the active branch."""
    src_dir = str(REPO_ROOT / "src")
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)

    try:
        from learning_app.ui import route_paths
    except ImportError:
        return ["/", "/import-export", "/settings", "/info"]

    shell_attrs = (
        "HOME_ROUTE",
        "REVIEW_ROUTE",
        "STATS_ROUTE",
        "IMPORT_EXPORT_ROUTE",
        "SETTINGS_ROUTE",
        "INFO_ROUTE",
    )
    routes = [getattr(route_paths, attr) for attr in shell_attrs if hasattr(route_paths, attr)]

    if include_deep:
        encoded = urllib.parse.quote(stress_file, safe="")
        if hasattr(route_paths, "CREATE_SET_ROUTE"):
            routes.append(route_paths.CREATE_SET_ROUTE)
        for attr in (
            "SET_LEARN_ROUTE",
            "SET_LEARN_SESSION_ROUTE",
            "SET_STATS_ROUTE",
            "SET_EDIT_ROUTE",
            "SET_SETTINGS_ROUTE",
        ):
            if hasattr(route_paths, attr):
                routes.append(f"{getattr(route_paths, attr)}?file={encoded}")
        for attr in (
            "REVIEW_SETS_ROUTE",
            "REVIEW_CARDS_ROUTE",
            "REVIEW_STATS_ROUTE",
            "REVIEW_SESSION_ROUTE",
        ):
            if hasattr(route_paths, attr):
                routes.append(getattr(route_paths, attr))

    return routes


def _parse_viewport(spec: str) -> Viewport:
    match = re.fullmatch(r"(?:(?P<label>[A-Za-z0-9_-]+)=)?(?P<w>\d+)x(?P<h>\d+)", spec.strip())
    if not match:
        raise argparse.ArgumentTypeError(
            f"Invalid viewport '{spec}'. Expected WIDTHxHEIGHT or label=WIDTHxHEIGHT."
        )
    width = int(match.group("w"))
    height = int(match.group("h"))
    label = match.group("label") or f"vp-{width}x{height}"
    return Viewport(label, width, height)


def _slugify_route(route: str) -> str:
    if route == "/":
        return "home"
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", route.strip("/"))
    return cleaned.strip("_")[:80] or "route"


def _server_ready(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as resp:
            return 200 <= resp.status < 500
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def _wait_for_server(url: str, timeout_s: float, proc: subprocess.Popen[str] | None) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if _server_ready(url):
            return
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(
                f"Flet web server exited early with code {proc.returncode}. "
                "Make sure `flet-web` is installed for the current Flet version."
            )
        time.sleep(0.5)
    raise TimeoutError(f"Flet web server did not become ready at {url} within {timeout_s:.0f}s.")


def _start_flet_web(port: int, log_path: Path, *, data_dir: Path) -> subprocess.Popen[str]:
    """Start the app on ``port`` with its storage in ``data_dir``.

    Runs ``src/main.py`` directly because ``flet run`` overwrites
    ``FLET_APP_STORAGE_DATA`` with ``.flet/storage/data``, hiding seeded sets.
    """
    data_dir = data_dir.resolve()
    temp_dir = data_dir / "temp"
    temp_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env.pop("DISPLAY", None)
    env["FLET_FORCE_WEB_SERVER"] = "true"
    env["FLET_SERVER_IP"] = "127.0.0.1"
    env["FLET_SERVER_PORT"] = str(port)
    env["FLET_APP_STORAGE_DATA"] = str(data_dir)
    env["FLET_APP_STORAGE_TEMP"] = str(temp_dir)
    env["PYTHONUNBUFFERED"] = "1"

    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as log_file:
        return subprocess.Popen(
            [sys.executable, str(REPO_ROOT / "src" / "main.py")],
            stdout=log_file,
            stderr=subprocess.STDOUT,
            cwd=data_dir,
            env=env,
            text=True,
        )


def _wait_until_settled(page: Any, wait_ms: int) -> bytes:
    """Wait ``wait_ms``, then until two consecutive frames match; return the last frame."""
    page.wait_for_timeout(wait_ms)
    frame = page.screenshot()
    deadline = time.monotonic() + ROUTE_TIMEOUT_S
    while time.monotonic() < deadline:
        page.wait_for_timeout(300)
        current = page.screenshot()
        if current == frame:
            break
        frame = current
    return frame


def _open_route(page: Any, base_url: str, route: str, wait_ms: int) -> str | None:
    """Load the app and navigate to ``route``; return an error if it did not open.

    The app always resets to ``/`` on startup, so opening a deep URL directly
    shows Home. Navigation therefore happens through browser history once the
    app is running.
    """
    page.goto(f"{base_url.rstrip('/')}/", wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_selector("flt-glass-pane, flutter-view, canvas", timeout=30_000)
    home_frame = _wait_until_settled(page, wait_ms)
    if route == "/":
        return None

    page.evaluate(
        """route => {
            history.pushState({}, "", route);
            window.dispatchEvent(new PopStateEvent("popstate", { state: {} }));
        }""",
        route,
    )
    frame = _wait_until_settled(page, wait_ms)

    # A rejected route (unknown path, missing set) makes the app rewrite the URL.
    opened = urllib.parse.urlsplit(page.url).path
    if opened != urllib.parse.urlsplit(route).path:
        return f"app redirected to {opened}"
    if frame == home_frame:
        return "screen is identical to Home"
    return None


def _capture_screenshots(
    base_url: str,
    routes: list[str],
    viewports: list[Viewport],
    out_dir: Path,
    themes: list[str],
    wait_ms: int,
    dpr: float,
    scroll_steps: int,
) -> tuple[list[Path], list[str]]:
    """Capture every route and return saved PNG paths plus routes that failed to open."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Install it with:\n"
            "  uv pip install playwright && uv run playwright install chromium"
        ) from exc

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    failed: list[str] = []
    console_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--use-gl=angle",
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
            ],
        )
        try:
            for theme in themes:
                for vp in viewports:
                    effective_dpr = 1.0 if vp.width >= 1024 else dpr
                    context = browser.new_context(
                        viewport={"width": vp.width, "height": vp.height},
                        device_scale_factor=effective_dpr,
                        color_scheme=theme,
                    )
                    # The app reads its theme from SharedPreferences (localStorage on
                    # web), not from the browser's color scheme.
                    context.add_init_script(
                        f"localStorage.setItem('flutter.theme_mode', {json.dumps(json.dumps(theme))});"
                    )
                    page = context.new_page()
                    label = f"{vp.label}/{theme}"
                    page.on(
                        "console",
                        lambda msg, lbl=label: console_errors.append(f"[{lbl}] {msg.text}")
                        if msg.type == "error"
                        else None,
                    )
                    page.on(
                        "pageerror",
                        lambda err, lbl=label: console_errors.append(f"[{lbl}] PAGEERROR: {err}"),
                    )

                    for route in routes:
                        slug = _slugify_route(route)
                        dest = out_dir / f"{vp.label}__{theme}__{slug}.png"
                        error = _open_route(page, base_url, route, wait_ms)
                        if error is not None:
                            dest.unlink(missing_ok=True)
                            failed.append(f"[{label}] {route}: {error}")
                            print(f"FAILED {route}  ({label}): {error}", file=sys.stderr)
                            continue

                        page.screenshot(path=str(dest), full_page=False)
                        saved.append(dest)
                        print(f"SAVED {dest}  (viewport={vp.width}x{vp.height}, theme={theme}, route={route})")

                        if scroll_steps > 0:
                            page.mouse.move(vp.width / 2, vp.height / 2)
                            delta_y = int(vp.height * 0.75)
                            for step in range(1, scroll_steps + 1):
                                page.mouse.wheel(0, delta_y)
                                page.wait_for_timeout(600)
                                scroll_dest = out_dir / f"{vp.label}__{theme}__{slug}__scroll{step}.png"
                                page.screenshot(path=str(scroll_dest), full_page=False)
                                saved.append(scroll_dest)
                                print(
                                    f"SAVED {scroll_dest}  (viewport={vp.width}x{vp.height}, "
                                    f"theme={theme}, route={route}, scroll={step})"
                                )

                    context.close()
        finally:
            browser.close()

    if console_errors:
        print("\nBrowser console errors captured:", file=sys.stderr)
        for line in console_errors[:20]:
            print(f"  {line}", file=sys.stderr)

    return saved, failed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Capture mobile screenshots of the Flet web app using Playwright."
    )
    parser.add_argument(
        "--url",
        default=None,
        help="Base URL of an already running Flet web server (default: http://127.0.0.1:<port>).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8550,
        help="Port to use when starting Flet web with --start (default: 8550).",
    )
    parser.add_argument(
        "--start",
        action="store_true",
        help="Start the web app with isolated storage and stop it when finished.",
    )
    parser.add_argument(
        "--seed",
        action="store_true",
        help="Seed the isolated storage with demo + long-text stress sets (requires --start).",
    )
    parser.add_argument(
        "--reset-seed",
        action="store_true",
        help="Reset the seeded data dir before populating (implies --seed).",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Storage dir for --start (default: <out-dir>/seed_data with --seed, else <out-dir>/empty_data).",
    )
    parser.add_argument(
        "--include-deep",
        action="store_true",
        help="Include deep routes (create/edit/settings/learn/session, plus review routes if present).",
    )
    parser.add_argument(
        "--routes",
        nargs="+",
        default=None,
        help="Explicit routes to capture (overrides auto-discovered defaults).",
    )
    parser.add_argument(
        "--viewport",
        dest="viewports",
        action="append",
        type=_parse_viewport,
        help="Custom viewport WIDTHxHEIGHT or label=WIDTHxHEIGHT (repeatable).",
    )
    parser.add_argument(
        "--include-desktop",
        action="store_true",
        help="Include wide desktop regression viewport (1280x800) alongside phone viewports.",
    )
    parser.add_argument(
        "--all-viewports",
        action="store_true",
        help=(
            "Include narrow 320x568 phone stress viewport and wide 1280x800 desktop "
            "regression viewport."
        ),
    )
    parser.add_argument(
        "--theme",
        dest="themes",
        nargs="+",
        choices=["light", "dark"],
        default=["light"],
        help="One or both app themes, e.g. `--theme light dark` (default: light).",
    )
    parser.add_argument(
        "--scroll-steps",
        type=int,
        default=0,
        help="Extra downward scroll screenshots per route to inspect lower sections (default: 0).",
    )
    parser.add_argument(
        "--dpr",
        type=float,
        default=2.0,
        help="Device pixel ratio for mobile viewports (default: 2.0; wide >=1024px uses 1.0).",
    )
    parser.add_argument(
        "--wait-ms",
        type=int,
        default=2500,
        help="Minimum milliseconds to wait after app load and after navigation (default: 2500).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(".ui_snapshots"),
        help="Directory to store PNG screenshots (default: .ui_snapshots).",
    )
    parser.add_argument(
        "--startup-timeout",
        type=float,
        default=90.0,
        help="Seconds to wait for Flet web server startup (default: 90).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    should_seed = args.seed or args.reset_seed
    if args.start and args.url:
        parser.error("--start launches its own server; use --port instead of --url.")
    if should_seed and not args.start:
        parser.error("--seed requires --start: a running server keeps using its own storage.")

    base_url = args.url or f"http://127.0.0.1:{args.port}"
    if args.start and _server_ready(base_url):
        parser.error(f"Port {args.port} is already in use; pick another one with --port.")
    data_dir: Path = args.data_dir or args.out_dir / ("seed_data" if should_seed else "empty_data")

    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from seed_ui_audit_data import STRESS_DEFINITIONS_FILE, seed_audit_data

    if should_seed:
        summary = seed_audit_data(data_dir, reset=args.reset_seed)
        print(
            f"Seeded isolated audit storage at {data_dir.resolve()} "
            f"({len(summary['sets'])} sets ready)"
        )

    routes = args.routes or _discover_routes(
        include_deep=args.include_deep,
        stress_file=STRESS_DEFINITIONS_FILE,
    )

    viewports = args.viewports or list(DEFAULT_VIEWPORTS)
    if not args.viewports:
        if args.all_viewports:
            viewports = [NARROW_VIEWPORT, *viewports, DESKTOP_VIEWPORT]
        elif args.include_desktop:
            viewports = [*viewports, DESKTOP_VIEWPORT]

    proc: subprocess.Popen[str] | None = None
    try:
        if args.start:
            log_path = args.out_dir / "flet-web.log"
            proc = _start_flet_web(args.port, log_path, data_dir=data_dir)
            _wait_for_server(base_url, args.startup_timeout, proc)
        elif not _server_ready(base_url):
            print(
                f"No Flet web server listening at {base_url}. "
                "Pass --start to launch the app automatically.",
                file=sys.stderr,
            )
            return 1

        saved, failed = _capture_screenshots(
            base_url=base_url,
            routes=routes,
            viewports=viewports,
            out_dir=args.out_dir,
            themes=args.themes,
            wait_ms=args.wait_ms,
            dpr=args.dpr,
            scroll_steps=args.scroll_steps,
        )
        print(f"\nCaptured {len(saved)} screenshot(s) in {args.out_dir}")
        if failed:
            print(f"{len(failed)} route(s) did not open and were NOT captured:", file=sys.stderr)
            for line in failed:
                print(f"  {line}", file=sys.stderr)
            return 1
        return 0
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())
