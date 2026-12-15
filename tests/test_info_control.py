"""Theme-specific algorithm graph selection on the Info screen."""

import struct
from pathlib import Path

import flet as ft
import pytest

from learning_app.ui.app_theme import AppTheme
from learning_app.ui.screens.info_control import InfoControl

ASSETS_DIR = Path(__file__).resolve().parents[1] / "src" / "assets"


@pytest.fixture
def restore_theme_mode():
    theme_mode = AppTheme.theme_mode
    yield
    AppTheme.theme_mode = theme_mode


def test_info_control_selects_dark_and_light_graph_assets(restore_theme_mode):
    AppTheme.theme_mode = ft.ThemeMode.DARK
    dark_info = InfoControl()
    dark_md = dark_info.content.controls[0].value
    assert "![Learning Algorithm](graph_dark.png)" in dark_md
    assert "graph_light.png" not in dark_md

    AppTheme.theme_mode = ft.ThemeMode.LIGHT
    light_info = InfoControl()
    light_md = light_info.content.controls[0].value
    assert "![Learning Algorithm](graph_light.png)" in light_md
    assert "graph_dark.png" not in light_md


@pytest.mark.parametrize("filename", ["graph_light.png", "graph_dark.png"])
def test_theme_graph_assets_are_rgba_pngs(filename):
    data = (ASSETS_DIR / filename).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    # IHDR chunk starts at byte 8 (length, type, width, height, bit_depth, color_type)
    assert data[12:16] == b"IHDR"
    width, height, _bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
    assert width > 0 and height > 0
    assert color_type == 6  # Truecolor with alpha (RGBA)
