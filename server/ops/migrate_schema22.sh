#!/bin/sh
# Server schema 21 -> 22 on the box, as the database owner (after ./backup.sh,
# copied off the box):
#
#   cd ~/wifi-audit/server && sh ops/migrate_schema22.sh 2>&1 | tee ~/migrate22-$(date -u +%Y%m%dT%H%MZ).log
#
# refresh_ap_baselines() builds one histogram per AP (reading -> count) and
# takes the median, p5/p95 and MAD from the counts (hist_percentile_cont(),
# new) instead of sorting the AP's whole history twice. Same numbers, a
# fraction of the time and no temporary files. Two functions and the version;
# no table, no data. The running refresher needs no restart. MIGRATE_DB=<name>
# runs it against another database of the same server (the scratch rehearsal,
# ops/scratch_db.sh).
#   1. checks schema_version 21
#   2. ops/migrate_schema22.sql - ONE transaction
#   3. schema.sql (schema 22; idempotent)
#   4. every SQL fixture test (baseline_hist_test.sql among them)
#   5. a check: the version and the two functions
# Rollback: ops/rollback_schema22.sql.
set -eu
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "migrate_schema22: no .env next to docker-compose.yml" >&2; exit 1; }
set -a; . ./.env; set +a
DB="${MIGRATE_DB:-$POSTGRES_DB}"
psql_db() { docker compose exec -T db psql -X -q -U "$POSTGRES_USER" -d "$DB" -v ON_ERROR_STOP=1 "$@"; }

echo "== $(date -u +%FT%TZ) checks (database $DB)"
version=$(echo "SELECT value FROM schema_meta WHERE key = 'schema_version'" | psql_db -At)
[ "$version" = 21 ] || { echo "migrate_schema22: schema_version is '$version', expected 21" >&2; exit 1; }

echo "== $(date -u +%FT%TZ) migration (one transaction)"
psql_db < ops/migrate_schema22.sql

echo "== $(date -u +%FT%TZ) schema.sql (schema 22)"
psql_db < schema.sql

echo "== $(date -u +%FT%TZ) SQL fixture tests"
for t in tests/sql/*_test.sql; do echo "-- $t"; psql_db < "$t"; done

echo "== $(date -u +%FT%TZ) check"
psql_db -At -c "SELECT 'schema_version ' || value FROM schema_meta WHERE key = 'schema_version'" \
        -c "SELECT 'functions: ' || string_agg(proname, ', ' ORDER BY proname) FROM pg_proc WHERE proname IN ('hist_percentile_cont', 'refresh_ap_baselines')"

echo "== $(date -u +%FT%TZ) done - schema 22"
