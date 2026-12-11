"""Minimal streaming reader for multi-row INSERT statements in a MySQL dump."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

_INSERT_PREFIX = re.compile(r"INSERT INTO `(?P<table>[^`]+)`(?: \([^\n]*?\))? VALUES\s*", re.IGNORECASE)


def _statement_end(text: str, start: int) -> int:
    quoted = False
    escaped = False
    i = start
    while i < len(text):
        ch = text[i]
        if quoted:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 1
                else:
                    quoted = False
        elif ch == "'":
            quoted = True
        elif ch == ";":
            return i
        i += 1
    raise ValueError("INSERT sin terminador ;")


def _decode_string(raw: str) -> str:
    out: list[str] = []
    i = 0
    escapes = {"0": "\0", "b": "\b", "n": "\n", "r": "\r", "t": "\t", "Z": "\x1a"}
    while i < len(raw):
        if raw[i] == "\\" and i + 1 < len(raw):
            i += 1
            out.append(escapes.get(raw[i], raw[i]))
        else:
            out.append(raw[i])
        i += 1
    return "".join(out)


def _values(statement: str) -> Iterator[list[object]]:
    i = statement.upper().find("VALUES") + len("VALUES")
    n = len(statement)
    while i < n:
        while i < n and (statement[i].isspace() or statement[i] == ","):
            i += 1
        if i >= n or statement[i] != "(":
            return
        i += 1
        row: list[object] = []
        while True:
            while i < n and statement[i].isspace():
                i += 1
            if i >= n:
                raise ValueError("Tupla INSERT incompleta")
            if statement[i] == "'":
                i += 1
                buf: list[str] = []
                while i < n:
                    ch = statement[i]
                    if ch == "\\" and i + 1 < n:
                        buf.extend((ch, statement[i + 1]))
                        i += 2
                    elif ch == "'":
                        if i + 1 < n and statement[i + 1] == "'":
                            buf.extend(("'", "'"))
                            i += 2
                        else:
                            i += 1
                            break
                    else:
                        buf.append(ch)
                        i += 1
                row.append(_decode_string("".join(buf)))
            else:
                start = i
                while i < n and statement[i] not in ",)":
                    i += 1
                token = statement[start:i].strip()
                if token.upper() == "NULL":
                    row.append(None)
                else:
                    try:
                        row.append(int(token) if re.fullmatch(r"[-+]?\d+", token) else float(token))
                    except ValueError:
                        row.append(token)
            while i < n and statement[i].isspace():
                i += 1
            if i >= n:
                raise ValueError("Tupla INSERT sin cierre")
            if statement[i] == ",":
                i += 1
                continue
            if statement[i] == ")":
                i += 1
                yield row
                break
            raise ValueError(f"Separador inesperado en tupla: {statement[i]!r}")


def read_table(path: Path, table: str) -> list[tuple[list[str], list[object]]]:
    """Return (column names, row) pairs for all INSERTs of a table."""
    text = path.read_text(encoding="utf-8", errors="replace")
    marker = f"INSERT INTO `{table}`"
    offset = 0
    result: list[tuple[list[str], list[object]]] = []
    while True:
        start = text.find(marker, offset)
        if start < 0:
            break
        prefix = _INSERT_PREFIX.match(text, start)
        if not prefix:
            offset = start + len(marker)
            continue
        columns_text = text[start:prefix.end()]
        col_match = re.search(r"\((.*?)\)\s*VALUES\s*$", columns_text, re.S | re.I)
        if not col_match:
            raise ValueError(f"No se pudieron leer columnas de {table}")
        columns = re.findall(r"`([^`]+)`", col_match.group(1))
        end = _statement_end(text, prefix.end())
        for row in _values(text[start:end + 1]):
            if len(row) != len(columns):
                raise ValueError(f"{table}: {len(columns)} columnas pero {len(row)} valores")
            result.append((columns, row))
        offset = end + 1
    return result


def dict_rows(path: Path, table: str) -> list[dict[str, object]]:
    parsed = read_table(path, table)
    return [dict(zip(cols, row)) for cols, row in parsed]
