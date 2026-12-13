#!/usr/bin/env python3
"""Apply the additive agency-profile schema migration (002) to the target SQLite.

Mismo patrón que apply_backend_migration.py: copia previa, guarda por
schema_migrations y transacción. Reaplicarla es un no-op («Ya aplicada»).
"""
from __future__ import annotations

import argparse
import datetime as dt
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "ideal-casa.sqlite"
MIGRATION = ROOT / "scripts" / "migrations" / "002_agency_profile.sql"
VERSION = "002_agency_profile"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()
    database = args.database.expanduser().resolve()
    if not database.is_file():
        parser.error(f"No existe la SQLite de destino: {database}")

    connection = sqlite3.connect(database)
    try:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "schema_migrations" not in tables:
            raise RuntimeError("Falta la tabla schema_migrations en la SQLite destino.")
        if connection.execute(
            "SELECT 1 FROM schema_migrations WHERE version=?", (VERSION,)
        ).fetchone():
            print(f"Ya aplicada: {VERSION}")
            return 0
        required = {"properties", "property_images"}
        if not required.issubset(tables):
            raise RuntimeError(f"Faltan tablas esperadas en la SQLite destino: {sorted(required - tables)}")

        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = database.with_name(f"{database.stem}.pre-{VERSION}-{stamp}{database.suffix}")
        with sqlite3.connect(backup) as backup_connection:
            connection.backup(backup_connection)
        print(f"Copia previa: {backup}")

        script = MIGRATION.read_text(encoding="utf-8")
        connection.executescript("BEGIN IMMEDIATE;\n" + script + "\nCOMMIT;")
        print(f"Aplicada: {VERSION} en {database}")
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
