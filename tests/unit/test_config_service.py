import json

import pytest

from pingchecker.application.config_service import AppConfig, ConfigService


def test_defaults(tmp_path):
    cs = ConfigService(tmp_path / "config.json")
    cfg = cs.config
    assert cfg.max_workers == 10
    assert cfg.language == "ru"
    assert cfg.icmp_count == 4


def test_save_and_reload(tmp_path):
    p = tmp_path / "config.json"
    cs = ConfigService(p)
    cs.config.max_workers = 15
    cs.config.language = "en"
    assert cs.save()
    cs2 = ConfigService(p)
    assert cs2.config.max_workers == 15
    assert cs2.config.language == "en"


def test_invalid_field_reset_to_default(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"max_workers": 999, "csv_delimiter": "X"}))
    cs = ConfigService(p)
    assert cs.config.max_workers == 10
    assert cs.config.csv_delimiter == ","


def test_non_finite_dns_timeout_resets_to_default(tmp_path):
    p = tmp_path / "config.json"
    p.write_text('{"dns_timeout_s": NaN}')

    cs = ConfigService(p)

    assert cs.config.dns_timeout_s == 5.0


def test_unknown_fields_ignored(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"unknown_key": "oops", "max_workers": 5}))
    cs = ConfigService(p)
    assert cs.config.max_workers == 5


def test_to_probe_params_valid(tmp_path):
    cs = ConfigService(tmp_path / "c.json")
    p = cs.config.to_probe_params()
    assert p.count == 4 and p.max_workers == 10


def test_to_probe_params_invalid_falls_back(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"icmp_count": 9999}))
    cs = ConfigService(p)
    params = cs.config.to_probe_params()
    assert params is not None     # упал на дефолт, не бросил исключение


def test_corrupt_file_uses_defaults(tmp_path):
    p = tmp_path / "config.json"
    p.write_bytes(b"not json at all {{{")
    cs = ConfigService(p)
    assert cs.config.max_workers == 10