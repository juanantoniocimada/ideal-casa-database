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
