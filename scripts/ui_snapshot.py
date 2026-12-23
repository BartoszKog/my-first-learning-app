"""Capture mobile-viewport PNG screenshots of the Flet web app for visual UI audits.

Flet web renders via Flutter CanvasKit (<canvas>), so DOM inspection alone cannot
detect button wrapping, awkward line breaks, orphan symbols, or Flutter overflow
bars. This script captures deterministic PNG screenshots across phone viewports
that an AI agent (or human) can inspect visually.

Examples:
    # Start Flet web automatically, capture default shell routes on 360x800 and 390x844
    uv run python scripts/ui_snapshot.py --start

    # Stress-test with a narrow phone (320x568) and dark theme on specific routes
    uv run python scripts/ui_snapshot.py --start --all-viewports --theme dark \
        --routes / /review /settings

    # Attach to an already running Flet web server on port 8000
    uv run python scripts/ui_snapshot.py --url http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import NamedTuple


class Viewport(NamedTuple):
    label: str
    width: int
    height: int


DEFAULT_VIEWPORTS = [
    Viewport("phone-small-360x800", 360, 800),
    Viewport("phone-standard-390x844", 390, 844),
]

NARROW_VIEWPORT = Viewport("phone-narrow-320x568", 320, 568)

DEFAULT_ROUTES = [
    "/",
    "/review",
    "/import-export",
    "/settings",
    "/info",
]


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
    return cleaned.strip("_") or "route"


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


def _start_flet_web(port: int, log_path: Path) -> subprocess.Popen[str]:
    env = os.environ.copy()
    env.pop("DISPLAY", None)
    env["FLET_FORCE_WEB_SERVER"] = "true"
    env["PYTHONUNBUFFERED"] = "1"
    cmd = [
        sys.executable,
        "-m",
        "flet.cli",
        "run",
        "--web",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        ".",
    ]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = log_path.open("w", encoding="utf-8")
    return subprocess.Popen(
        cmd,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        env=env,
        text=True,
    )


def _route_url(base_url: str, route: str) -> str:
    base = base_url.rstrip("/")
    normalized = route if route.startswith("/") else f"/{route}"
    return f"{base}/#{normalized}" if normalized != "/" else f"{base}/"


def _capture_screenshots(
    base_url: str,
    routes: list[str],
    viewports: list[Viewport],
    out_dir: Path,
    theme: str,
    wait_ms: int,
    dpr: float,
) -> list[Path]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Install it with:\n"
            "  uv pip install playwright && uv run playwright install chromium"
        ) from exc

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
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
            for vp in viewports:
                context = browser.new_context(
                    viewport={"width": vp.width, "height": vp.height},
                    device_scale_factor=dpr,
                    color_scheme=theme,
                )
                page = context.new_page()
                label = vp.label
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
                    target = _route_url(base_url, route)
                    page.goto(target, wait_until="domcontentloaded", timeout=60_000)
                    # Wait for Flutter Web to mount its canvas / glass pane.
                    page.wait_for_selector("flt-glass-pane, flutter-view, canvas", timeout=30_000)
                    page.wait_for_timeout(wait_ms)

                    filename = f"{vp.label}__{theme}__{_slugify_route(route)}.png"
                    dest = out_dir / filename
                    page.screenshot(path=str(dest), full_page=False)
                    saved.append(dest)
                    print(f"SAVED {dest}  (viewport={vp.width}x{vp.height}, route={route})")

                context.close()
        finally:
            browser.close()

    if console_errors:
        print("\nBrowser console errors captured:", file=sys.stderr)
        for line in console_errors[:20]:
            print(f"  {line}", file=sys.stderr)

    return saved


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
        help="Automatically start `flet run --web` and stop it when finished.",
    )
    parser.add_argument(
        "--routes",
        nargs="+",
        default=DEFAULT_ROUTES,
        help=f"Routes to capture (default: {' '.join(DEFAULT_ROUTES)}).",
    )
    parser.add_argument(
        "--viewport",
        dest="viewports",
        action="append",
        type=_parse_viewport,
        help="Custom viewport WIDTHxHEIGHT or label=WIDTHxHEIGHT (repeatable).",
    )
    parser.add_argument(
        "--all-viewports",
        action="store_true",
        help="Include narrow stress-test viewport (320x568) in addition to defaults.",
    )
    parser.add_argument(
        "--theme",
        choices=["light", "dark"],
        default="light",
        help="Emulated color scheme (default: light).",
    )
    parser.add_argument(
        "--dpr",
        type=float,
        default=2.0,
        help="Device pixel ratio for crisp text inspection (default: 2.0).",
    )
    parser.add_argument(
        "--wait-ms",
        type=int,
        default=2500,
        help="Milliseconds to wait after Flutter canvas mounts before taking screenshot.",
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
    args = build_parser().parse_args(argv)
    base_url = args.url or f"http://127.0.0.1:{args.port}"

    viewports = args.viewports or list(DEFAULT_VIEWPORTS)
    if args.all_viewports and not args.viewports:
        viewports = [NARROW_VIEWPORT, *viewports]

    proc: subprocess.Popen[str] | None = None
    try:
        if args.start and not _server_ready(base_url):
            log_path = args.out_dir / "flet-web.log"
            proc = _start_flet_web(args.port, log_path)
            _wait_for_server(base_url, args.startup_timeout, proc)
        elif not _server_ready(base_url):
            print(
                f"No Flet web server listening at {base_url}. "
                "Pass --start to launch it automatically, or start `flet run --web` first.",
                file=sys.stderr,
            )
            return 1

        saved = _capture_screenshots(
            base_url=base_url,
            routes=args.routes,
            viewports=viewports,
            out_dir=args.out_dir,
            theme=args.theme,
            wait_ms=args.wait_ms,
            dpr=args.dpr,
        )
        print(f"\nCaptured {len(saved)} screenshot(s) in {args.out_dir}")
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
