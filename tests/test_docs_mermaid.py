"""Guardrail tests keeping Mermaid diagrams in docs/ readable in MkDocs."""

from __future__ import annotations

import re
from pathlib import Path

DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"
MAX_HORIZONTAL_CHAIN = 5

_MERMAID_FENCE_RE = re.compile(
    r"^[ \t]*```mermaid[ \t]*\n(.*?)^[ \t]*```[ \t]*$",
    re.MULTILINE | re.DOTALL,
)
_HORIZONTAL_HEADER_RE = re.compile(r"^(?:flowchart|graph)\s+(LR|RL)\b", re.IGNORECASE)
_DIRECTIVE_RE = re.compile(
    r"^(?:subgraph|end|classDef|class|style|linkStyle|click|direction|accTitle|accDescr)\b",
    re.IGNORECASE,
)
_ARROW_RE = re.compile(
    r"""
    (?P<bidir><)?
    (?:
        --\s+[^;\n]+?\s+--+>
        | -\.\s+[^;\n]+?\s+\.-+>
        | ==\s+[^;\n]+?\s+==+>
        | (?:--+|-+\.-+|==+)(?:>|[xo])?(?:\|[^|\n]*\|)?
    )
    """,
    re.VERBOSE,
)
_NODE_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


def _iter_mermaid_blocks(markdown: str) -> list[tuple[int, str]]:
    """Return ``(start_line, block_body)`` tuples for all Mermaid fences."""
    blocks: list[tuple[int, str]] = []
    for match in _MERMAID_FENCE_RE.finditer(markdown):
        start_line = markdown.count("\n", 0, match.start()) + 1
        blocks.append((start_line, match.group(1)))
    return blocks


def _strip_node_labels(line: str) -> str:
    """Remove bracketed/quoted node labels attached to node IDs."""
    out: list[str] = []
    i = 0
    n = len(line)
    in_quotes = False
    open_to_close = {"[": "]", "(": ")", "{": "}"}

    while i < n:
        ch = line[i]
        if ch == '"':
            in_quotes = not in_quotes
            out.append(ch)
            i += 1
            continue

        if not in_quotes and ch in open_to_close and out and (
            out[-1].isalnum() or out[-1] in "_-"
        ):
            # Consume balanced label brackets attached directly to a node ID.
            stack = [open_to_close[ch]]
            i += 1
            label_quotes = False
            while i < n and stack:
                c = line[i]
                if c == '"' and (i == 0 or line[i - 1] != "\\"):
                    label_quotes = not label_quotes
                elif not label_quotes:
                    if c in open_to_close:
                        stack.append(open_to_close[c])
                    elif c == stack[-1]:
                        stack.pop()
                i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _strip_comment(line: str) -> str:
    """Strip Mermaid ``%%`` comments outside double-quoted strings."""
    in_quotes = False
    for idx in range(len(line) - 1):
        ch = line[idx]
        if ch == '"' and (idx == 0 or line[idx - 1] != "\\"):
            in_quotes = not in_quotes
        elif not in_quotes and line[idx : idx + 2] == "%%":
            return line[:idx]
    return line


def _extract_node_ids(segment: str) -> list[str]:
    """Extract Mermaid node IDs from one side of an edge (supporting ``&``)."""
    ids: list[str] = []
    for part in segment.split("&"):
        token = part.strip().split(":::", 1)[0].strip()
        if token and _NODE_ID_RE.match(token):
            ids.append(token)
    return ids


def _parse_horizontal_edges(block: str) -> dict[str, set[str]] | None:
    """Parse directed edges if ``block`` is an LR/RL flowchart, else None."""
    lines = [_strip_comment(raw).strip() for raw in block.splitlines()]
    non_empty = [line for line in lines if line]
    if not non_empty or not _HORIZONTAL_HEADER_RE.match(non_empty[0]):
        return None

    adjacency: dict[str, set[str]] = {}
    for line in non_empty[1:]:
        if _DIRECTIVE_RE.match(line):
            continue
        cleaned = _strip_node_labels(line)
        for stmt in cleaned.split(";"):
            stmt = stmt.strip()
            if not stmt or _DIRECTIVE_RE.match(stmt):
                continue
            matches = list(_ARROW_RE.finditer(stmt))
            if not matches:
                continue

            pos = 0
            segments: list[str] = []
            bidir_flags: list[bool] = []
            for m in matches:
                segments.append(stmt[pos : m.start()])
                bidir_flags.append(bool(m.group("bidir")))
                pos = m.end()
            segments.append(stmt[pos:])

            for idx, is_bidir in enumerate(bidir_flags):
                left_ids = _extract_node_ids(segments[idx])
                right_ids = _extract_node_ids(segments[idx + 1])
                for src in left_ids:
                    adjacency.setdefault(src, set()).update(right_ids)
                for dst in right_ids:
                    adjacency.setdefault(dst, set())
                    if is_bidir:
                        adjacency[dst].update(left_ids)

    return adjacency


def _find_chain_exceeding(
    adjacency: dict[str, set[str]],
    max_nodes: int,
) -> list[str] | None:
    """Return a simple directed path longer than ``max_nodes``, or None."""
    target_len = max_nodes + 1
    for start in sorted(adjacency):
        stack: list[tuple[str, list[str]]] = [(start, [start])]
        while stack:
            node, path = stack.pop()
            if len(path) >= target_len:
                return path
            for nxt in sorted(adjacency.get(node, ()), reverse=True):
                if nxt not in path:
                    stack.append((nxt, [*path, nxt]))
    return None


def test_docs_mermaid_lr_diagrams_stay_compact() -> None:
    """Ensure no docs/ LR/RL flowchart chains more than 5 nodes horizontally."""
    violations: list[str] = []

    for md_path in sorted(DOCS_DIR.rglob("*.md")):
        content = md_path.read_text(encoding="utf-8")
        for start_line, block in _iter_mermaid_blocks(content):
            adjacency = _parse_horizontal_edges(block)
            if adjacency is None:
                continue
            chain = _find_chain_exceeding(adjacency, MAX_HORIZONTAL_CHAIN)
            if chain is not None:
                rel = md_path.relative_to(DOCS_DIR.parent)
                violations.append(
                    f"{rel}:{start_line} has a horizontal LR/RL chain of "
                    f"{len(chain)}+ nodes ({' -> '.join(chain)}); "
                    f"max is {MAX_HORIZONTAL_CHAIN} — group steps to "
                    f"<= {MAX_HORIZONTAL_CHAIN} nodes or switch to `flowchart TD`."
                )

    assert not violations, "\n".join(violations)


def test_mermaid_parser_flags_long_lr_chain_and_allows_compact_or_td() -> None:
    """Verify the Mermaid horizontal-chain detector on synthetic examples."""
    long_lr = """
    flowchart LR
        A["step 1 --> ok"] --> B[step 2]
        B -->|yes| C[step 3] --> D[step 4]
        D --> E[step 5]
        E --> F[step 6]
    """
    edges = _parse_horizontal_edges(long_lr)
    assert edges is not None
    chain = _find_chain_exceeding(edges, MAX_HORIZONTAL_CHAIN)
    assert chain == ["A", "B", "C", "D", "E", "F"]

    five_node_cycle_lr = """
    flowchart LR
        A --> B
        B --> C
        C --> D
        D --> E
        E --> A
    """
    cycle_edges = _parse_horizontal_edges(five_node_cycle_lr)
    assert cycle_edges is not None
    assert _find_chain_exceeding(cycle_edges, MAX_HORIZONTAL_CHAIN) is None

    long_td = """
    flowchart TD
        A --> B --> C --> D --> E --> F --> G
    """
    assert _parse_horizontal_edges(long_td) is None
