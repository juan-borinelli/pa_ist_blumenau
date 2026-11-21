#!/usr/bin/env bash
# Recria o banco local "ist" e roda migrations + seeds + testes.
# Uso: PGHOST=/tmp PGPORT=5499 PGUSER=postgres ./supabase/tests/rodar_local.sh
set -euo pipefail
cd "$(dirname "$0")/.."
psql -q -c "drop database if exists ist" -c "create database ist" >/dev/null
run() { psql -d ist -v ON_ERROR_STOP=1 -q -f "$1" >/dev/null; }
run tests/00_stub_supabase.sql
for f in migrations/*.sql; do run "$f"; done
run seed.sql
run seed_ensaios.sql
run seed_demo.sql
psql -d ist -q -f tests/10_fluxo_e_permissoes.sql | sed -n '/ n  | status/,$p'
