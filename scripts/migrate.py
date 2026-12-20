#!/usr/bin/env python3
"""Reproducible, source-read-only PrestaShop catalog migration to SQLite."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unicodedata
from collections import defaultdict
from pathlib import Path

from dump_reader import dict_rows
from extract_areas import populate_areas

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DUMP = ROOT / "ideal-casa-database-source/chicoind_ideal.sql"
DEFAULT_DB = ROOT / "ideal-casa-database/data/ideal-casa.sqlite"
DEFAULT_MEDIA = ROOT / "ideal-casa-source"
DEFAULT_DISCREPANCIES = ROOT / "architecture-inception/aidlc/spaces/default/intents/001-migracion-datos-inmobiliarios/discrepancias.md"


def norm(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").casefold())
    return "".join(c for c in text if not unicodedata.combining(c))


def image_path(image_id: int) -> str:
    digits = str(image_id)
    return "img/p/" + "/".join(digits) + f"/{digits}.jpg"


def feature_key(name: str) -> str | None:
    n = norm(name)
    if "dormitorio" in n:
        return "bedrooms"
    if "bano" in n:
        return "bathrooms"
    if "ascensor" in n:
        return "elevator"
    if "piscina" in n:
        return "pool"
    return None


def number_or_none(value: object):
    if value is None:
        return None
    text = str(value).strip().replace(",", ".")
    if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", text):
        return float(text) if "." in text else int(text)
    return None


def operation_hints(value: str) -> set[str]:
    n = norm(value)
    result = set()
    if re.search(r"\b(vender|venta|comprar|compra)\b|(?:^|[- ])(?:vender|venta|comprar|compra)(?:$|[- ])", n):
        result.add("venta")
    if re.search(r"\b(alquilar|alquiler|arrendar|arrendamiento)\b|(?:^|[- ])(?:alquilar|alquiler)(?:$|[- ])", n):
        result.add("alquiler")
    return result


TYPE_NAMES = {
    "plaza de garaje": "plaza de garaje", "casa rural": "casa rural",
    "apartamento": "apartamento", "habitacion": "habitación", "duplex": "dúplex",
    "atico": "ático", "chalet": "chalet", "garaje": "garaje", "oficina": "oficina",
    "terreno": "terreno", "solar": "solar", "camping": "camping", "loft": "loft",
    "piso": "piso", "casa": "casa", "local": "local", "nave": "nave", "finca": "finca",
}
TYPE_KEYS = sorted(TYPE_NAMES, key=len, reverse=True)


def type_hints(value: str) -> set[str]:
    n = norm(value)
    for key in TYPE_KEYS:
        if re.search(rf"(?<!\w){re.escape(key)}(?!\w)", n):
            return {TYPE_NAMES[key]}
    return set()


def locality_hints(value: str, known_localities: list[str]) -> set[str]:
    n = norm(value)
    return {loc for loc in known_localities if re.search(rf"(?<!\w){re.escape(norm(loc))}(?!\w)", n)}


def parse_issue_report(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    issues = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 8 or not cells[0].isdigit() or not cells[1].isdigit():
            continue
        issues.append({
            "order": cells[0], "source_key": cells[1], "reference": cells[2], "field": cells[3],
            "source_value": cells[4], "related_value": cells[5], "classification": cells[6], "instruction": cells[7],
        })
    return issues


def nonempty_table_count(connection: sqlite3.Connection) -> list[str]:
    tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    populated = []
    for table in tables:
        escaped = table.replace('"', '""')
        count = connection.execute(f'SELECT COUNT(*) FROM "{escaped}"').fetchone()[0]
        if count:
            populated.append(f"{table}={count}")
    return populated


def insert_issue(conn, property_id, issue_type, source_table, source_key, source_value, related_value, details, status="preservada"):
    conn.execute("""INSERT INTO migration_issues
      (property_id, issue_type, source_table, source_key, source_value, related_value, details, status)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
      (property_id, issue_type, source_table, str(source_key), source_value, related_value, details, status))


def migrate(dump: Path, database: Path, media_root: Path, discrepancy_path: Path, replace_destination: bool=False):
    if not dump.is_file():
        raise FileNotFoundError(f"No existe el dump: {dump}")
    existing_counts = []
    if database.exists() and database.stat().st_size:
        check = sqlite3.connect(database)
        try:
            existing_counts = nonempty_table_count(check)
        finally:
            check.close()
        if existing_counts and not replace_destination:
            raise RuntimeError("Destino contiene datos; no se sobrescribe. Revisa y pasa --replace-destination para guardar copia y reconstruir: " + ", ".join(existing_counts))

    products = dict_rows(dump, "ps_product")
    product_langs = {int(r['id_product']): r for r in dict_rows(dump, "ps_product_lang") if r['id_shop'] == 1 and r['id_lang'] == 1}
    product_shops = {int(r['id_product']): r for r in dict_rows(dump, "ps_product_shop") if r['id_shop'] == 1}
    categories = {int(r['id_category']): r for r in dict_rows(dump, "ps_category")}
    category_langs = {int(r['id_category']): r for r in dict_rows(dump, "ps_category_lang") if r['id_shop'] == 1 and r['id_lang'] == 1}
    category_products = dict_rows(dump, "ps_category_product")
    feature_products = dict_rows(dump, "ps_feature_product")
    feature_names = {int(r['id_feature']): str(r['name'] or '') for r in dict_rows(dump, "ps_feature_lang") if r['id_lang'] == 1}
    feature_values = {int(r['id_feature_value']): str(r['value'] or '') for r in dict_rows(dump, "ps_feature_value_lang") if r['id_lang'] == 1}
    images = dict_rows(dump, "ps_image")

    product_ids = sorted(int(r['id_product']) for r in products)
    category_ids = sorted(categories)
    pmap = {old: new for new, old in enumerate(product_ids, 1)}
    cmap = {old: new for new, old in enumerate(category_ids, 1)}
    linked_images = sorted((r for r in images if int(r['id_product']) in pmap), key=lambda r: int(r['id_image']))
    imap = {int(r['id_image']): new for new, r in enumerate(linked_images, 1)}
    category_links = defaultdict(list)
    for row in category_products:
        category_links[int(row['id_product'])].append(int(row['id_category']))
    features_by_product = defaultdict(list)
    for row in feature_products:
        features_by_product[int(row['id_product'])].append(row)

    approved_operation_ids={int(item['source_key']) for item in parse_issue_report(discrepancy_path) if norm(item['field'])=='operacion'}
    # Category and title/slug rules use only explicit source phrases. Ambiguity produces NULL.
    known_localities = [str(category_langs[c]['name']).split(' en ', 1)[1] for c in category_langs
                        if ' en ' in str(category_langs[c]['name'])]
    known_localities = list(dict.fromkeys(known_localities))
    link_sources = {}
    for pid, cids in category_links.items():
        expanded = set()
        for cid in cids:
            current = cid
            seen = set()
            while current in categories and current not in seen and current not in (0, 1, 2):
                seen.add(current)
                expanded.add(current)
                current = int(categories[current]['id_parent'] or 0)
        link_sources[pid] = [str(category_langs.get(cid, {}).get('name') or '') for cid in sorted(expanded)]

    database.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix="ideal-casa-migration-", suffix=".sqlite", dir=database.parent)
    import os
    os.close(fd)
    temp_db = Path(temp_name)
    try:
        conn = sqlite3.connect(temp_db)
        conn.execute("PRAGMA foreign_keys=ON")
        schema = (Path(__file__).resolve().parents[1] / "schema.sql").read_text(encoding="utf-8")
        conn.executescript(schema)
        conn.execute("BEGIN IMMEDIATE")

        for old in category_ids:
            row = categories[old]
            parent_old = int(row['id_parent'] or 0)
            lang = category_langs.get(old, {})
            conn.execute("INSERT INTO categories(id,parent_id,name_original,slug_original) VALUES (?,?,?,?)",
                         (cmap[old], cmap.get(parent_old), str(lang.get('name') or f"[categoría {old} sin traducción]"), lang.get('link_rewrite')))
            conn.execute("INSERT INTO migration_source_map VALUES ('ps_category',?,?,?)".replace("?,?,?,?", "?,?,?,?"),
                         (str(old), 'categories', cmap[old]))

        for old in product_ids:
            source = next(r for r in products if int(r['id_product']) == old)
            lang = product_langs.get(old, {})
            shop = product_shops.get(old, source)
            texts = [str(lang.get('name') or ''), str(lang.get('link_rewrite') or '')]
            cats = link_sources.get(old, [])
            evidences = texts + cats
            ops = set().union(*(operation_hints(v) for v in evidences))
            types = set().union(*(type_hints(v) for v in evidences))
            localities = set().union(*(locality_hints(v, known_localities) for v in evidences))
            operation = next(iter(ops)) if len(ops) == 1 else None
            property_type = next(iter(types)) if len(types) == 1 else None
            locality = next(iter(localities)) if len(localities) == 1 else None
            price = shop.get('price')
            try:
                price = float(price) if price is not None else None
            except (TypeError, ValueError):
                price = None
            conn.execute("""INSERT INTO properties
              (id,source_reference,title_original,short_description_original,description_original,slug_original,property_type,operation,locality,price_source,active_source)
              VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
              (pmap[old], source.get('reference'), str(lang.get('name') or f"[producto {old} sin nombre]"),
               lang.get('description_short'), lang.get('description'), lang.get('link_rewrite'), property_type, operation,
               locality, price, int(shop.get('active', source.get('active') or 0))))
            conn.execute("INSERT INTO migration_source_map VALUES ('ps_product',?,'properties',?)", (str(old), pmap[old]))
            if len(ops) > 1 and old not in approved_operation_ids:
                insert_issue(conn,pmap[old],"discrepancia_operacion","ps_product",f"{old}:operation", " | ".join(sorted(ops)), None,
                             "Categoría y título/slug aportan operaciones distintas; se conservan ambos textos y operation queda NULL.")
            if len(types) > 1:
                insert_issue(conn,pmap[old],"discrepancia_tipo","ps_product",f"{old}:property_type", " | ".join(sorted(types)), None,
                             "Las fuentes aportan tipos distintos; no se selecciona una normalización.")
            if len(localities) > 1:
                insert_issue(conn,pmap[old],"discrepancia_localidad","ps_product",f"{old}:locality", " | ".join(sorted(localities)), None,
                             "Las fuentes aportan localidades distintas; no se selecciona una normalización.")

        for row in category_products:
            old_p, old_c = int(row['id_product']), int(row['id_category'])
            if old_p in pmap and old_c in cmap:
                conn.execute("INSERT INTO property_categories(property_id,category_id) VALUES (?,?)", (pmap[old_p],cmap[old_c]))

        feature_id = 0
        for old_p in sorted(features_by_product):
            if old_p not in pmap:
                continue
            for row in sorted(features_by_product[old_p], key=lambda x:(int(x['id_feature']), int(x['id_feature_value']))):
                feature_id += 1
                name = feature_names.get(int(row['id_feature']), f"Característica {row['id_feature']}")
                value = feature_values.get(int(row['id_feature_value']), f"[valor {row['id_feature_value']} sin traducción]")
                conn.execute("""INSERT INTO property_features
                  (id,property_id,name_original,value_original,normalized_key,value_number,value_unit)
                  VALUES (?,?,?,?,?,?,NULL)""",
                  (feature_id,pmap[old_p],name,value,feature_key(name),number_or_none(value)))
                source_key=f"{old_p}:{int(row['id_feature'])}:{int(row['id_feature_value'])}"
                conn.execute("INSERT INTO migration_source_map VALUES ('ps_feature_product',?,'property_features',?)",(source_key,feature_id))

        for row in linked_images:
            old_image, old_product = int(row['id_image']), int(row['id_product'])
            route = image_path(old_image)
            conn.execute("INSERT INTO property_images(id,property_id,original_path,position,is_cover) VALUES (?,?,?,?,?)",
                         (imap[old_image],pmap[old_product],route,int(row['position']),int(row['cover'] or 0)))
            conn.execute("INSERT INTO migration_source_map VALUES ('ps_image',?,'property_images',?)", (str(old_image),imap[old_image]))

        # Keep the approved discrepancy cases in the database with their source values and instructions.
        known_issue_keys = set()
        for item in parse_issue_report(discrepancy_path):
            old_p = int(item['source_key'])
            property_id = pmap.get(old_p)
            kind = norm(item['classification']).replace(' ', '_')
            issue_key = f"{old_p}:{norm(item['field']).replace(' ', '_')}:{item['order']}"
            known_issue_keys.add((old_p, norm(item['field'])))
            insert_issue(conn, property_id, f"discrepancia_{kind}", "ps_product_lang/ps_feature_product/ps_category_product", issue_key,
                         item['source_value'], item['related_value'], f"Campo: {item['field']}. Ref. {item['reference']}. {item['instruction']}")

        # Orphaned source relations are retained as issue records, never assigned to another property.
        for old_p in sorted(set(int(r['id_product']) for r in category_products + feature_products) - set(pmap)):
            for row in category_products:
                if int(row['id_product']) == old_p:
                    insert_issue(conn,None,"relacion_huerfana","ps_category_product",f"{old_p}:category:{row['id_category']}",str(row['id_category']),None,
                                 "Asociación de categoría sin ps_product correspondiente; se conserva como incidencia sin inmueble destino.")
            for row in feature_products:
                if int(row['id_product']) == old_p:
                    insert_issue(conn,None,"relacion_huerfana","ps_feature_product",f"{old_p}:feature:{row['id_feature']}:{row['id_feature_value']}",str(row['id_feature']),str(row['id_feature_value']),
                                 "Asociación de característica sin ps_product correspondiente; se conserva como incidencia sin inmueble destino.")

        area_report = populate_areas(conn)

        # Intent 010 (confirmado por usuario 2026-12-20): destacados de portada según copy aportado.
        featured_source_refs = [
            '1391','13716','14230','13947','14299','14367','14330','14370','13648','14240','14379','13969','14393','165'
        ]
        for position, ref in enumerate(featured_source_refs, start=1):
            conn.execute(
                "UPDATE properties SET is_featured=1, featured_position=? WHERE source_reference=?",
                (position, ref),
            )
        home_featured_text = """Ideal Casa inmobiliaria Ronda es una empresa joven, emprendedora e innovadora que vio la luz en el año 2007. Con un equipo profesional experimentado en el sector y altamente cualificado desarrolló con sus respectivas funciones el impecable funcionamiento de una empresa dedicada a la venta y alquiler de inmuebles. Un equipo muy humano que además de amar su labor en la empresa saben localizar rápidamente las necesidades del cliente y así ahorrarle tiempo de ver inmuebles que se ajustan muy poco a su perfil.

La empresa nace en la ciudad Ronda aunque trabaja en varios municipios más, con la finalidad de ayudar a todos los clientes en la difícil y ardua tarea de comprar o alquilar un inmueble que satisfaga plenamente sus necesidades y expectativas.

Nuestro principal objetivo es que todas aquellas personas que opten por Ideal Casa se desentiendan por completo de los trámites burocráticos necesarios para comprar o alquilar un inmueble. Ideal Casa también durante la etapa de contratación sigue rigurosamente una serie de normas y filtros para evitar en un caso u otro que el inmueble esté libre de cargas o gravámenes, y así compre o alquile con garantías evitando cualquier desagradable sorpresa.

Otro de los objetivos fundamentales en nuestra empresa, es lograr la satisfacción de ambas partes protegiendo sus intereses personales y patrimoniales de forma honesta y profesional. Desde el inicio de contratación hasta el final, ambas partes podrán disponer de una impoluta claridad y transparencia que convierte a Ideal Casa en una inmobiliaria en Ronda donde depositar toda su confianza.

Nuestro departamento jurídico especializado se encargará de solventar cualquier conflicto que obstaculice la compra o alquiler del inmueble. Departamento que también se encarga de tramitar financiación e hipoteca con las mejores condiciones del mercado, así como trámites posteriores de notaría e inscripción en el registro de la propiedad. Este servicio jurídico ofrece asesoramiento gratuito y personalizado para resolver cualquier tipo de cuestión a todos nuestros clientes.

En nuestra empresa contamos con un amplio catálogo de inmuebles en los que podemos encontrar viviendas de cualquier tipo, locales para su negocio...etc. Nuestra enriquecida cartera de inmuebles es de calidad gracias al disciplinado y riguroso criterio de nuestros profesionales.

Una de las cosas que más ha unido a los socios, Alejando Rodríguez y Esther Fernández además de la lealtad y la ambición, es la convicción de que la mejor publicidad para su negocio es la que pueden proporcionar nuestros clientes refiriéndose a un producto de calidad incluyendo un trato cordial, profesional, honesto y sobretodo personalizado.

Por último apuntar que todo el esfuerzo de nuestro equipo de trabajo será máximo para alcanzar así la confianza de nuestros clientes y poder brindarles todo nuestro tiempo y dedicación para conseguir como siempre el mejor de los resultados."""
        conn.execute(
            "INSERT INTO site_content(key,value,updated_at) VALUES('home_featured_text',?,CURRENT_TIMESTAMP) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP",
            (home_featured_text,),
        )

        conn.commit()
        conn.execute("PRAGMA foreign_key_check")
        violations = conn.fetchall() if False else []
        fk_rows = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk_rows:
            raise RuntimeError(f"Violaciones FK antes de publicar: {fk_rows[:5]}")
        conn.execute("PRAGMA optimize")
        conn.close()

        # A safety copy is made before replacing the known-empty destination.
        if database.exists() and database.stat().st_size:
            stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = database.with_suffix(database.suffix + f".pre-migration-{stamp}.bak")
            shutil.copy2(database, backup)
        temp_db.replace(database)
    except Exception:
        try:
            conn.close()
        except Exception:
            pass
        temp_db.unlink(missing_ok=True)
        raise

    present = sum((media_root / image_path(int(row['id_image']))).is_file() for row in linked_images)
    all_source_image_ids={int(r['id_image']) for r in images}
    local_numeric_jpgs={int(p.stem) for p in (media_root/'img/p').rglob('*.jpg') if p.stem.isdigit()}
    counts = {
        "products_source": len(products), "products_migrated": len(pmap),
        "categories_source": len(categories), "category_links_source": len(category_products),
        "category_links_migrated": sum(int(r['id_product']) in pmap and int(r['id_category']) in cmap for r in category_products),
        "features_source": len(feature_products), "features_migrated": sum(int(r['id_product']) in pmap for r in feature_products),
        "images_source": len(images), "images_migrated": len(linked_images), "images_present_local": present,
        "images_missing_local": len(linked_images)-present,
        "numeric_jpgs_without_ps_image_relation": sorted(local_numeric_jpgs-all_source_image_ids),
        "products_without_images": len(pmap)-len({int(r['id_product']) for r in linked_images}),
        "approved_discrepancy_rows": len(parse_issue_report(discrepancy_path)), "migration_issue_rows": sqlite3.connect(database).execute("SELECT COUNT(*) FROM migration_issues").fetchone()[0], "orphan_product_ids": sorted(set(int(r['id_product']) for r in category_products + feature_products)-set(pmap)),
        "areas_built_filled": area_report["built_area_m2"], "areas_plot_filled": area_report["plot_area_m2"], "areas_not_extracted": len(area_report["not_extracted"]),
        "source_sha256": hashlib.sha256(dump.read_bytes()).hexdigest(),
        "destination": str(database), "source_read_only": True,
    }
    report_dir = database.parent.parent / "reports"
    report_dir.mkdir(exist_ok=True)
    (report_dir / "migration-report.json").write_text(json.dumps(counts,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(counts,ensure_ascii=False,indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dump", type=Path, default=DEFAULT_DUMP)
    parser.add_argument("--database", type=Path, default=DEFAULT_DB)
    parser.add_argument("--media-root", type=Path, default=DEFAULT_MEDIA)
    parser.add_argument("--discrepancies", type=Path, default=DEFAULT_DISCREPANCIES)
    parser.add_argument("--replace-destination", action="store_true", help="permitir reemplazar una base poblada tras guardar copia de seguridad")
    args = parser.parse_args()
    migrate(args.dump,args.database,args.media_root,args.discrepancies,args.replace_destination)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}",file=sys.stderr)
        raise
