import pytest

from pingchecker.application.importer import (
    ImportFileError, import_file, parse_bytes, parse_text,
)
from pingchecker.core.enums import HostKind


def values(r): return [h.value for h in r.hosts]


def test_txt_comments_empty_dedup():
    r = parse_text("# header\n\n8.8.8.8\n Example.COM. \nexample.com\n8.8.8.8\n")
    assert values(r) == ["8.8.8.8", "example.com"]
    assert (r.comments, r.empty, r.duplicates) == (1, 1, 2)


def test_dash_comments_after_whitespace_are_ignored():
    r = parse_text("  -- note\n1.1.1.1\n\t-- another note\n")
    assert values(r) == ["1.1.1.1"]
    assert r.comments == 2


def test_dash_comments_are_ignored_before_csv_parsing():
    r = parse_text("-- imported from inventory\nhost;note\n1.1.1.1;router\n",
                   fmt="csv")
    assert values(r) == ["1.1.1.1"]
    assert r.comments == 1


def test_dedup_can_be_disabled():
    r = parse_text("1.1.1.1\n1.1.1.1\n", dedup=False)
    assert len(r.hosts) == 2 and r.duplicates == 0


def test_invalid_kept_and_counted():
    r = parse_text("1.1.1.1\nnot valid\n256.1.1.1\n")
    assert r.invalid == 2 and len(r.hosts) == 3
    assert r.hosts[1].kind is HostKind.INVALID


@pytest.mark.parametrize("data,enc", [
    ("пример.рф\n".encode("utf-8"), "utf-8"),
    ("пример.рф\n".encode("utf-8-sig"), "utf-8-sig"),
    ("пример.рф\n".encode("cp1251"), "cp1251"),
    ("пример.рф\n".encode("utf-16"), "utf-16"),
])
def test_encodings(data, enc):
    r = parse_bytes(data)
    assert r.encoding == enc
    assert values(r) == ["xn--e1afmkfd.xn--p1ai"]


def test_csv_comma_and_semicolon():
    assert values(parse_text("1.1.1.1,name\n2.2.2.2,other\n", fmt="csv")) == ["1.1.1.1", "2.2.2.2"]
    assert values(parse_text("1.1.1.1;name\n2.2.2.2;other\n", fmt="csv")) == ["1.1.1.1", "2.2.2.2"]


def test_csv_header_column_detected():
    r = parse_text("name;address\nrouter;10.0.0.1\nnas;10.0.0.2\n", fmt="csv")
    assert values(r) == ["10.0.0.1", "10.0.0.2"]


def test_csv_empty_cells_skipped():
    r = parse_text("host\n1.1.1.1\n\n,x\n", fmt="csv")
    assert values(r) == ["1.1.1.1"] and r.empty >= 1


def test_large_list_warns_but_keeps_all():
    r = parse_text("\n".join(f"10.0.{i // 250}.{i % 250 + 1}" for i in range(1200)))
    assert len(r.hosts) == 1200 and r.warn_large


def test_file_import_and_errors(tmp_path):
    f = tmp_path / "list.csv"
    f.write_bytes("host\n1.1.1.1\n".encode("utf-8-sig"))
    assert values(import_file(f)) == ["1.1.1.1"]
    with pytest.raises(ImportFileError):
        import_file(tmp_path / "missing.txt")