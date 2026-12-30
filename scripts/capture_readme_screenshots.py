"""Generate clean, reproducible dark-mode README screenshots via Flet Web + Playwright.

Seeds an isolated temporary storage directory with the three bundled demo sets,
realistic learning progress, and 15 weeks of deterministic SM-2 review history,
then captures six Retina-resolution (430x850 @ 2x DPR) mobile PNGs into
``screens/`` without any OS window frame:

1. ``screens/home.png`` — Home screen with pinned Daily reviews card and demo sets
2. ``screens/set_overview.png`` — Word formation set overview with progress & filters
3. ``screens/learn_session.png`` — Active definition learning round with example hint
4. ``screens/review_hub.png`` — Daily reviews hub with 7-day activity bar chart
5. ``screens/review_flashcard.png`` — Revealed SM-2 flashcard with rating intervals
6. ``screens/review_stats.png`` — Review statistics with heatmap, maturity & retention

Usage:
    uv run python scripts/capture_readme_screenshots.py
"""

from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import tempfile
import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
SRC_DIR = REPO_ROOT / "src"

VIEWPORT_WIDTH = 430
VIEWPORT_HEIGHT = 850
DEVICE_SCALE_FACTOR = 2.0
THEME = "dark"
DEFAULT_PORT = 8562
MOBILE_USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8 Pro) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0.0.0 Mobile Safari/537.36"
)

DEMO_DEFINITIONS_FILE = "DemoEnDefinitions_definitions.csv"
DEMO_WORDS_FILE = "DemoWordFormation_words.csv"
DEMO_ENPL_FILE = "DemoEnPl_definitions.csv"


def _ensure_paths() -> None:
    for path in (str(SRC_DIR), str(SCRIPTS_DIR)):
        if path not in sys.path:
            sys.path.insert(0, path)


def seed_readme_showcase_data(data_dir: Path) -> None:
    """Populate ``data_dir`` with clean demo sets and rich, realistic SRS history."""
    resolved = data_dir.resolve()
    csv_dir = resolved / "csv_files"
    csv_dir.mkdir(parents=True, exist_ok=True)

    os.environ["FLET_APP_STORAGE_DATA"] = str(resolved)
    _ensure_paths()

    from sqlmodel import select

    from learning_app.data.app_data import (
        load_set,
        record_set_use,
        save_set,
    )
    from learning_app.data.constants import CHECKS_COLUMN, StatsColumns
    from learning_app.data.demo_sets import install_demo_sets
    from learning_app.data.file_path_manager import FilePathManager
    from learning_app.data.models import CardReview, ReviewLog
    from learning_app.data.repository import _session, cards_for, init_db, reset_storage
    from learning_app.data.srs import ReviewRating, local_review_day

    FilePathManager._data_dir = str(resolved)
    FilePathManager._csv_dir = str(csv_dir)
    FilePathManager._initialized = True
    reset_storage()
    init_db()

    install_demo_sets()

    # Apply clean, realistic learning progress across all three demo sets so
    # both the word-list overview and learn session look active and varied.
    # Mix Known (green), Learned (orange), and To learn (blue-grey) in the
    # first rows of DemoWordFormation so set_overview showcases all states.
    word_known_indices = {0, 2, *range(4, 24)}
    _apply_set_progress(
        DEMO_WORDS_FILE,
        known_indices=word_known_indices,
        learned_indices={1, 24, 25, 26, 27, 28},
        unknown_indices={3, 29, 30},
        load_set=load_set,
        save_set=save_set,
        stats_cols=StatsColumns,
        checks_col=CHECKS_COLUMN,
    )
    _apply_set_progress(
        DEMO_DEFINITIONS_FILE,
        # Keep indices 0..5 Known (including "alleviate" at index 1 for SRS hero)
        # and leave indices 6..11 in active/unverified states for a lively learn session.
        known_indices={0, 1, 2, 3, 4, 5},
        learned_indices={6, 7},
        unknown_indices={8},
        load_set=load_set,
        save_set=save_set,
        stats_cols=StatsColumns,
        checks_col=CHECKS_COLUMN,
    )
    _apply_set_progress(
        DEMO_ENPL_FILE,
        known_indices=set(range(11)),
        learned_indices={11, 12, 13},
        unknown_indices={14},
        load_set=load_set,
        save_set=save_set,
        stats_cols=StatsColumns,
        checks_col=CHECKS_COLUMN,
    )

    # Order sets neatly on Home (most recently used first).
    record_set_use(DEMO_ENPL_FILE)
    record_set_use(DEMO_WORDS_FILE)
    record_set_use(DEMO_DEFINITIONS_FILE)

    # Build deterministic SRS schedules and 12 weeks of review logs.
    today = local_review_day()
    now_utc = datetime.now(UTC).replace(microsecond=0)
    rng = random.Random(2026)

    def_cards = cards_for(DEMO_DEFINITIONS_FILE)
    word_cards = cards_for(DEMO_WORDS_FILE)
    enpl_cards = cards_for(DEMO_ENPL_FILE)

    # Known cards eligible for SRS schedules.
    known_def = def_cards[:6]
    known_words = [word_cards[i] for i in sorted(word_known_indices)]
    known_enpl = enpl_cards[:11]
    all_known = known_def + known_words + known_enpl  # 39 Known cards total

    # Hero card #1 in /review/session: "alleviate" (index 1 of DemoEnDefinitions).
    # Setting due_date to today - 2 days guarantees it sorts first in the queue.
    hero_card = known_def[1]
    other_cards = [c for c in all_known if c.id != hero_card.id]

    with _session() as session:
        # Clear any auto-enrolled rows first so our showcase schedule is exact.
        for existing in session.exec(select(CardReview)).all():
            session.delete(existing)
        session.flush()

        # 1. Hero card (Young, overdue by 2 days -> guaranteed first in review session)
        session.add(
            CardReview(
                card_id=hero_card.id,
                due_date=(today - timedelta(days=2)).isoformat(),
                interval_days=6,
                ease_factor=2.5,
                repetitions=2,
                lapses=0,
                last_reviewed_at=now_utc - timedelta(days=8),
                enrolled_at=now_utc - timedelta(days=18),
                excluded=False,
            )
        )

        # 2. Remaining 38 cards distributed across Due Today, New, Young, Mature:
        #    - 7 Young cards due today (total 8 due cards today incl. hero)
        #    - 5 New enrolled cards (3 due today, 2 due tomorrow -> 11 cards in today's queue)
        #    - 8 Young cards due over the next 1..10 days
        #    - 18 Mature cards (interval 22..54 days) due over the next 1..28 days
        idx = 0

        # 7 Young cards due today
        for i in range(7):
            card = other_cards[idx]
            idx += 1
            interval = [3, 4, 6, 7, 10, 12, 15][i]
            session.add(
                CardReview(
                    card_id=card.id,
                    due_date=today.isoformat(),
                    interval_days=interval,
                    ease_factor=round(2.35 + (i % 3) * 0.12, 2),
                    repetitions=2 + (i % 2),
                    lapses=1 if i == 2 else 0,
                    last_reviewed_at=now_utc - timedelta(days=interval),
                    enrolled_at=now_utc - timedelta(days=interval + 14),
                    excluded=False,
                )
            )

        # 5 New cards (never reviewed yet: last_reviewed_at=None, all ready today
        # so the 7-day legend stays on one crisp row without wrapping)
        for _ in range(5):
            card = other_cards[idx]
            idx += 1
            session.add(
                CardReview(
                    card_id=card.id,
                    due_date=today.isoformat(),
                    interval_days=0,
                    ease_factor=2.5,
                    repetitions=0,
                    lapses=0,
                    last_reviewed_at=None,
                    enrolled_at=now_utc - timedelta(days=1),
                    excluded=False,
                )
            )

        # 8 Young cards scheduled in the upcoming 1..10 days
        upcoming_young_offsets = [1, 1, 2, 3, 4, 5, 7, 9]
        for i, offset in enumerate(upcoming_young_offsets):
            card = other_cards[idx]
            idx += 1
            interval = [4, 6, 8, 9, 11, 14, 16, 18][i]
            session.add(
                CardReview(
                    card_id=card.id,
                    due_date=(today + timedelta(days=offset)).isoformat(),
                    interval_days=interval,
                    ease_factor=round(2.4 + (i % 4) * 0.08, 2),
                    repetitions=2 + (i % 3),
                    lapses=0,
                    last_reviewed_at=now_utc - timedelta(days=max(1, interval - offset)),
                    enrolled_at=now_utc - timedelta(days=interval + 12),
                    excluded=False,
                )
            )

        # Remaining 18 cards -> Mature (interval >= 21 days)
        mature_offsets = [1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 16, 19, 24]
        for i, card in enumerate(other_cards[idx:]):
            offset = mature_offsets[i % len(mature_offsets)]
            interval = 22 + (i * 2) % 30
            session.add(
                CardReview(
                    card_id=card.id,
                    due_date=(today + timedelta(days=offset)).isoformat(),
                    interval_days=interval,
                    ease_factor=round(2.5 + (i % 5) * 0.06, 2),
                    repetitions=4 + (i % 4),
                    lapses=0,
                    last_reviewed_at=now_utc - timedelta(days=max(1, interval - offset)),
                    enrolled_at=now_utc - timedelta(days=interval + 25),
                    excluded=False,
                )
            )

        # 3. 15 weeks (105 days) of realistic review logs for heatmap, streaks,
        #    7-day bar chart, and 30-day retention (~92% retention).
        #    Keep a clean 14-day current streak ending today, and an 18-day
        #    longest streak earlier in the quarter.
        reviewed_pool = [hero_card, *other_cards[:33]]
        ratings_weighted = (
            [ReviewRating.GOOD] * 66
            + [ReviewRating.EASY] * 16
            + [ReviewRating.HARD] * 10
            + [ReviewRating.AGAIN] * 8
        )

        for days_ago in range(104, -1, -1):
            day = today - timedelta(days=days_ago)

            if days_ago == 0:
                # 5 reviews already done today -> Today bar is nicely populated
                # while 13 cards remain due for today's session.
                count = 5
            elif days_ago <= 13:
                # Active 14-day streak (including full 7-day weekly bar chart)
                weekly_counts = {
                    1: 14,
                    2: 11,
                    3: 16,
                    4: 9,
                    5: 13,
                    6: 18,
                    7: 10,
                    8: 12,
                    9: 8,
                    10: 15,
                    11: 11,
                    12: 7,
                    13: 13,
                }
                count = weekly_counts[days_ago]
            elif days_ago == 14:
                # Single rest day to cap current streak cleanly at 14d
                count = 0
            elif 15 <= days_ago <= 32:
                # Earlier 18-day longest streak
                count = rng.randint(6, 17)
            elif days_ago in {33, 39, 44, 45, 52, 60, 61, 68, 74, 79, 86, 91, 97, 102}:
                # Realistic occasional rest days in earlier weeks
                count = 0
            else:
                count = rng.randint(3, 15)

            for seq in range(count):
                card = reviewed_pool[(days_ago * 7 + seq) % len(reviewed_pool)]
                rating = rng.choice(ratings_weighted)
                is_new = (seq == 0) and (days_ago % 3 == 0)
                before = 0 if is_new else rng.choice([1, 4, 6, 10, 14, 21])
                after = 0 if rating == ReviewRating.AGAIN else max(1, before + rng.randint(2, 8))
                session.add(
                    ReviewLog(
                        card_id=card.id,
                        rating=int(rating),
                        reviewed_date=day.isoformat(),
                        reviewed_at=now_utc - timedelta(days=days_ago, minutes=seq * 2),
                        is_new_enrollment=is_new,
                        interval_before=before,
                        interval_after=after,
                    )
                )


def _apply_set_progress(
    file_name: str,
    *,
    known_indices: set[int],
    learned_indices: set[int],
    unknown_indices: set[int],
    load_set: Any,
    save_set: Any,
    stats_cols: Any,
    checks_col: str,
) -> None:
    df = load_set(file_name)
    for row_idx in range(len(df)):
        if row_idx in known_indices:
            df.at[row_idx, stats_cols.CORRECT_ANSWERS.value] = 3
            df.at[row_idx, stats_cols.GOOD_ANSWERS_IN_A_ROW.value] = True
            df.at[row_idx, stats_cols.GOOD_ANSWER.value] = True
            df.at[row_idx, stats_cols.WORD_TO_LEARN.value] = False
            df.at[row_idx, checks_col] = 3
        elif row_idx in learned_indices:
            df.at[row_idx, stats_cols.CORRECT_ANSWERS.value] = 1
            df.at[row_idx, stats_cols.GOOD_ANSWERS_IN_A_ROW.value] = False
            df.at[row_idx, stats_cols.GOOD_ANSWER.value] = True
            df.at[row_idx, stats_cols.WORD_TO_LEARN.value] = False
            df.at[row_idx, checks_col] = 1
        elif row_idx in unknown_indices:
            df.at[row_idx, stats_cols.CORRECT_ANSWERS.value] = 1
            df.at[row_idx, stats_cols.GOOD_ANSWERS_IN_A_ROW.value] = False
            df.at[row_idx, stats_cols.GOOD_ANSWER.value] = False
            df.at[row_idx, stats_cols.WORD_TO_LEARN.value] = True
            df.at[row_idx, checks_col] = 3
    save_set(df, file_name)


def _capture_all(base_url: str, out_dir: Path, wait_ms: int) -> list[Path]:
    from playwright.sync_api import sync_playwright
    from ui_snapshot import _open_route, _wait_until_settled

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []

    encoded_words = urllib.parse.quote(DEMO_WORDS_FILE, safe="")
    encoded_defs = urllib.parse.quote(DEMO_DEFINITIONS_FILE, safe="")

    # (filename, route, action, use_mobile_ua)
    # Emulate Android mobile UA on learn_session so Flet hides the desktop-only
    # keyboard-shortcut footer ("Ctrl+Enter / Ctrl+B") on mobile-sized shots.
    shots: list[tuple[str, str, str | None, bool]] = [
        ("home.png", "/", None, False),
        ("set_overview.png", f"/set/learn?file={encoded_words}", None, False),
        ("learn_session.png", f"/set/learn/session?file={encoded_defs}", None, True),
        ("review_hub.png", "/review", None, False),
        ("review_flashcard.png", "/review/session", "reveal_flashcard", False),
        ("review_stats.png", "/review/stats", None, False),
    ]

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
            for filename, route, action, use_mobile_ua in shots:
                context_kwargs: dict[str, Any] = {
                    "viewport": {"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
                    "device_scale_factor": DEVICE_SCALE_FACTOR,
                    "color_scheme": THEME,
                }
                if use_mobile_ua:
                    context_kwargs.update(
                        user_agent=MOBILE_USER_AGENT,
                    )
                context = browser.new_context(**context_kwargs)
                context.add_init_script(
                    f"localStorage.setItem('flutter.theme_mode', {json.dumps(json.dumps(THEME))});"
                )
                page = context.new_page()
                try:
                    error = _open_route(page, base_url, route, wait_ms)
                    if error is not None:
                        raise RuntimeError(f"Failed to open {route}: {error}")

                    if action == "reveal_flashcard":
                        before_reveal = page.screenshot()
                        # Focus the Flutter canvas and press Space to reveal the SM-2 answer.
                        page.mouse.click(VIEWPORT_WIDTH / 2, VIEWPORT_HEIGHT / 2)
                        page.wait_for_timeout(200)
                        page.keyboard.press("Space")
                        after_reveal = _wait_until_settled(page, 1200)
                        if after_reveal == before_reveal:
                            page.keyboard.press("Control+Enter")
                            after_reveal = _wait_until_settled(page, 1200)
                        if after_reveal == before_reveal:
                            raise RuntimeError(
                                "Flashcard did not reveal after pressing Space / Ctrl+Enter."
                            )

                    dest = out_dir / filename
                    page.screenshot(path=str(dest), full_page=False)
                    saved.append(dest)
                    print(f"SAVED {dest}  (route={route}, action={action or 'none'})")
                finally:
                    context.close()
        finally:
            browser.close()

    return saved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate clean dark-mode README screenshots in screens/."
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "screens",
        help="Destination directory for PNG screenshots (default: screens/).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Local port for temporary Flet web server (default: {DEFAULT_PORT}).",
    )
    parser.add_argument(
        "--wait-ms",
        type=int,
        default=2500,
        help="Minimum wait after navigation in ms (default: 2500).",
    )
    args = parser.parse_args(argv)

    _ensure_paths()
    from ui_snapshot import _server_ready, _start_flet_web, _wait_for_server

    base_url = f"http://127.0.0.1:{args.port}"
    if _server_ready(base_url):
        print(f"Port {args.port} is already in use; pass --port.", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="readme_shots_") as tmp:
        tmp_path = Path(tmp)
        data_dir = tmp_path / "data"
        log_path = tmp_path / "flet-web.log"

        seed_readme_showcase_data(data_dir)
        print(f"Seeded clean showcase data in {data_dir}")

        proc: subprocess.Popen[str] | None = None
        try:
            proc = _start_flet_web(args.port, log_path, data_dir=data_dir)
            _wait_for_server(base_url, 90.0, proc)
            saved = _capture_all(base_url, args.out_dir, args.wait_ms)
            print(f"\nCaptured {len(saved)} README screenshots in {args.out_dir}")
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
