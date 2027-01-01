"""Guardrail tests preventing Flet 1.x high-frequency event auto-update freezes."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import flet as ft

from learning_app.ui.layout_host import suppress_event_auto_update

SRC_DIR = Path(__file__).resolve().parent.parent / "src" / "learning_app"
_SUPPRESS_CALL_NAMES = frozenset({"suppress_event_auto_update", "mark_update_called"})


def _calls_auto_update_suppression(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Name) and func.id in _SUPPRESS_CALL_NAMES:
                return True
            if isinstance(func, ast.Attribute) and func.attr in _SUPPRESS_CALL_NAMES:
                return True
    return False


def _find_on_scroll_bindings(tree: ast.Module) -> list[tuple[int, ast.expr, ast.ClassDef | None]]:
    """Return ``(lineno, handler_expr, enclosing_class)`` for every ``on_scroll=...`` binding."""
    bindings: list[tuple[int, ast.expr, ast.ClassDef | None]] = []

    def _visit(node: ast.AST, current_class: ast.ClassDef | None) -> None:
        next_class = node if isinstance(node, ast.ClassDef) else current_class
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "on_scroll" and not (
                    isinstance(kw.value, ast.Constant) and kw.value.value is None
                ):
                    bindings.append((kw.value.lineno, kw.value, next_class))
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Attribute)
                    and target.attr == "on_scroll"
                    and not (isinstance(node.value, ast.Constant) and node.value.value is None)
                ):
                    bindings.append((node.value.lineno, node.value, next_class))
        for child in ast.iter_child_nodes(node):
            _visit(child, next_class)

    _visit(tree, None)
    return bindings


def _resolve_handler_node(
    tree: ast.Module,
    handler_expr: ast.expr,
    enclosing_class: ast.ClassDef | None,
) -> ast.AST | None:
    if isinstance(handler_expr, ast.Lambda):
        return handler_expr
    if (
        isinstance(handler_expr, ast.Attribute)
        and isinstance(handler_expr.value, ast.Name)
        and handler_expr.value.id == "self"
        and enclosing_class is not None
    ):
        for item in enclosing_class.body:
            if (
                isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                and item.name == handler_expr.attr
            ):
                return item
    if isinstance(handler_expr, ast.Name):
        for item in ast.walk(tree):
            if (
                isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                and item.name == handler_expr.id
            ):
                return item
    return None


def test_suppress_event_auto_update_is_safe_outside_flet_session():
    # Calling outside a Flet session must not raise or flip global auto_update_enabled.
    assert ft.context.auto_update_enabled() is True
    suppress_event_auto_update()
    assert ft.context.auto_update_enabled() is True
    assert ft.context.was_update_called() is False


def test_suppress_event_auto_update_marks_update_called_inside_session():
    from flet.controls.context import _context_page

    ft.context.reset_auto_update()
    fake_page = SimpleNamespace(session=SimpleNamespace(components_mode=False))
    token = _context_page.set(fake_page)
    try:
        assert ft.context.was_update_called() is False
        suppress_event_auto_update()
        assert ft.context.was_update_called() is True
        assert ft.context.auto_update_enabled() is True
    finally:
        ft.context.reset_update_called()
        _context_page.reset(token)


def test_all_on_scroll_handlers_suppress_full_page_auto_update():
    """Every ``on_scroll`` handler in ``src/learning_app`` must suppress auto-update.

    Without ``suppress_event_auto_update()`` (or ``ft.context.mark_update_called()``),
    Flet 1.x runs a full-page ``page.update()`` diff after every no-op scroll event,
    which queues UI clicks and freezes the app during rapid scrolling.
    """
    violations: list[str] = []
    discovered = 0

    for py_file in sorted(SRC_DIR.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for lineno, handler_expr, enclosing_class in _find_on_scroll_bindings(tree):
            discovered += 1
            handler_node = _resolve_handler_node(tree, handler_expr, enclosing_class)
            rel = py_file.relative_to(SRC_DIR.parent.parent)
            if handler_node is None:
                violations.append(
                    f"{rel}:{lineno}: could not resolve on_scroll handler "
                    f"{ast.unparse(handler_expr)!r} to verify suppress_event_auto_update()"
                )
            elif not _calls_auto_update_suppression(handler_node):
                violations.append(
                    f"{rel}:{lineno}: on_scroll handler {ast.unparse(handler_expr)!r} "
                    "must call suppress_event_auto_update() to prevent full-page auto-update diffs"
                )

    assert discovered >= 1, "Expected at least one on_scroll handler in src/learning_app"
    assert not violations, "\n".join(violations)
