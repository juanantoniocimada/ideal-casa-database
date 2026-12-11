PRAGMA foreign_keys = ON;

ALTER TABLE properties ADD COLUMN built_area_m2 REAL;
ALTER TABLE properties ADD COLUMN plot_area_m2 REAL;
ALTER TABLE property_images ADD COLUMN storage_key TEXT;
ALTER TABLE property_features ADD COLUMN value_boolean INTEGER CHECK (value_boolean IN (0, 1));

CREATE TABLE home_sections (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  criteria_json TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  is_published INTEGER NOT NULL DEFAULT 0 CHECK (is_published IN (0, 1))
);

CREATE TABLE property_filter_definitions (
  key TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  value_type TEXT NOT NULL CHECK (value_type IN ('boolean', 'number', 'text', 'select')),
  options_json TEXT,
  operators_json TEXT NOT NULL,
  is_filterable INTEGER NOT NULL DEFAULT 1 CHECK (is_filterable IN (0, 1)),
  is_public INTEGER NOT NULL DEFAULT 1 CHECK (is_public IN (0, 1)),
  sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_property_features_key_number
  ON property_features(normalized_key, value_number, property_id);
CREATE INDEX idx_property_features_key_boolean
  ON property_features(normalized_key, value_boolean, property_id);

INSERT INTO property_filter_definitions
  (key, label, value_type, options_json, operators_json, is_filterable, is_public, sort_order)
VALUES
  ('bedrooms', 'Dormitorios', 'number', NULL, '["eq","gte","lte"]', 1, 1, 10),
  ('bathrooms', 'Baños', 'number', NULL, '["eq","gte","lte"]', 1, 1, 20),
  ('elevator', 'Ascensor', 'boolean', NULL, '["eq"]', 1, 1, 30),
  ('pool', 'Piscina', 'boolean', NULL, '["eq"]', 1, 1, 40);

UPDATE property_features
SET value_boolean = CASE
  WHEN lower(trim(value_original)) IN ('sí', 'si', 'yes', 'true', '1') THEN 1
  WHEN lower(trim(value_original)) IN ('no', 'false', '0') THEN 0
  ELSE NULL
END
WHERE normalized_key IN ('elevator', 'pool');

CREATE TABLE schema_migrations (
  version TEXT PRIMARY KEY,
  applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO schema_migrations(version) VALUES ('001_backend_catalog');
