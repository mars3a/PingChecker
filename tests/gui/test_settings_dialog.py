from pingchecker.application.config_service import AppConfig
from pingchecker.ui.settings_dialog import SettingsDialog


def test_reset_restores_defaults(qapp):
    cfg = AppConfig(max_workers=3, icmp_count=7, high_rtt_ms=55.0,
                    protocol="tcp", ip_family="ipv6", dedup_enabled=False)
    dlg = SettingsDialog(cfg)
    assert dlg.workers.value() == 3

    dlg.protocol.setCurrentIndex(dlg.protocol.findData("icmp"))
    dlg.workers.setValue(19)
    dlg.high_rtt.setValue(999.0)
    dlg._reset()

    defaults = AppConfig()
    assert dlg.workers.value() == defaults.max_workers
    assert dlg.count.value() == defaults.icmp_count
    assert dlg.high_rtt.value() == defaults.high_rtt_ms
    assert dlg.protocol.currentData() == defaults.protocol
    assert dlg.family.currentData() == defaults.ip_family

    dlg.apply_to(cfg)
    assert cfg.max_workers == defaults.max_workers
    assert cfg.protocol == "icmp"
    
def test_language_and_theme_fields(qapp):
    from pingchecker.application.config_service import AppConfig
    from pingchecker.ui.settings_dialog import SettingsDialog

    cfg = AppConfig(language="en", theme="dark")
    dlg = SettingsDialog(cfg)
    assert dlg.language.currentData() == "en"
    assert dlg.theme.currentData() == "dark"

    dlg._reset()
    assert dlg.language.currentData() == "ru"
    assert dlg.theme.currentData() == "system"