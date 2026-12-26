"""Letter-level diff between a typed answer and the stored answer.

A wrong Check uses these pieces to mark which typed letters are wrong and
which letters are missing. Comparison is case-insensitive, like grading, but
each piece keeps the original spelling of the text it came from.
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

CLOSE_MATCH_RATIO = 0.5
"""Below this similarity the typed text is shown without letter marks."""

PieceKind = Literal["same", "wrong", "missing"]

_SLASH_JOIN = " / "


@dataclass(frozen=True)
class DiffPiece:
    """One run of the typed answer, or of letters it lacks.

    ``same`` and ``wrong`` text comes from the typed answer. ``missing`` text
    comes from the stored answer and is not in the typed answer.
    """

    kind: PieceKind
    text: str


def _alternatives(expected: str) -> list[str]:
    parts = (
        [part.strip() for part in expected.split("/")]
        if "/" in expected
        else [expected]
    )
    return [part for part in parts if part] or [expected]


def _ratio(typed: str, target: str) -> float:
    return SequenceMatcher(None, typed.lower(), target.lower()).ratio()


def closest_alternative(typed: str, expected: str) -> str:
    """Return the slash alternative of ``expected`` most similar to ``typed``.

    Args:
        typed: Typed answer, or one slash piece of it.
        expected: Stored answer, possibly with ``/`` alternatives.

    Returns:
        The trimmed alternative with the highest similarity. Ties keep the
        first alternative.
    """
    typed = typed.strip()
    return max(_alternatives(expected), key=lambda alt: _ratio(typed, alt))


def _append(pieces: list[DiffPiece], kind: PieceKind, text: str) -> None:
    if not text:
        return
    if pieces and pieces[-1].kind == kind:
        pieces[-1] = DiffPiece(kind, pieces[-1].text + text)
    else:
        pieces.append(DiffPiece(kind, text))


def _diff_one(typed: str, target: str, pieces: list[DiffPiece]) -> None:
    matcher = SequenceMatcher(None, typed.lower(), target.lower())
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            _append(pieces, "same", typed[i1:i2])
        if op in ("replace", "delete"):
            _append(pieces, "wrong", typed[i1:i2])
        if op in ("replace", "insert"):
            _append(pieces, "missing", target[j1:j2])


def diff_answer(typed: str, expected: str) -> tuple[list[DiffPiece], float]:
    """Diff ``typed`` against the closest form of ``expected``.

    A typed ``/`` lists several forms. Each form is diffed against its own
    closest alternative, and the forms are joined with ``" / "``.

    Args:
        typed: Text the user typed before Check.
        expected: Stored answer, possibly with ``/`` alternatives.

    Returns:
        The pieces in display order, and the similarity from ``0.0`` to
        ``1.0``. With several typed forms the similarity is the lowest one.
        Blank ``typed`` gives ``([], 0.0)``.
    """
    typed = typed.strip()
    if not typed:
        return [], 0.0
    forms = [form.strip() for form in typed.split("/")] if "/" in typed else [typed]
    pieces: list[DiffPiece] = []
    ratios: list[float] = []
    for index, form in enumerate(forms):
        if index:
            _append(pieces, "same", _SLASH_JOIN)
        target = closest_alternative(form, expected) if form else ""
        _diff_one(form, target, pieces)
        ratios.append(_ratio(form, target) if form else 0.0)
    return pieces, min(ratios)


def damerau_levenshtein_distance(first: str, second: str) -> int:
    """Return the restricted Damerau-Levenshtein edit distance between two strings.

    Single-character insertions, deletions, substitutions, and adjacent
    transpositions (such as ``ie`` vs ``ei``) each cost ``1``.
    """
    if first == second:
        return 0
    len_a = len(first)
    len_b = len(second)
    if len_a == 0:
        return len_b
    if len_b == 0:
        return len_a

    prev_prev = list(range(len_b + 1))
    prev = list(range(len_b + 1))
    for i in range(1, len_a + 1):
        curr = [i] + [0] * len_b
        char_a = first[i - 1]
        for j in range(1, len_b + 1):
            cost = 0 if char_a == second[j - 1] else 1
            best = min(
                prev[j] + 1,
                curr[j - 1] + 1,
                prev[j - 1] + cost,
            )
            if (
                i > 1
                and j > 1
                and char_a == second[j - 2]
                and first[i - 2] == second[j - 1]
            ):
                best = min(best, prev_prev[j - 2] + 1)
            curr[j] = best
        prev_prev, prev = prev, curr
    return prev[len_b]


def max_typo_distance(target: str) -> int:
    """Return the maximum edit distance treated as a close typo for ``target``.

    Very short words (1–3 characters) require an exact match so distinct words
    such as ``in``/``on`` or ``cat``/``car`` are not flagged as close typos.
    """
    length = len(target.strip())
    if length <= 3:
        return 0
    if length <= 6:
        return 1
    if length <= 12:
        return 2
    return 3


def _single_form_match_kind(piece: str, targets: list[str]) -> Literal["exact", "close", "wrong"]:
    if piece in targets:
        return "exact"
    for target in targets:
        limit = max_typo_distance(target)
        if limit > 0 and damerau_levenshtein_distance(piece, target) <= limit:
            return "close"
    return "wrong"


def is_close_typo(typed: str, expected: str) -> bool:
    """Return whether ``typed`` is a near-miss typo of ``expected``.

    Comparison is case-insensitive and supports ``/``-separated alternatives,
    matching exact answer grading. Exact matches and blank inputs return
    ``False``. When ``typed`` lists multiple ``/`` forms, every piece must be
    non-empty and either exact or within the typo limit, with at least one
    close piece.
    """
    typed_clean = typed.strip().lower()
    if not typed_clean:
        return False
    targets = [alt.strip().lower() for alt in _alternatives(expected) if alt.strip()]
    if not targets:
        return False
    if "/" not in typed_clean:
        return _single_form_match_kind(typed_clean, targets) == "close"

    pieces = [part.strip() for part in typed_clean.split("/")]
    if any(piece == "" for piece in pieces):
        return False
    kinds = [_single_form_match_kind(piece, targets) for piece in pieces]
    return "wrong" not in kinds and "close" in kinds

