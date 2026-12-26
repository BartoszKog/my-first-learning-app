"""Page-level keyboard shortcut dispatch.

Flet exposes a single ``page.on_keyboard_event`` handler. This module owns that
handler for the app lifetime:

- **Ctrl+B** (or Meta+B): topmost registered back action when a screen has
  pushed one (e.g. edit-set unsaved-changes confirm); otherwise navigational
  back via ``go_back`` (same as system back / in-app Back — closes in-place
  search first when open).
- **Ctrl+Shift+Enter** (or Meta+Shift+Enter): topmost registered close-typo
  override action (**Count as correct**) while a learn session is mounted.
- **Ctrl+Enter** (or Meta+Enter): topmost learn-screen primary action, when
  a screen has pushed one while mounted.
- **Ctrl+S** (or Meta+S): topmost registered action — Save on the edit-set
  screen, or speak on a definitions learn session while that screen is mounted.
- **Ctrl+Z** (or Meta+Z, without Shift): topmost registered undo action while
  a review session is mounted.
"""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from learning_app.ui.routable_screen import control_in_active_view

ShortcutAction = Callable[[ft.KeyboardEvent], None]
_ShortcutEntry = tuple[ShortcutAction, ft.Control | None]

_ENTER_KEYS = frozenset({"Enter", "Return", "Numpad Enter"})
_B_KEYS = frozenset({"B", "b"})
_S_KEYS = frozenset({"S", "s"})
_Z_KEYS = frozenset({"Z", "z"})

_ctrl_b_actions: list[_ShortcutEntry] = []
_ctrl_enter_actions: list[_ShortcutEntry] = []
_ctrl_shift_enter_actions: list[_ShortcutEntry] = []
_ctrl_s_actions: list[_ShortcutEntry] = []
_ctrl_z_actions: list[_ShortcutEntry] = []
_key_actions: list[_ShortcutEntry] = []
_bound_page: ft.Page | None = None


def _is_ctrl_or_meta_shortcut(
    e: ft.KeyboardEvent,
    keys: frozenset[str],
    *,
    require_shift: bool | None = None,
) -> bool:
    """Match Ctrl/Meta + key, ignoring AltGr (Ctrl+Alt on Windows)."""
    key = (getattr(e, "key", None) or "").strip()
    if key not in keys:
        return False
    if getattr(e, "alt", False):
        return False
    shift = bool(getattr(e, "shift", False))
    if require_shift is True and not shift:
        return False
    if require_shift is False and shift:
        return False
    return bool(getattr(e, "ctrl", False) or getattr(e, "meta", False))


def is_ctrl_enter(e: ft.KeyboardEvent) -> bool:
    """Return True when the event is Control (or Meta) + Enter without Shift."""
    return _is_ctrl_or_meta_shortcut(e, _ENTER_KEYS, require_shift=False)


def is_ctrl_shift_enter(e: ft.KeyboardEvent) -> bool:
    """Return True when the event is Control (or Meta) + Shift + Enter."""
    return _is_ctrl_or_meta_shortcut(e, _ENTER_KEYS, require_shift=True)


def is_ctrl_b(e: ft.KeyboardEvent) -> bool:
    """Return True when the event is Control (or Meta) + B."""
    return _is_ctrl_or_meta_shortcut(e, _B_KEYS)


def is_ctrl_s(e: ft.KeyboardEvent) -> bool:
    """Return True when the event is Control (or Meta) + S."""
    return _is_ctrl_or_meta_shortcut(e, _S_KEYS)


def is_ctrl_z(e: ft.KeyboardEvent) -> bool:
    """Return True when the event is Control (or Meta) + Z without Shift."""
    return _is_ctrl_or_meta_shortcut(e, _Z_KEYS, require_shift=False)


def _topmost_active_action(
    stack: list[_ShortcutEntry],
    page: ft.Page | None,
) -> ShortcutAction | None:
    """Return the topmost action whose owner (if any) is in the active view."""
    for action, owner in reversed(stack):
        if owner is None or control_in_active_view(owner, page):
            return action
    return None


def _pop_action(stack: list[_ShortcutEntry], action: ShortcutAction) -> None:
    """Remove the first entry matching ``action`` from ``stack``."""
    for idx, (entry_action, _) in enumerate(stack):
        if entry_action == action:
            stack.pop(idx)
            break


def _dispatch(e: ft.KeyboardEvent) -> None:
    page = getattr(e, "page", None) or _bound_page
    if is_ctrl_b(e):
        action = _topmost_active_action(_ctrl_b_actions, page)
        if action is not None:
            action(e)
            return
        if page is not None:
            from learning_app.ui.navigation import go_back

            go_back(page)
        return
    if is_ctrl_shift_enter(e):
        action = _topmost_active_action(_ctrl_shift_enter_actions, page)
        if action is not None:
            action(e)
        return
    if is_ctrl_enter(e):
        action = _topmost_active_action(_ctrl_enter_actions, page)
        if action is not None:
            action(e)
            return
    if is_ctrl_s(e):
        action = _topmost_active_action(_ctrl_s_actions, page)
        if action is not None:
            action(e)
            return
    if is_ctrl_z(e):
        action = _topmost_active_action(_ctrl_z_actions, page)
        if action is not None:
            action(e)
            return
    action = _topmost_active_action(_key_actions, page)
    if action is not None:
        action(e)


def install_keyboard_shortcuts(page: ft.Page) -> None:
    """Install the app-wide keyboard shortcut handler on ``page``."""
    global _bound_page
    _bound_page = page
    page.on_keyboard_event = _dispatch


def _ensure_handler(page: ft.Page) -> None:
    global _bound_page
    if page.on_keyboard_event is not _dispatch:
        install_keyboard_shortcuts(page)
    else:
        _bound_page = page


def push_ctrl_b_action(
    page: ft.Page | None,
    action: ShortcutAction,
    *,
    owner: ft.Control | None = None,
) -> None:
    """Register ``action`` as the active Ctrl+B handler (screen-specific back)."""
    if page is None:
        return
    _ensure_handler(page)
    _ctrl_b_actions.append((action, owner))


def pop_ctrl_b_action(page: ft.Page | None, action: ShortcutAction) -> None:
    """Remove a previously pushed Ctrl+B ``action``."""
    _pop_action(_ctrl_b_actions, action)
    if page is not None:
        _ensure_handler(page)


def push_ctrl_enter_action(
    page: ft.Page | None,
    action: ShortcutAction,
    *,
    owner: ft.Control | None = None,
) -> None:
    """Register ``action`` as the active Ctrl+Enter handler for ``page``."""
    if page is None:
        return
    _ensure_handler(page)
    _ctrl_enter_actions.append((action, owner))


def pop_ctrl_enter_action(page: ft.Page | None, action: ShortcutAction) -> None:
    """Remove a previously pushed Ctrl+Enter ``action``."""
    _pop_action(_ctrl_enter_actions, action)
    if page is not None:
        _ensure_handler(page)


def push_ctrl_shift_enter_action(
    page: ft.Page | None,
    action: ShortcutAction,
    *,
    owner: ft.Control | None = None,
) -> None:
    """Register ``action`` as the active Ctrl+Shift+Enter handler for ``page``."""
    if page is None:
        return
    _ensure_handler(page)
    _ctrl_shift_enter_actions.append((action, owner))


def pop_ctrl_shift_enter_action(page: ft.Page | None, action: ShortcutAction) -> None:
    """Remove a previously pushed Ctrl+Shift+Enter ``action``."""
    _pop_action(_ctrl_shift_enter_actions, action)
    if page is not None:
        _ensure_handler(page)


def push_ctrl_s_action(
    page: ft.Page | None,
    action: ShortcutAction,
    *,
    owner: ft.Control | None = None,
) -> None:
    """Register ``action`` as the active Ctrl+S handler (save or speak)."""
    if page is None:
        return
    _ensure_handler(page)
    _ctrl_s_actions.append((action, owner))


def pop_ctrl_s_action(page: ft.Page | None, action: ShortcutAction) -> None:
    """Remove a previously pushed Ctrl+S ``action``."""
    _pop_action(_ctrl_s_actions, action)
    if page is not None:
        _ensure_handler(page)


def push_ctrl_z_action(
    page: ft.Page | None,
    action: ShortcutAction,
    *,
    owner: ft.Control | None = None,
) -> None:
    """Register ``action`` as the active Ctrl+Z handler (undo)."""
    if page is None:
        return
    _ensure_handler(page)
    _ctrl_z_actions.append((action, owner))


def pop_ctrl_z_action(page: ft.Page | None, action: ShortcutAction) -> None:
    """Remove a previously pushed Ctrl+Z ``action``."""
    _pop_action(_ctrl_z_actions, action)
    if page is not None:
        _ensure_handler(page)


def push_key_action(
    page: ft.Page | None,
    action: ShortcutAction,
    *,
    owner: ft.Control | None = None,
) -> None:
    """Register a topmost fallback keyboard handler for screen-local shortcuts."""
    if page is None:
        return
    _ensure_handler(page)
    _key_actions.append((action, owner))


def pop_key_action(page: ft.Page | None, action: ShortcutAction) -> None:
    """Remove a previously pushed fallback keyboard handler."""
    _pop_action(_key_actions, action)
    if page is not None:
        _ensure_handler(page)


def reset_ctrl_enter_actions_for_tests() -> None:
    """Clear shortcut state between unit tests."""
    global _bound_page
    if _bound_page is not None and _bound_page.on_keyboard_event is _dispatch:
        _bound_page.on_keyboard_event = None
    _ctrl_b_actions.clear()
    _ctrl_enter_actions.clear()
    _ctrl_shift_enter_actions.clear()
    _ctrl_s_actions.clear()
    _ctrl_z_actions.clear()
    _key_actions.clear()
    _bound_page = None
