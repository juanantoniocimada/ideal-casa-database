#!/bin/sh
set -eu

cd "$(dirname "$0")"
mkdir -p data
sqlite3 data/ideal-casa.sqlite < schema.sql
exec sqlite3 data/ideal-casa.sqlite
