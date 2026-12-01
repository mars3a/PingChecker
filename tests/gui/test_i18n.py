import pytest

from pingchecker.ui import i18n


@pytest.fixture(autouse=True)
def _reset_language():
    i18n.set_language("ru")
    yield
    i18n.set_language("ru")


def test_all_keys_have_both_languages():
    bad = [k for k, v in i18n._STRINGS.items()
           if len(v) != 2 or not all(v)]
    assert bad == []


def test_switch_language(qapp):
    assert i18n.tr("btn.start") == "Старт"
    assert i18n.set_language("en") is True
    assert i18n.tr("btn.start") == "Start"
    assert i18n.set_language("en") is False      # без изменений
    assert i18n.set_language("xx") is False      # неизвестный язык


def test_unknown_key_returns_key(qapp):
    assert i18n.tr("no.such.key") == "no.such.key"


def test_format_arguments(qapp):
    text = i18n.tr("count.of", shown=3, total=10)
    assert "3" in text and "10" in text


def test_signal_emitted_once(qapp):
    seen = []
    cb = seen.append
    i18n.signals.language_changed.connect(cb)
    try:
        i18n.set_language("en")
        i18n.set_language("en")
    finally:
        i18n.signals.language_changed.disconnect(cb)
    assert seen == ["en"]