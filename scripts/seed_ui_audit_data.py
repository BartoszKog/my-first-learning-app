"""Seed an isolated Flet storage directory with demo + worst-case UI audit sets.

Fresh cloud containers start with an empty SQLite database, which leaves `/`
and deep learning screens empty during visual audits. This script populates a
dedicated ``FLET_APP_STORAGE_DATA`` directory with:

1. All bundled demo sets (``install_demo_sets()``).
2. ``UiStressLongCopy_definitions.csv`` — max-length title, long subtitle with
   counters/symbols, long definitions, multi-word answers, example sentences
   with ``{gaps}``, and mixed progress statistics (known, relearning, unknown,
   unverified, high check counts for hardest-word chips).
3. ``UiStressLongWords_words.csv`` — long multi-part word-formation entries
   with mixed statistics.

Usage:
    uv run python scripts/seed_ui_audit_data.py --data-dir .ui_snapshots/seed_data
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

STRESS_DEFINITIONS_FILE = "UiStressLongCopy_definitions.csv"
STRESS_WORDS_FILE = "UiStressLongWords_words.csv"


def _ensure_src_on_path() -> None:
    src_dir = str((Path(__file__).resolve().parents[1] / "src").resolve())
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)


def seed_audit_data(data_dir: Path, *, reset: bool = False) -> dict[str, list[str]]:
    """Populate ``data_dir`` with demo and stress-test sets without touching real storage."""
    resolved = data_dir.resolve()
    csv_dir = resolved / "csv_files"
    csv_dir.mkdir(parents=True, exist_ok=True)

    if reset:
        db_file = resolved / "learning.sqlite"
        if db_file.exists():
            db_file.unlink()
        for item in csv_dir.glob("*.csv"):
            item.unlink()

    os.environ["FLET_APP_STORAGE_DATA"] = str(resolved)
    _ensure_src_on_path()

    import pandas as pd

    from learning_app.data.app_data import (
        add_new_file,
        get_file_names,
        record_set_use,
        save_set,
    )
    from learning_app.data.constants import (
        CHECKS_COLUMN,
        EXAMPLE_SENTENCE_COLUMN,
        PartsOfSpeech,
        StatsColumns,
        WordDefinitions,
    )
    from learning_app.data.demo_sets import install_demo_sets
    from learning_app.data.file_path_manager import FilePathManager
    from learning_app.data.repository import init_db, reset_storage

    FilePathManager._data_dir = str(resolved)
    FilePathManager._csv_dir = str(csv_dir)
    FilePathManager._initialized = True
    reset_storage()
    init_db()

    demo_result = install_demo_sets()
    existing = set(get_file_names())
    stress_added: list[str] = []

    if STRESS_DEFINITIONS_FILE not in existing:
        def_rows = [
            {
                WordDefinitions.DEFINITION.value: (
                    "To systematically reorganize an overcrowded mobile interface so "
                    "every button label remains on a single line even at 320 px width"
                ),
                WordDefinitions.WORD.value: "streamline responsively",
                EXAMPLE_SENTENCE_COLUMN: (
                    "We had to {streamline responsively} before shipping the narrow-screen update."
                ),
                StatsColumns.CORRECT_ANSWERS.value: 18,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: False,
                StatsColumns.GOOD_ANSWER.value: False,
                StatsColumns.WORD_TO_LEARN.value: True,
                CHECKS_COLUMN: 42,
            },
            {
                WordDefinitions.DEFINITION.value: (
                    "An unexpectedly long multi-clause explanation with counters like "
                    "128 / 250 (85 %) and parenthetical notes that stress line wrapping"
                ),
                WordDefinitions.WORD.value: "counterproductive verbosity",
                EXAMPLE_SENTENCE_COLUMN: (
                    "Avoid {counterproductive verbosity} inside compact action buttons."
                ),
                StatsColumns.CORRECT_ANSWERS.value: 4,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
                StatsColumns.GOOD_ANSWER.value: True,
                StatsColumns.WORD_TO_LEARN.value: False,
                CHECKS_COLUMN: 5,
            },
            {
                WordDefinitions.DEFINITION.value: (
                    "A state in which a card needs three consecutive clean confirmations "
                    "after an earlier mistake during an active practice round"
                ),
                WordDefinitions.WORD.value: "relearning streak",
                EXAMPLE_SENTENCE_COLUMN: (
                    "One missed answer moves the card onto a {relearning streak} path."
                ),
                StatsColumns.CORRECT_ANSWERS.value: 2,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: False,
                StatsColumns.GOOD_ANSWER.value: True,
                StatsColumns.WORD_TO_LEARN.value: True,
                CHECKS_COLUMN: 6,
            },
            {
                WordDefinitions.DEFINITION.value: (
                    "Short unverified definition used to verify default card spacing"
                ),
                WordDefinitions.WORD.value: "concise label",
                EXAMPLE_SENTENCE_COLUMN: "Prefer a {concise label} on primary buttons.",
                StatsColumns.CORRECT_ANSWERS.value: 0,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: False,
                StatsColumns.GOOD_ANSWER.value: False,
                StatsColumns.WORD_TO_LEARN.value: False,
                CHECKS_COLUMN: 0,
            },
        ]
        save_set(pd.DataFrame(def_rows), STRESS_DEFINITIONS_FILE)
        add_new_file(
            STRESS_DEFINITIONS_FILE,
            "Long Mobile UI Audit",
            "Long subtitle stress test — counters 128 / 250 (85 %)",
        )
        record_set_use(STRESS_DEFINITIONS_FILE)
        stress_added.append(STRESS_DEFINITIONS_FILE)

    if STRESS_WORDS_FILE not in existing:
        word_rows = [
            {
                PartsOfSpeech.VERB.value: "misunderstand / reinterpret",
                PartsOfSpeech.PERSON.value: "communicator / interpreter",
                PartsOfSpeech.THING.value: "miscommunication / interpretation",
                PartsOfSpeech.ADJECTIVE.value: "incomprehensible / unambiguous",
                PartsOfSpeech.ADVERB.value: "incomprehensibly / unambiguously",
                StatsColumns.CORRECT_ANSWERS.value: 9,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: False,
                StatsColumns.GOOD_ANSWER.value: False,
                StatsColumns.WORD_TO_LEARN.value: True,
                CHECKS_COLUMN: 27,
            },
            {
                PartsOfSpeech.VERB.value: "stabilize",
                PartsOfSpeech.PERSON.value: "stabilizer",
                PartsOfSpeech.THING.value: "destabilization",
                PartsOfSpeech.ADJECTIVE.value: "unstabilized",
                PartsOfSpeech.ADVERB.value: "steadily",
                StatsColumns.CORRECT_ANSWERS.value: 3,
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: True,
                StatsColumns.GOOD_ANSWER.value: True,
                StatsColumns.WORD_TO_LEARN.value: False,
                CHECKS_COLUMN: 3,
            },
        ]
        save_set(pd.DataFrame(word_rows), STRESS_WORDS_FILE)
        add_new_file(
            STRESS_WORDS_FILE,
            "Long Word Formations",
            "Multi-column long word forms stress set",
        )
        stress_added.append(STRESS_WORDS_FILE)

    return {
        "demo_added": demo_result.added,
        "demo_skipped": demo_result.skipped,
        "stress_added": stress_added,
        "sets": list(get_file_names()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Seed an isolated FLET_APP_STORAGE_DATA directory for mobile UI audits."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(".ui_snapshots/seed_data"),
        help="Target storage directory (default: .ui_snapshots/seed_data).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete existing seeded SQLite/CSV files in --data-dir before seeding.",
    )
    args = parser.parse_args(argv)
    summary = seed_audit_data(args.data_dir, reset=args.reset)
    print(f"Seeded data dir: {args.data_dir.resolve()}")
    print(f"Sets available ({len(summary['sets'])}): {', '.join(summary['sets'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
