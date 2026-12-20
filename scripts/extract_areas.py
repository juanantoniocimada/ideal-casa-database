"""Extrae la superficie (m²) de los textos de los inmuebles y la guarda en
built_area_m2 / plot_area_m2 sin modificar ningún texto original."""
from __future__ import annotations

import argparse
import html
import json
import re
import sqlite3
from pathlib import Path

AREA_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+|\d+)[\s\u00a0]*(?:m²|m2)", re.IGNORECASE)
TAG_RE = re.compile(r"<[^>]+>")

DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "ideal-casa.sqlite"


def extract_sqm(text):
    """Devuelve los m² como int si el texto contiene un único valor distinto; si no, None."""
    if not text:
        return None
    clean = TAG_RE.sub(" ", html.unescape(str(text)))
    values = {int(m.group(1).replace(".", "")) for m in AREA_RE.finditer(clean)}
    values.discard(0)
    if len(values) != 1:
        return None
    return values.pop()


def target_field(property_type):
    """Los terrenos guardan superficie de parcela; el resto, construida."""
    return "plot_area_m2" if property_type == "terreno" else "built_area_m2"


def populate_areas(conn):
    """Rellena built_area_m2 / plot_area_m2 desde los textos. No hace commit.

    Fuente principal: short_description_original (título visible). Respaldo:
    description_original, solo si el título no aporta un valor inequívoco.
    Nunca modifica los textos originales. Devuelve el informe de extracción.
    """
    rows = conn.execute(
        "SELECT id, property_type, short_description_original, description_original "
        "FROM properties ORDER BY id"
    ).fetchall()
    report = {"total": len(rows), "built_area_m2": 0, "plot_area_m2": 0, "not_extracted": []}
    for pid, ptype, short, desc in rows:
        value = extract_sqm(short)
        source = "short_description_original"
        if value is None:
            value = extract_sqm(desc)
            source = "description_original"
        if value is None:
            report["not_extracted"].append({
                "id": pid,
                "source": source,
                "reason": "sin superficie inequívoca en el título ni en la descripción",
            })
            continue
        field = target_field(ptype)
        conn.execute(f"UPDATE properties SET {field} = ? WHERE id = ?", (value, pid))
        report[field] += 1
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DB)
    parser.add_argument("--report", type=Path, default=None, help="escribir el informe JSON en esta ruta")
    args = parser.parse_args()
    conn = sqlite3.connect(args.database)
    try:
        report = populate_areas(conn)
        conn.commit()
    finally:
        conn.close()
    if args.report:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
