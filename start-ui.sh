#!/bin/sh
set -eu

cd "$(dirname "$0")"
if [ ! -x .venv/bin/datasette ]; then
  echo "Instala primero las dependencias siguiendo el README." >&2
  exit 1
fi

mkdir -p data
sqlite3 data/ideal-casa.sqlite < schema.sql
exec .venv/bin/datasette serve --host 127.0.0.1 --port 8001 --setting allow_download off data/ideal-casa.sqlite
