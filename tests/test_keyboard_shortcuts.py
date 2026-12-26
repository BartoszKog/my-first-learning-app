"""Tests for app keyboard shortcut dispatch."""

from types import SimpleNamespace
from unittest.mock import patch

from learning_app.ui.keyboard_shortcuts import (
    install_keyboard_shortcuts,
    is_ctrl_b,
    is_ctrl_enter,
    is_ctrl_s,
    is_ctrl_shift_enter,
    is_ctrl_z,
    pop_ctrl_b_action,
    pop_ctrl_enter_action,
    pop_ctrl_s_action,
    pop_ctrl_shift_enter_action,
    pop_ctrl_z_action,
    push_ctrl_b_action,
    push_ctrl_enter_action,
    push_ctrl_s_action,
    push_ctrl_shift_enter_action,
    push_ctrl_z_action,
    reset_ctrl_enter_actions_for_tests,
)


def _event(*, key="Enter", ctrl=False, meta=False, shift=False, alt=False, page=None):
    return SimpleNamespace(
        key=key,
        ctrl=ctrl,
        meta=meta,
        shift=shift,
        alt=alt,
        page=page,
    )


def _fake_page():
    return SimpleNamespace(on_keyboard_event=None)


def test_is_ctrl_enter_accepts_ctrl_or_meta_enter():
    assert is_ctrl_enter(_event(ctrl=True))
    assert is_ctrl_enter(_event(meta=True, key="Return"))
    assert is_ctrl_enter(_event(ctrl=True, key="Numpad Enter"))
    assert not is_ctrl_enter(_event(ctrl=True, shift=True))
    assert not is_ctrl_enter(_event(ctrl=True, key="A"))
    assert not is_ctrl_enter(_event(key="Enter"))
    assert not is_ctrl_enter(_event(ctrl=True, alt=True))


def test_is_ctrl_shift_enter_accepts_ctrl_or_meta_shift_enter():
    assert is_ctrl_shift_enter(_event(ctrl=True, shift=True))
    assert is_ctrl_shift_enter(_event(meta=True, shift=True, key="Return"))
    assert is_ctrl_shift_enter(_event(ctrl=True, shift=True, key="Numpad Enter"))
    assert not is_ctrl_shift_enter(_event(ctrl=True))
    assert not is_ctrl_shift_enter(_event(shift=True))
    assert not is_ctrl_shift_enter(_event(ctrl=True, shift=True, alt=True))


def test_ctrl_shift_enter_dispatches_separately_from_ctrl_enter():
    reset_ctrl_enter_actions_for_tests()
    page = _fake_page()
    calls = []
    def enter_action(e):
        calls.append("enter")

    def shift_action(e):
        calls.append("shift_enter")

    push_ctrl_enter_action(page, enter_action)
    push_ctrl_shift_enter_action(page, shift_action)

    page.on_keyboard_event(_event(ctrl=True, key="Enter"))
    page.on_keyboard_event(_event(ctrl=True, shift=True, key="Enter"))
    assert calls == ["enter", "shift_enter"]

    pop_ctrl_shift_enter_action(page, shift_action)
    page.on_keyboard_event(_event(ctrl=True, shift=True, key="Enter"))
    # With no shift handler registered, Ctrl+Shift+Enter does not fall through to Ctrl+Enter.
    assert calls == ["enter", "shift_enter"]

    pop_ctrl_enter_action(page, enter_action)
    reset_ctrl_enter_actions_for_tests()


def test_is_ctrl_b_accepts_variants():
    assert is_ctrl_b(_event(ctrl=True, key="B"))
    assert is_ctrl_b(_event(meta=True, key="b"))
    assert not is_ctrl_b(_event(key="B"))
    assert not is_ctrl_b(_event(ctrl=True, key="A"))
    assert not is_ctrl_b(_event(ctrl=True, alt=True, key="B"))


def test_push_pop_dispatches_topmost_action():
    reset_ctrl_enter_actions_for_tests()
    page = _fake_page()
    calls = []

    def first(e):
        calls.append("first")

    def second(e):
        calls.append("second")

    push_ctrl_enter_action(page, first)
    push_ctrl_enter_action(page, second)
    page.on_keyboard_event(_event(ctrl=True, key="Enter"))
    assert calls == ["second"]

    pop_ctrl_enter_action(page, second)
    page.on_keyboard_event(_event(ctrl=True, key="Enter"))
    assert calls == ["second", "first"]

    pop_ctrl_enter_action(page, first)
    # Handler stays installed app-wide; Ctrl+Enter with empty stack is a no-op.
    assert page.on_keyboard_event is not None
    page.on_keyboard_event(_event(ctrl=True, key="Enter"))
    assert calls == ["second", "first"]
    reset_ctrl_enter_actions_for_tests()


def test_non_ctrl_enter_does_not_fire_action():
    reset_ctrl_enter_actions_for_tests()
    page = _fake_page()
    calls = []

    def action(e):
        calls.append("hit")

    push_ctrl_enter_action(page, action)
    page.on_keyboard_event(_event(key="Enter"))
    page.on_keyboard_event(_event(ctrl=True, key="A"))
    assert calls == []

    pop_ctrl_enter_action(page, action)
    reset_ctrl_enter_actions_for_tests()


def test_ctrl_b_calls_go_back():
    reset_ctrl_enter_actions_for_tests()
    page = _fake_page()
    install_keyboard_shortcuts(page)

    with patch("learning_app.ui.navigation.go_back") as go_back:
        page.on_keyboard_event(_event(ctrl=True, key="B", page=page))
        go_back.assert_called_once_with(page)

        go_back.reset_mock()
        page.on_keyboard_event(_event(ctrl=True, key="Enter", page=page))
        go_back.assert_not_called()

    reset_ctrl_enter_actions_for_tests()


def test_ctrl_b_dispatches_registered_action_instead_of_go_back():
    reset_ctrl_enter_actions_for_tests()
    page = _fake_page()
    calls = []

    def back(e):
        calls.append("back")

    push_ctrl_b_action(page, back)
    with patch("learning_app.ui.navigation.go_back") as go_back:
        page.on_keyboard_event(_event(ctrl=True, key="B", page=page))
        go_back.assert_not_called()
        assert calls == ["back"]

        go_back.reset_mock()
        pop_ctrl_b_action(page, back)
        page.on_keyboard_event(_event(ctrl=True, key="B", page=page))
        go_back.assert_called_once_with(page)

    reset_ctrl_enter_actions_for_tests()


def test_ctrl_b_takes_priority_over_ctrl_enter_action():
    reset_ctrl_enter_actions_for_tests()
    page = _fake_page()
    calls = []
    push_ctrl_enter_action(page, lambda e: calls.append("enter"))

    with patch("learning_app.ui.navigation.go_back") as go_back:
        page.on_keyboard_event(_event(ctrl=True, key="B", page=page))
        go_back.assert_called_once_with(page)
        assert calls == []

    reset_ctrl_enter_actions_for_tests()


def test_is_ctrl_s_accepts_ctrl_or_meta():
    assert is_ctrl_s(_event(ctrl=True, key="S"))
    assert is_ctrl_s(_event(meta=True, key="s"))
    assert not is_ctrl_s(_event(key="S"))
    assert not is_ctrl_s(_event(ctrl=True, key="A"))
    # AltGr+S (Polish ś) reports as Ctrl+Alt+S on Windows — must not save/speak.
    assert not is_ctrl_s(_event(ctrl=True, alt=True, key="S"))
    assert not is_ctrl_s(_event(ctrl=True, alt=True, key="s"))


def test_altgr_s_does_not_dispatch_ctrl_s_action():
    reset_ctrl_enter_actions_for_tests()
    page = _fake_page()
    calls = []

    def save(e):
        calls.append("save")

    push_ctrl_s_action(page, save)
    page.on_keyboard_event(_event(ctrl=True, alt=True, key="S"))
    assert calls == []
    page.on_keyboard_event(_event(ctrl=True, key="S"))
    assert calls == ["save"]
    pop_ctrl_s_action(page, save)
    reset_ctrl_enter_actions_for_tests()


def test_ctrl_s_dispatches_topmost_action():
    reset_ctrl_enter_actions_for_tests()
    page = _fake_page()
    calls = []

    def speak(e):
        calls.append("speak")

    push_ctrl_s_action(page, speak)
    page.on_keyboard_event(_event(ctrl=True, key="S"))
    assert calls == ["speak"]
    pop_ctrl_s_action(page, speak)
    page.on_keyboard_event(_event(ctrl=True, key="S"))
    assert calls == ["speak"]
    reset_ctrl_enter_actions_for_tests()


def test_is_ctrl_z_accepts_ctrl_or_meta_and_ignores_altgr():
    assert is_ctrl_z(_event(ctrl=True, key="Z"))
    assert is_ctrl_z(_event(meta=True, key="z"))
    assert not is_ctrl_z(_event(key="Z"))
    assert not is_ctrl_z(_event(ctrl=True, key="A"))
    # Ctrl+Shift+Z / Meta+Shift+Z (Redo) must not trigger Undo.
    assert not is_ctrl_z(_event(ctrl=True, shift=True, key="Z"))
    assert not is_ctrl_z(_event(meta=True, shift=True, key="z"))
    # AltGr+Z (Polish ż) reports as Ctrl+Alt+Z on Windows — must not trigger Undo.
    assert not is_ctrl_z(_event(ctrl=True, alt=True, key="Z"))
    assert not is_ctrl_z(_event(ctrl=True, alt=True, key="z"))


def test_ctrl_z_dispatches_topmost_action():
    reset_ctrl_enter_actions_for_tests()
    page = _fake_page()
    calls = []

    def undo(e):
        calls.append("undo")

    push_ctrl_z_action(page, undo)
    page.on_keyboard_event(_event(ctrl=True, alt=True, key="Z"))
    page.on_keyboard_event(_event(ctrl=True, shift=True, key="Z"))
    assert calls == []
    page.on_keyboard_event(_event(ctrl=True, key="Z"))
    assert calls == ["undo"]
    pop_ctrl_z_action(page, undo)
    page.on_keyboard_event(_event(ctrl=True, key="Z"))
    assert calls == ["undo"]
    reset_ctrl_enter_actions_for_tests()


def test_owner_scoped_shortcuts_skip_handlers_in_background_views():
    import flet as ft

    from learning_app.ui.keyboard_shortcuts import pop_key_action, push_key_action

    reset_ctrl_enter_actions_for_tests()
    bottom_control = ft.Column()
    top_control = ft.Column()
    bottom_view = ft.View(route="/review/session", controls=[bottom_control])
    top_view = ft.View(route="/review/cards", controls=[top_control])
    page = SimpleNamespace(on_keyboard_event=None, views=[bottom_view, top_view])

    calls: list[str] = []

    def bg_undo(_e):
        calls.append("bg_undo")

    def bg_key(_e):
        calls.append("bg_key")

    push_ctrl_z_action(page, bg_undo, owner=bottom_control)
    push_key_action(page, bg_key, owner=bottom_control)

    # Hidden underneath top_view -> neither handler should fire.
    page.on_keyboard_event(_event(ctrl=True, key="Z", page=page))
    page.on_keyboard_event(_event(key=" ", page=page))
    assert calls == []

    # Pop top_view so bottom_view is active again -> handlers resume firing.
    page.views.pop()
    page.on_keyboard_event(_event(ctrl=True, key="Z", page=page))
    page.on_keyboard_event(_event(key=" ", page=page))
    assert calls == ["bg_undo", "bg_key"]

    pop_ctrl_z_action(page, bg_undo)
    pop_key_action(page, bg_key)
    reset_ctrl_enter_actions_for_tests()


def test_word_field_is_awaiting_input():
    from learning_app.ui.components.controls import WordField

    field = WordField(label="Verb", read_only=False)
    field.value = ""
    assert field.is_awaiting_input() is True

    field.value = "go"
    assert field.is_awaiting_input() is False

    field.value = ""
    field.read_only = True
    assert field.is_awaiting_input() is False

    field.read_only = False
    field.disabled = True
    assert field.is_awaiting_input() is False
