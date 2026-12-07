"""
Импорт списков адресов (TXT / CSV / вставка из буфера).

* Кодировки: UTF-8, UTF-8 BOM, UTF-16 (по BOM), иначе CP1251.
  Короткий CP1251-файл теоретически может оказаться валидным UTF-8;
  для этого случая UI должен показывать определённую кодировку.
* Пустые строки и строки, начинающиеся с «#» или «--», игнорируются.
* CSV: разделитель «,» или «;» определяется автоматически. Если в первой
  строке есть заголовок (host/address/ip/адрес/...), берётся эта колонка,
  иначе первая.
* Невалидные адреса НЕ отбрасываются: они остаются в списке как INVALID,
  чтобы пользователь видел их в таблице.
* Дедупликация (по умолчанию включена) сравнивает нормализованные адреса,
  то есть «Example.COM.» и «example.com» считаются дубликатами.
"""

from __future__ import annotations

import codecs
import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..core.errors import PingCheckerError
from ..core.models import Host
from ..core.validation import list_size_warning, parse_host

MAX_FILE_BYTES = 10 * 1024 * 1024
_HEADER_NAMES = frozenset({
    "host", "hostname", "address", "ip", "ip_address", "fqdn",
    "адрес", "узел", "хост",
})


class ImportFileError(PingCheckerError):
    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        super().__init__(f"{code}: {detail}" if detail else code)


@dataclass(frozen=True)
class ImportResult:
    hosts: tuple[Host, ...]
    encoding: str
    total_lines: int
    empty: int
    comments: int
    duplicates: int
    invalid: int

    @property
    def warn_large(self) -> bool:
        return list_size_warning(len(self.hosts))


def decode_bytes(data: bytes) -> tuple[str, str]:
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace"), "utf-16"
    try:
        text = data.decode("utf-8-sig")
        return text, ("utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1251", errors="replace"), "cp1251"


def detect_delimiter(lines: list[str]) -> str:
    commas = sum(ln.count(",") for ln in lines[:50])
    semis = sum(ln.count(";") for ln in lines[:50])
    return ";" if semis > commas else ","


def _csv_entries(lines: list[str]) -> tuple[list[str], int]:
    """Возвращает (значения, число пропущенных пустых ячеек)."""
    if not lines:
        return [], 0
    rows = list(csv.reader(lines, delimiter=detect_delimiter(lines)))
    col = 0
    first = [c.strip().lower() for c in rows[0]]
    for i, cell in enumerate(first):
        if cell in _HEADER_NAMES:
            col = i
            rows = rows[1:]
            break
    values: list[str] = []
    skipped = 0
    for row in rows:
        if col < len(row) and row[col].strip():
            values.append(row[col].strip())
        else:
            skipped += 1
    return values, skipped


def parse_text(text: str, *, fmt: str = "txt", dedup: bool = True,
               encoding: str = "text") -> ImportResult:
    if fmt not in ("txt", "csv"):
        raise ValueError("fmt must be 'txt' or 'csv'")

    lines = text.splitlines()
    empty = comments = 0
    content: list[str] = []
    for ln in lines:
        s = ln.strip().lstrip("\ufeff").strip()
        if not s:
            empty += 1
        elif s.startswith(("#", "--")):
            comments += 1
        else:
            content.append(s)

    if fmt == "csv":
        entries, skipped = _csv_entries(content)
        empty += skipped
    else:
        entries = content

    hosts: list[Host] = []
    seen: set = set()
    duplicates = invalid = 0
    for raw in entries:
        h = parse_host(raw)
        if not h.is_valid:
            invalid += 1
        elif dedup:
            if h.key in seen:
                duplicates += 1
                continue
            seen.add(h.key)
        hosts.append(h)

    return ImportResult(tuple(hosts), encoding, len(lines), empty, comments,
                        duplicates, invalid)


def parse_bytes(data: bytes, *, fmt: str = "txt", dedup: bool = True) -> ImportResult:
    text, enc = decode_bytes(data)
    return parse_text(text, fmt=fmt, dedup=dedup, encoding=enc)


def import_file(path: str | Path, *, dedup: bool = True,
                fmt: Optional[str] = None) -> ImportResult:
    p = Path(path)
    try:
        size = p.stat().st_size
        if size > MAX_FILE_BYTES:
            raise ImportFileError("file_too_large", f"{size} bytes")
        data = p.read_bytes()
    except OSError as e:
        raise ImportFileError("cannot_read", str(e)) from e
    if fmt is None:
        fmt = "csv" if p.suffix.lower() == ".csv" else "txt"
    return parse_bytes(data, fmt=fmt, dedup=dedup)