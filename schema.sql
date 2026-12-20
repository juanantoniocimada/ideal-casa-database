PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS properties (
  id INTEGER PRIMARY KEY,
  source_reference TEXT,
  title_original TEXT NOT NULL,
  short_description_original TEXT,
  description_original TEXT,
  slug_original TEXT,
  property_type TEXT,
  operation TEXT,
  locality TEXT,
  price_source NUMERIC,
  active_source INTEGER NOT NULL CHECK (active_source IN (0, 1)),
  built_area_m2 REAL,
  plot_area_m2 REAL,
  is_featured INTEGER NOT NULL DEFAULT 0 CHECK (is_featured IN (0, 1)),
  featured_position INTEGER
);
CREATE INDEX IF NOT EXISTS idx_properties_source_reference ON properties(source_reference);
CREATE INDEX IF NOT EXISTS idx_properties_type_operation_locality ON properties(property_type, operation, locality);

CREATE TABLE IF NOT EXISTS categories (
  id INTEGER PRIMARY KEY,
  parent_id INTEGER REFERENCES categories(id),
  name_original TEXT NOT NULL,
  slug_original TEXT
);
CREATE TABLE IF NOT EXISTS property_categories (
  property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
  category_id INTEGER NOT NULL REFERENCES categories(id),
  PRIMARY KEY (property_id, category_id)
);

CREATE TABLE IF NOT EXISTS property_features (
  id INTEGER PRIMARY KEY,
  property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
  name_original TEXT NOT NULL,
  value_original TEXT NOT NULL,
  normalized_key TEXT,
  value_number NUMERIC,
  value_unit TEXT,
  value_boolean INTEGER CHECK (value_boolean IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_property_features_property ON property_features(property_id);
CREATE INDEX IF NOT EXISTS idx_property_features_key_number ON property_features(normalized_key, value_number, property_id);
CREATE INDEX IF NOT EXISTS idx_property_features_key_boolean ON property_features(normalized_key, value_boolean, property_id);

CREATE TABLE IF NOT EXISTS property_images (
  id INTEGER PRIMARY KEY,
  property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
  original_path TEXT NOT NULL,
  position INTEGER,
  is_cover INTEGER NOT NULL CHECK (is_cover IN (0, 1)),
  storage_key TEXT
);
CREATE INDEX IF NOT EXISTS idx_property_images_property ON property_images(property_id, position);

CREATE TABLE IF NOT EXISTS migration_source_map (
  source_table TEXT NOT NULL,
  source_key TEXT NOT NULL,
  target_table TEXT NOT NULL,
  target_id INTEGER NOT NULL,
  PRIMARY KEY (source_table, source_key),
  CHECK (target_table IN ('properties', 'categories', 'property_images', 'property_features'))
);
CREATE INDEX IF NOT EXISTS idx_source_map_target ON migration_source_map(target_table, target_id);
CREATE TABLE IF NOT EXISTS migration_issues (
  id INTEGER PRIMARY KEY,
  property_id INTEGER REFERENCES properties(id),
  issue_type TEXT NOT NULL,
  source_table TEXT NOT NULL,
  source_key TEXT NOT NULL,
  source_value TEXT,
  related_value TEXT,
  details TEXT NOT NULL,
  status TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_migration_issues_property ON migration_issues(property_id);

CREATE TABLE IF NOT EXISTS home_sections (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  criteria_json TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  is_published INTEGER NOT NULL DEFAULT 0 CHECK (is_published IN (0, 1))
);
CREATE TABLE IF NOT EXISTS property_filter_definitions (
  key TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  value_type TEXT NOT NULL CHECK (value_type IN ('boolean', 'number', 'text', 'select')),
  options_json TEXT,
  operators_json TEXT NOT NULL,
  is_filterable INTEGER NOT NULL DEFAULT 1 CHECK (is_filterable IN (0, 1)),
  is_public INTEGER NOT NULL DEFAULT 1 CHECK (is_public IN (0, 1)),
  sort_order INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS schema_migrations (
  version TEXT PRIMARY KEY,
  applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT OR IGNORE INTO property_filter_definitions
  (key, label, value_type, options_json, operators_json, is_filterable, is_public, sort_order)
VALUES
  ('bedrooms', 'Dormitorios', 'number', NULL, '["eq","gte","lte"]', 1, 1, 10),
  ('bathrooms', 'Baños', 'number', NULL, '["eq","gte","lte"]', 1, 1, 20),
  ('elevator', 'Ascensor', 'boolean', NULL, '["eq"]', 1, 1, 30),
  ('pool', 'Piscina', 'boolean', NULL, '["eq"]', 1, 1, 40);
INSERT OR IGNORE INTO schema_migrations(version) VALUES ('001_backend_catalog');

CREATE TABLE IF NOT EXISTS site_content (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT OR IGNORE INTO schema_migrations(version) VALUES ('003_featured_portada');


CREATE TABLE IF NOT EXISTS agency_profile (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  name TEXT NOT NULL,
  street_address TEXT NOT NULL,
  postal_code TEXT NOT NULL,
  locality TEXT NOT NULL,
  province TEXT NOT NULL,
  phone TEXT NOT NULL,
  email TEXT NOT NULL,
  opening_hours TEXT NOT NULL,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT OR IGNORE INTO agency_profile
  (id, name, street_address, postal_code, locality, province, phone, email, opening_hours)
VALUES
  (1, 'Ideal Casa', 'Calle Ejemplo, 1', '29400', 'Ronda', 'Málaga',
   '952 000 000', 'hola@ideal-casa.es', 'Lunes a viernes, 10:00–13:30 y 17:00–20:00');
INSERT OR IGNORE INTO schema_migrations(version) VALUES ('002_agency_profile');
