# Ideal Piso Database

Base local SQLite para desarrollo. No requiere Docker ni un servicio separado.

## Requisitos

- `sqlite3`
- Python 3.9 o posterior para la interfaz web

## Interfaz web

Instala las dependencias una sola vez:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Inicia la interfaz:

```sh
./start-ui.sh
```

Abre <http://127.0.0.1:8001>. Datasette permite explorar las tablas y
ejecutar consultas de lectura; solo escucha en este ordenador. Detén el
servidor con `Ctrl+C`.

## Iniciar

Desde esta carpeta:

```sh
./start.sh
```

El script crea `data/ideal-casa.sqlite` si no existe, aplica `schema.sql` y abre
la consola interactiva de SQLite. La base persiste entre ejecuciones y no se
incluye en Git.

Para salir de la consola:

```text
.quit
```
