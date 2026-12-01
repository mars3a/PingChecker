from PySide6.QtGui import QPalette

from pingchecker.ui import theme


def test_dark_and_light(qapp):
    assert theme.apply_theme(qapp, "dark") == "dark"
    assert qapp.palette().color(QPalette.ColorRole.Window).lightness() < 128
    assert theme.apply_theme(qapp, "light") == "light"
    assert qapp.palette().color(QPalette.ColorRole.Window).lightness() > 128


def test_system_mode_uses_cached_scheme(qapp, monkeypatch):
    monkeypatch.setattr(theme, "_system_scheme", "dark")
    assert theme.apply_theme(qapp, "system") == "dark"
    monkeypatch.setattr(theme, "_system_scheme", "light")
    assert theme.apply_theme(qapp, "system") == "light"


def test_unknown_mode_falls_back_to_system(qapp, monkeypatch):
    monkeypatch.setattr(theme, "_system_scheme", "light")
    assert theme.apply_theme(qapp, "bogus") == "light"