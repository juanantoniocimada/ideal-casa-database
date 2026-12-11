#!/usr/bin/env python3
"""Compare migrated SQLite records and relationships with the read-only dump."""
from __future__ import annotations
import argparse, json, sqlite3, sys
from pathlib import Path
from dump_reader import dict_rows
from migrate import DEFAULT_DUMP, DEFAULT_DB, DEFAULT_MEDIA, DEFAULT_DISCREPANCIES, image_path, parse_issue_report, norm


def validate(dump: Path, database: Path, media_root: Path, discrepancy_path: Path):
    errors=[]; checks={}
    if not database.is_file(): raise FileNotFoundError(database)
    source_products=dict_rows(dump,'ps_product')
    source_lang={int(r['id_product']):r for r in dict_rows(dump,'ps_product_lang') if r['id_shop']==1 and r['id_lang']==1}
    source_shop={int(r['id_product']):r for r in dict_rows(dump,'ps_product_shop') if r['id_shop']==1}
    source_categories=dict_rows(dump,'ps_category')
    source_category_links=dict_rows(dump,'ps_category_product')
    source_features=dict_rows(dump,'ps_feature_product')
    source_feature_names={int(r['id_feature']):r['name'] for r in dict_rows(dump,'ps_feature_lang') if r['id_lang']==1}
    source_feature_values={int(r['id_feature_value']):r['value'] for r in dict_rows(dump,'ps_feature_value_lang') if r['id_lang']==1}
    source_images=dict_rows(dump,'ps_image')
    conn=sqlite3.connect(database); conn.row_factory=sqlite3.Row
    try:
        conn.execute('PRAGMA foreign_keys=ON')
        def count(table):return conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
        props=count('properties'); cats=count('categories'); links=count('property_categories'); feats=count('property_features'); imgs=count('property_images')
        checks['row_counts']={'properties':props,'categories':cats,'property_categories':links,'property_features':feats,'property_images':imgs}
        if props!=len(source_products): errors.append(f'products: origen {len(source_products)}, destino {props}')
        if cats!=len(source_categories): errors.append(f'categories: origen {len(source_categories)}, destino {cats}')
        expected_links=sum(int(r['id_product']) in {int(p['id_product']) for p in source_products} for r in source_category_links)
        if links!=expected_links: errors.append(f'category links: origen aplicable {expected_links}, destino {links}')
        expected_features=sum(int(r['id_product']) in {int(p['id_product']) for p in source_products} for r in source_features)
        if feats!=expected_features: errors.append(f'features: origen aplicable {expected_features}, destino {feats}')
        expected_images=[r for r in source_images if int(r['id_product']) in {int(p['id_product']) for p in source_products}]
        if imgs!=len(expected_images): errors.append(f'images: origen aplicable {len(expected_images)}, destino {imgs}')

        fk=conn.execute('PRAGMA foreign_key_check').fetchall()
        checks['foreign_key_violations']=len(fk)
        if fk: errors.append(f'foreign_key_check encontró {len(fk)} violaciones')
        product_map={int(r['source_key']):int(r['target_id']) for r in conn.execute("SELECT source_key,target_id FROM migration_source_map WHERE source_table='ps_product' AND target_table='properties'")}
        category_map={int(r['source_key']):int(r['target_id']) for r in conn.execute("SELECT source_key,target_id FROM migration_source_map WHERE source_table='ps_category' AND target_table='categories'")}
        image_map={int(r['source_key']):int(r['target_id']) for r in conn.execute("SELECT source_key,target_id FROM migration_source_map WHERE source_table='ps_image' AND target_table='property_images'")}
        feature_map={str(r['source_key']):int(r['target_id']) for r in conn.execute("SELECT source_key,target_id FROM migration_source_map WHERE source_table='ps_feature_product' AND target_table='property_features'")}
        if len(product_map)!=len(source_products): errors.append('mapa de IDs de producto incompleto')
        if len(category_map)!=len(source_categories): errors.append('mapa de IDs de categoría incompleto')
        if len(image_map)!=len(expected_images): errors.append('mapa de IDs de imagen incompleto')
        if len(feature_map)!=expected_features: errors.append('mapa de relaciones de característica incompleto')
        for table, mapping in [('properties',product_map),('categories',category_map),('property_images',image_map)]:
            valid_ids={int(r[0]) for r in conn.execute(f'SELECT id FROM {table}')}
            dangling=[old for old,new in mapping.items() if new not in valid_ids]
            if dangling: errors.append(f'mapa hacia {table} con destinos inexistentes: {dangling[:5]}')
        checks['source_mappings']={'products':len(product_map),'categories':len(category_map),'features':len(feature_map),'images':len(image_map)}

        products_by_id={int(r['id_product']):r for r in source_products}
        products_checked=0
        for old_id,new_id in product_map.items():
            src=products_by_id[old_id]; lang=source_lang.get(old_id,{}); shop=source_shop.get(old_id,src)
            row=conn.execute('SELECT * FROM properties WHERE id=?',(new_id,)).fetchone()
            if row is None:
                errors.append(f'producto fuente {old_id}: destino {new_id} no existe'); continue
            expected=(src.get('reference'),lang.get('name') or f'[producto {old_id} sin nombre]',lang.get('description_short'),lang.get('description'),lang.get('link_rewrite'),int(shop.get('active',src.get('active') or 0)))
            actual=(row['source_reference'],row['title_original'],row['short_description_original'],row['description_original'],row['slug_original'],row['active_source'])
            if expected!=actual: errors.append(f'producto fuente {old_id}: contenido original/status distinto')
            if shop.get('price') is not None and float(row['price_source'])!=float(shop['price']): errors.append(f'producto fuente {old_id}: precio distinto')
            products_checked+=1
        checks['product_content_checked']=products_checked

        expected_pairs={(product_map[int(r['id_product'])],category_map[int(r['id_category'])]) for r in source_category_links if int(r['id_product']) in product_map and int(r['id_category']) in category_map}
        actual_pairs={(int(r[0]),int(r[1])) for r in conn.execute('SELECT property_id,category_id FROM property_categories')}
        if expected_pairs!=actual_pairs: errors.append(f'asociaciones de categoría difieren (falta {len(expected_pairs-actual_pairs)}, extra {len(actual_pairs-expected_pairs)})')
        checks['category_associations_match']=expected_pairs==actual_pairs

        expected_feature_tuples=[]
        for r in source_features:
            oldp=int(r['id_product'])
            if oldp not in product_map: continue
            expected_feature_tuples.append((product_map[oldp],str(source_feature_names.get(int(r['id_feature']),f"Característica {r['id_feature']}")),str(source_feature_values.get(int(r['id_feature_value']),f"[valor {r['id_feature_value']} sin traducción]"))))
        actual_feature_tuples=[(int(r[0]),str(r[1]),str(r[2])) for r in conn.execute('SELECT property_id,name_original,value_original FROM property_features')]
        if sorted(expected_feature_tuples)!=sorted(actual_feature_tuples): errors.append('valores/nombres de características no coinciden con origen')
        expected_feature_keys={f"{int(r['id_product'])}:{int(r['id_feature'])}:{int(r['id_feature_value'])}" for r in source_features if int(r['id_product']) in product_map}
        if set(feature_map)!=expected_feature_keys: errors.append('claves fuente ps_feature_product distintas del origen')
        feature_target_ids={int(r[0]) for r in conn.execute('SELECT id FROM property_features')}
        if any(target not in feature_target_ids for target in feature_map.values()): errors.append('mapa de característica apunta a destino inexistente')
        checks['feature_values_match']=sorted(expected_feature_tuples)==sorted(actual_feature_tuples)

        expected_image_rows={int(r['id_image']):r for r in expected_images}
        missing_local=[]
        for old_image,new_image in image_map.items():
            src=expected_image_rows.get(old_image)
            row=conn.execute('SELECT property_id,original_path,position,is_cover FROM property_images WHERE id=?',(new_image,)).fetchone()
            if row is None: errors.append(f'imagen fuente {old_image}: destino inexistente'); continue
            want=(product_map[int(src['id_product'])],image_path(old_image),int(src['position']),int(src['cover'] or 0))
            actual=(int(row['property_id']),row['original_path'],int(row['position']),int(row['is_cover']))
            if want!=actual: errors.append(f'imagen fuente {old_image}: vínculo/ruta/orden/portada distinto')
            if not (media_root/image_path(old_image)).is_file(): missing_local.append(old_image)
        checks['images_missing_local_count']=len(missing_local)
        local_numeric_jpgs={int(p.stem) for p in (media_root/'img/p').rglob('*.jpg') if p.stem.isdigit()}
        source_image_ids={int(r['id_image']) for r in source_images}
        unassociated=sorted(local_numeric_jpgs-source_image_ids)
        checks['numeric_jpgs_without_ps_image_relation']={'count':len(unassociated),'ids':unassociated}
        checks['images_missing_local_ids']=missing_local
        checks['products_without_images']=props-len({int(r['id_product']) for r in expected_images})

        zero_source=sum(float(r.get('price') or 0)==0 for r in source_shop.values())
        zero_target=conn.execute('SELECT COUNT(*) FROM properties WHERE price_source=0').fetchone()[0]
        checks['zero_prices']={'source':zero_source,'destination':zero_target}
        if zero_source!=zero_target: errors.append('cantidad de precios cero no coincide')

        orphan_ids=sorted(({int(r['id_product']) for r in source_category_links+source_features})-{int(r['id_product']) for r in source_products})
        orphan_issue_rows=conn.execute("SELECT source_key FROM migration_issues WHERE issue_type='relacion_huerfana'").fetchall()
        preserved={int(str(r[0]).split(':',1)[0]) for r in orphan_issue_rows}
        checks['orphan_product_ids']={'source':orphan_ids,'preserved_in_issues':sorted(preserved)}
        for oid in orphan_ids:
            if oid not in preserved: errors.append(f'relaciones huérfanas de producto {oid} no registradas')
        for item in parse_issue_report(discrepancy_path):
            oldid=int(item['source_key']); field=norm_field=norm(item['field'])
            count_issues=conn.execute('SELECT COUNT(*) FROM migration_issues WHERE source_key LIKE ?', (f'{oldid}:{field.replace(" ","_")}:%',)).fetchone()[0]
            if not count_issues: errors.append(f'discrepancia aprobada no registrada para producto {oldid} ({field})')
        approved=parse_issue_report(discrepancy_path)
        operation_conflicts=sorted({int(x['source_key']) for x in approved if norm(x['field'])=='operacion'})
        nonnull_operation=[]
        for oldid in operation_conflicts:
            mapped=product_map.get(oldid)
            if mapped and conn.execute('SELECT operation FROM properties WHERE id=?',(mapped,)).fetchone()[0] is not None:
                nonnull_operation.append(oldid)
        checks['approved_operation_conflicts_null']={'product_ids':operation_conflicts,'violations':nonnull_operation}
        if nonnull_operation: errors.append(f'operation debe quedar NULL en productos con conflicto: {nonnull_operation}')
        checks['approved_discrepancies_expected']=len(approved)

        # Ref 13302 is explicitly resolved through the source map, never by assuming its reference is unique.
        mapped_456=product_map.get(456)
        ref_rows=conn.execute("SELECT id FROM properties WHERE source_reference='13302' ORDER BY id").fetchall()
        checks['reference_13302']={'source_product_456_property_id':mapped_456,'all_matching_property_ids':[int(r[0]) for r in ref_rows],
                                   'mapped_product_has_reference':bool(mapped_456 and conn.execute("SELECT 1 FROM properties WHERE id=? AND source_reference='13302'",(mapped_456,)).fetchone())}
        if not checks['reference_13302']['mapped_product_has_reference']: errors.append('ps_product 456 no resuelve a ref. 13302')
    finally:
        conn.close()
    result={'status':'OK' if not errors else 'ERROR','checks':checks,'errors':errors}
    report=database.parent.parent/'reports'/'validation-report.json'; report.parent.mkdir(exist_ok=True)
    report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if errors: return 1
    return 0


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--dump',type=Path,default=DEFAULT_DUMP); p.add_argument('--database',type=Path,default=DEFAULT_DB); p.add_argument('--media-root',type=Path,default=DEFAULT_MEDIA); p.add_argument('--discrepancies',type=Path,default=DEFAULT_DISCREPANCIES)
    a=p.parse_args(); raise SystemExit(validate(a.dump,a.database,a.media_root,a.discrepancies))
if __name__=='__main__': main()
