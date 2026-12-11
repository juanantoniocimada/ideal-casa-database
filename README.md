# Ideal Casa Database

Base inmobiliaria local SQLite. No requiere Docker ni un servicio separado.

## Migrar el catálogo

Requisitos: Python 3.9 o posterior y acceso de lectura a `../ideal-casa-database-source/chicoind_ideal.sql` y `../ideal-casa-source/`.

Desde esta carpeta:

```sh
python3 scripts/migrate.py
python3 scripts/validate.py
```

La migración crea las siete tablas aprobadas en `schema.sql`, importa el catálogo y escribe informes reproducibles en `reports/`. El dump y el árbol antiguo se abren en modo lectura; nunca se escriben. La base destino existente debe estar vacía. Para reconstruirla explícitamente, `--replace-destination` guarda una copia `.bak` antes de reemplazarla:

```sh
python3 scripts/migrate.py --replace-destination
```

El validador compara los registros, claves foráneas, mapas de origen, relaciones, valores de características, vínculos y rutas de imagen con la fuente. Requiere el mismo acceso de solo lectura al dump.

## Datasette

Instala las dependencias una sola vez:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Inicia la interfaz local:

```sh
./start-ui.sh
```

Abre <http://127.0.0.1:8001>. Datasette solo escucha en este ordenador y no permite descargar la base completa. Si el puerto 8001 ya está ocupado, selecciona otro:

```sh
DATASSETTE_PORT=8010 ./start-ui.sh
```

Detén el servidor con `Ctrl+C`.

## Regresión visual Playwright

La regresión usa la web pública actual y la fila nueva resuelta mediante `migration_source_map`; crea una captura y un vídeo en `evidence/`, y publica copias en `architecture-inception/aidlc/artifacts/visual-check/001/` para el dashboard. Requiere Datasette disponible (usa 8010 por defecto) y Chromium de Playwright:

```sh
npm install
npx playwright install chromium
DATASSETTE_PORT=8010 ./start-ui.sh
# En otra terminal:
DATASSETTE_URL=http://127.0.0.1:8010 npm run test:visual
```

El vídeo contiene la ficha buscada y el registro SQLite en paralelo, y termina mostrando las rutas/posiciones/portadas de las imágenes. La prueba falla si no puede demostrar la correspondencia; no crea ni corrige datos.

## Consola SQLite

```sh
./start.sh
```

La base persiste en `data/ideal-casa.sqlite` y no se incluye en Git. Para salir de la consola SQLite, ejecuta `.quit`.
