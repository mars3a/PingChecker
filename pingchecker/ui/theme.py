"""
Темы оформления: светлая, тёмная, системная.

Реализованы палитрой QPalette поверх стиля Fusion. QSS не используется:
палитра автоматически применяется ко всем виджетам, включая делегат
мини-графика, который берёт цвет текста из палитры.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

LIGHT = "light"
DARK = "dark"
SYSTEM = "system"
MODES = (LIGHT, DARK, SYSTEM)

_DISABLED = QColor(127, 127, 127)

# Кэш системной схемы: палитра меняется нами же, поэтому определяем один раз.
_system_scheme: Optional[str] = None


def detected_scheme() -> str:
    """Схема ОС: dark/light. Кэшируется при первом вызове."""
    global _system_scheme
    hints = QGuiApplication.styleHints()
    try:
        scheme = hints.colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return DARK
        if scheme == Qt.ColorScheme.Light:
            return LIGHT
    except Exception:
        pass
    if _system_scheme is None:
        app = QApplication.instance()
        if app is not None:
            window = app.palette().color(QPalette.ColorRole.Window)
            _system_scheme = DARK if window.lightness() < 128 else LIGHT
        else:
            _system_scheme = LIGHT
    return _system_scheme


def _dark_palette() -> QPalette:
    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor(53, 53, 53))
    p.setColor(QPalette.ColorRole.WindowText, QColor(220, 220, 220))
    p.setColor(QPalette.ColorRole.Base, QColor(35, 35, 35))
    p.setColor(QPalette.ColorRole.AlternateBase, QColor(45, 45, 45))
    p.setColor(QPalette.ColorRole.ToolTipBase, QColor(53, 53, 53))
    p.setColor(QPalette.ColorRole.ToolTipText, QColor(220, 220, 220))
    p.setColor(QPalette.ColorRole.Text, QColor(220, 220, 220))
    p.setColor(QPalette.ColorRole.Button, QColor(53, 53, 53))
    p.setColor(QPalette.ColorRole.ButtonText, QColor(220, 220, 220))
    p.setColor(QPalette.ColorRole.BrightText, QColor(255, 100, 100))
    p.setColor(QPalette.ColorRole.Link, QColor(90, 160, 240))
    p.setColor(QPalette.ColorRole.Highlight, QColor(45, 110, 180))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor(150, 150, 150))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                 QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, _DISABLED)
    return p


def apply_theme(app: Optional[QApplication], mode: str) -> str:
    """Применяет тему. Возвращает фактическую схему: light или dark."""
    if app is None:
        return LIGHT
    if mode == DARK:
        resolved = DARK
    elif mode == LIGHT:
        resolved = LIGHT
    else:
        resolved = detected_scheme()

    app.setStyle("Fusion")
    if resolved == DARK:
        app.setPalette(_dark_palette())
    else:
        app.setPalette(app.style().standardPalette())
    return resolved