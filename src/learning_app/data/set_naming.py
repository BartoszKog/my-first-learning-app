"""Shared set-title capitalization, basename sanitization, and export/import naming.

This module is the single source of truth for learning-set suffixes
(``_words.csv`` and ``_definitions.csv``), title/subtitle capitalization
(uppercasing only the first character while keeping the rest intact),
internal storage basenames, human-readable export filenames, and deriving
title suggestions from CSV filenames.
"""

from __future__ import annotations

import os
import re

SET_SUFFIX_WORDS = "_words.csv"
SET_SUFFIX_DEFINITIONS = "_definitions.csv"
SET_SUFFIXES: tuple[str, str] = (SET_SUFFIX_WORDS, SET_SUFFIX_DEFINITIONS)
DEFAULT_SET_FILE_STEM = "set"
DEFAULT_EXPORT_FILE_STEM = "Set"

_FORBIDDEN_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_WHITESPACE_RE = re.compile(r"\s+")


def set_suffix_for_kind(kind: str) -> str:
    """Return the canonical CSV suffix for a learning-set kind.

    Args:
        kind: ``"words"`` or ``"definitions"``.

    Returns:
        ``"_words.csv"`` or ``"_definitions.csv"``.

    Raises:
        ValueError: If ``kind`` is not a supported set kind.
    """
    if kind == "words":
        return SET_SUFFIX_WORDS
    if kind == "definitions":
        return SET_SUFFIX_DEFINITIONS
    raise ValueError(f"Unsupported set kind: {kind!r}")


def capitalize_first(text: str | None) -> str:
    """Trim whitespace and uppercase only the first character.

    Unlike :meth:`str.capitalize`, subsequent characters keep their original
    casing so multi-word titles, acronyms (such as ``EN-PL``), and proper nouns
    stay intact. Applies no length limit so subtitles can be arbitrarily long.

    Args:
        text: Raw user input or filename-derived text.

    Returns:
        Normalized text with an uppercase leading character, or ``""`` when
        ``text`` is ``None`` or blank.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    return cleaned[0].upper() + cleaned[1:]


def strip_set_or_csv_suffix(file_name: str) -> tuple[str, bool]:
    """Strip a trailing ``_words.csv``, ``_definitions.csv``, or ``.csv`` suffix.

    Args:
        file_name: Basename or path to inspect.

    Returns:
        Tuple ``(stem, had_set_suffix)`` where ``had_set_suffix`` is ``True``
        when the name ended in ``_words.csv`` or ``_definitions.csv``.
    """
    basename = os.path.basename(str(file_name or ""))
    lower = basename.lower()
    for suffix in SET_SUFFIXES:
        if lower.endswith(suffix):
            return basename[: -len(suffix)], True
    if lower.endswith(".csv"):
        return basename[:-4], False
    return basename, False


def sanitize_file_name(file_name: str, kind: str) -> str:
    """Build a safe internal alphanumeric basename ending in ``_{kind}.csv``.

    Any existing ``_words.csv``, ``_definitions.csv``, or ``.csv`` suffix is
    removed before stripping non-alphanumeric characters. Falls back to
    :data:`DEFAULT_SET_FILE_STEM` when no alphanumeric characters remain.

    Args:
        file_name: Raw title, stem, or imported CSV filename.
        kind: ``"words"`` or ``"definitions"``.

    Returns:
        Internal set basename such as ``Animals_words.csv``.
    """
    suffix = set_suffix_for_kind(kind)
    stem, _ = strip_set_or_csv_suffix(file_name)
    cleaned = "".join(char for char in stem if char.isalnum())
    if not cleaned:
        cleaned = DEFAULT_SET_FILE_STEM
    return f"{cleaned}{suffix}"


def build_export_file_name(title: str | None, kind: str) -> str:
    """Build a readable, cross-platform export filename from the set title.

    Preserves spaces, letter casing, hyphens, and Unicode characters while
    replacing characters disallowed by common filesystems with spaces and
    collapsing repeated whitespace. Falls back to
    :data:`DEFAULT_EXPORT_FILE_STEM` when no usable characters remain.

    Args:
        title: Current display title of the set.
        kind: ``"words"`` or ``"definitions"``.

    Returns:
        Export filename such as ``Demo EN-PL_definitions.csv``.
    """
    suffix = set_suffix_for_kind(kind)
    raw = str(title or "")
    cleaned = _FORBIDDEN_FILENAME_CHARS_RE.sub(" ", raw)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip(" .")
    if not cleaned:
        cleaned = DEFAULT_EXPORT_FILE_STEM
    return f"{cleaned}{suffix}"


def title_from_file_name(
    file_name: str,
    *,
    allow_plain_csv: bool = False,
    fallback: str = "",
) -> str:
    """Derive a display title from a CSV basename.

    Strips ``_words.csv`` / ``_definitions.csv`` (and plain ``.csv`` when
    ``allow_plain_csv`` is ``True``), replaces underscores with spaces,
    collapses consecutive whitespace, and applies :func:`capitalize_first`.

    Args:
        file_name: Basename or path to derive a title from.
        allow_plain_csv: When ``True``, also accept plain ``.csv`` filenames
            without a set-kind suffix.
        fallback: Value returned when the filename does not match an accepted
            suffix or has an empty stem.

    Returns:
        Formatted display title or ``fallback``.
    """
    basename = os.path.basename(str(file_name or ""))
    stem, had_set_suffix = strip_set_or_csv_suffix(basename)
    if not had_set_suffix and (not allow_plain_csv or not basename.lower().endswith(".csv")):
        return fallback
    normalized = _WHITESPACE_RE.sub(" ", stem.replace("_", " ")).strip()
    if not normalized:
        return fallback
    return capitalize_first(normalized)
