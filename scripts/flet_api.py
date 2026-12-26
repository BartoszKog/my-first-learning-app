"""CLI wrapper around the installed `flet-mcp` database (with `flet` fallback).

Provides the same anti-hallucination lookups as the `flet-mcp` MCP server in
environments where a stdio MCP server is unavailable (such as cloud sandboxes).

Examples:
    uv run python scripts/flet_api.py api Button
    uv run python scripts/flet_api.py api Text --query overflow
    uv run python scripts/flet_api.py controls --query slider
    uv run python scripts/flet_api.py icon settings --family material
    uv run python scripts/flet_api.py enum Icons --query ARROW --limit 10
    uv run python scripts/flet_api.py enum TextOverflow --has ELLIPSIS
    uv run python scripts/flet_api.py cli run
"""

from __future__ import annotations

import argparse
import enum
import importlib.resources
import inspect
import json
import sys
from typing import Any


def _load_flet_mcp_stores():
    try:
        from flet_mcp.api_store import ApiStore, render_text
        from flet_mcp.icons_store import IconStore
    except ImportError:
        return None, None, None
    return ApiStore, IconStore, render_text


def _build_icon_store(api_store: Any, icon_store_cls: Any) -> Any:
    meta: dict[str, Any] = {}
    try:
        ref = importlib.resources.files("flet_mcp").joinpath("data/icons.json")
        meta = json.loads(ref.read_text(encoding="utf-8")).get("material", {})
    except (FileNotFoundError, json.JSONDecodeError, ModuleNotFoundError):
        pass
    return icon_store_cls(
        material=api_store.enum_member_names("Icons"),
        cupertino=api_store.enum_member_names("CupertinoIcons"),
        material_meta=meta,
    )


def _fallback_api(name: str, member: str | None, query: str | None) -> int:
    import flet as ft

    obj: Any = ft
    for part in name.split("."):
        obj = getattr(obj, part, None)
        if obj is None:
            print(json.dumps({"error": f"'{name}' not found in installed flet"}, indent=2))
            return 1

    print("# Fallback introspection (install `flet-mcp` for full metadata & icon synonyms)")
    if isinstance(obj, type) and issubclass(obj, enum.Enum):
        names = [m.name for m in obj]
        if member:
            exists = member in names
            print(json.dumps({"enum": name, "member": member, "exists": exists}, indent=2))
            return 0 if exists else 1
        if query:
            q = query.lower()
            names = [m for m in names if q in m.lower()]
        print(f"{name} (enum) — {len(names)} matching members:")
        for item in names[:50]:
            print(f"  {item}")
        if len(names) > 50:
            print(f"  ... ({len(names) - 50} more; narrow with --query)")
        return 0

    if not query and not member:
        try:
            sig = str(inspect.signature(obj))
        except (TypeError, ValueError):
            sig = ""
        print(f"{name}{sig}")
    else:
        print(name)
    doc = inspect.getdoc(obj)
    if doc:
        print(f"  {doc.splitlines()[0]}")

    if member:
        attr = getattr(obj, member, None)
        if attr is None:
            print(json.dumps({"error": f"Member '{member}' not found on '{name}'"}, indent=2))
            return 1
        print(f"\nmember: {member}")
        try:
            print(f"signature: {inspect.signature(attr)}")
        except (TypeError, ValueError):
            pass
        member_doc = inspect.getdoc(attr)
        if member_doc:
            print(member_doc)
        return 0

    if isinstance(obj, type):
        annotations: dict[str, Any] = {}
        for cls in reversed(obj.__mro__):
            annotations.update(getattr(cls, "__annotations__", {}))
        members = sorted(annotations.keys())
        if query:
            q = query.lower()
            members = [m for m in members if q in m.lower()]
        if members:
            print("annotations:")
            for m in members:
                print(f"  {m}: {annotations[m]}")
    return 0


def _fallback_enum(name: str, query: str | None, has_member: str | None, limit: int) -> int:
    import flet as ft

    obj = getattr(ft, name, None)
    if obj is None or not (isinstance(obj, type) and issubclass(obj, enum.Enum)):
        print(json.dumps({"error": f"Enum '{name}' not found in installed flet"}, indent=2))
        return 1

    members = [m.name for m in obj]
    if has_member:
        exists = has_member in members
        print(json.dumps({"enum": name, "member": has_member, "exists": exists}, indent=2))
        return 0 if exists else 1
    if query:
        q = query.lower()
        matches = [m for m in members if q in m.lower()][:limit]
        print(json.dumps({"enum": name, "matches": matches}, indent=2))
        return 0
    print(json.dumps({"enum": name, "count": len(members), "members": members[:limit]}, indent=2))
    return 0


def _cmd_api(args: argparse.Namespace) -> int:
    api_store_cls, _, render_text = _load_flet_mcp_stores()
    if api_store_cls is None:
        return _fallback_api(args.name, args.member, args.query)

    store = api_store_cls()
    result = store.get(args.name, member=args.member, query=args.query)
    if result is None:
        print(json.dumps({"error": f"'{args.name}' not found"}, indent=2))
        return 1
    if "error" in result or args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 1 if "error" in result else 0
    print(render_text(result))
    return 0


def _cmd_controls(args: argparse.Namespace) -> int:
    api_store_cls, _, _ = _load_flet_mcp_stores()
    if api_store_cls is None:
        import flet as ft

        names = [n for n in dir(ft) if n[:1].isupper()]
        if args.query:
            q = args.query.lower()
            names = [n for n in names if q in n.lower()]
        print(json.dumps(names[: args.limit], indent=2))
        return 0

    store = api_store_cls()
    # Limit after filtering: the store would otherwise cut the list before the search.
    items = store.list_controls(category=args.category, kind=args.kind, limit=sys.maxsize)
    if args.query:
        q = args.query.lower()
        by_name = [item for item in items if q in item["name"].lower()]
        by_summary = [
            item
            for item in items
            if item not in by_name and q in " ".join(item["summary"].split()).lower()
        ]
        items = by_name + by_summary
    print(json.dumps(items[: args.limit], indent=2, ensure_ascii=False))
    return 0


def _cmd_icon(args: argparse.Namespace) -> int:
    api_store_cls, icon_store_cls, _ = _load_flet_mcp_stores()
    if api_store_cls is None or icon_store_cls is None:
        enum_name = "CupertinoIcons" if args.family == "cupertino" else "Icons"
        return _fallback_enum(enum_name, args.query, None, args.limit)

    api_store = api_store_cls()
    icon_store = _build_icon_store(api_store, icon_store_cls)
    result = {"icons": icon_store.find(args.query, family=args.family, limit=args.limit)}
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def _cmd_enum(args: argparse.Namespace) -> int:
    api_store_cls, _, _ = _load_flet_mcp_stores()
    if api_store_cls is None:
        return _fallback_enum(args.name, args.query, args.has, args.limit)

    store = api_store_cls()
    if args.has:
        exists = store.enum_has_member(args.name, args.has)
        print(
            json.dumps(
                {"enum": args.name, "member": args.has, "exists": exists},
                indent=2,
            )
        )
        return 0 if exists else 1
    if args.query:
        matches = store.search_enum_members(args.name, args.query, limit=args.limit)
        print(json.dumps({"enum": args.name, "matches": matches}, indent=2))
        return 0
    result = store.get_enum(args.name)
    if result is None:
        print(json.dumps({"error": f"Enum '{args.name}' not found"}, indent=2))
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def _cmd_cli(args: argparse.Namespace) -> int:
    api_store_cls, _, _ = _load_flet_mcp_stores()
    if api_store_cls is None:
        print(
            json.dumps(
                {
                    "error": "flet-mcp is not installed in this environment; "
                    "run `uv run flet --help` or install `flet-mcp`."
                },
                indent=2,
            )
        )
        return 1

    store = api_store_cls()
    result = store.get_cli_help(args.command)
    if args.command is None:
        print(json.dumps({"commands": result}, indent=2, ensure_ascii=False))
        return 0
    if result is None:
        print(json.dumps({"error": f"Unknown command: {args.command}"}, indent=2))
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Inspect installed Flet API, controls, enums, icons, and CLI flags."
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_api = sub.add_parser("api", help="Inspect a Flet control, service, dataclass, event, or enum.")
    p_api.add_argument("name", help="Symbol name (e.g. Button, Text, ButtonStyle, Icons).")
    p_api.add_argument("--member", help="Exact own (not inherited) member name for full docstring and type.")
    p_api.add_argument("--query", help="Filter own and inherited members by case-insensitive substring.")
    p_api.add_argument("--json", action="store_true", help="Output raw JSON instead of compact text.")
    p_api.set_defaults(func=_cmd_api)

    p_controls = sub.add_parser("controls", help="List available Flet controls and services.")
    p_controls.add_argument("--category", help="Optional category; most controls have none, so prefer --query.")
    p_controls.add_argument("--kind", choices=["control", "service"], help="Filter by control/service.")
    p_controls.add_argument("--query", help="Search names and summaries by substring.")
    p_controls.add_argument("--limit", type=int, default=50, help="Max results (default: 50).")
    p_controls.set_defaults(func=_cmd_controls)

    p_icon = sub.add_parser("icon", help="Search Material/Cupertino icons by keyword or synonym.")
    p_icon.add_argument("query", help="Keyword or concept (e.g. 'back arrow', 'settings').")
    p_icon.add_argument("--family", choices=["material", "cupertino"], help="Icon family filter.")
    p_icon.add_argument("--limit", type=int, default=10, help="Max results (default: 10).")
    p_icon.set_defaults(func=_cmd_icon)

    p_enum = sub.add_parser("enum", help="Inspect or search a Flet enum.")
    p_enum.add_argument("name", help="Enum name (e.g. Icons, TextAlign, TextOverflow).")
    p_enum.add_argument("--query", help="Search enum members by substring.")
    p_enum.add_argument("--has", help="Check whether an exact member exists.")
    p_enum.add_argument("--limit", type=int, default=15, help="Max search results (default: 15).")
    p_enum.set_defaults(func=_cmd_enum)

    p_cli = sub.add_parser("cli", help="Inspect Flet CLI subcommands and flags.")
    p_cli.add_argument("command", nargs="?", help="Optional subcommand (e.g. run, build, mcp).")
    p_cli.set_defaults(func=_cmd_cli)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
