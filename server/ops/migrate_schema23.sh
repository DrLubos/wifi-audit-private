#!/bin/sh
# Server schema 22 -> 23 on the box, as the database owner (after ./backup.sh,
# copied off the box):
#
#   cd ~/wifi-audit/server && sh ops/migrate_schema23.sh 2>&1 | tee ~/migrate23-$(date -u +%Y%m%dT%H%MZ).log
#
# Sign-in: users and sessions with the first user, and the notification
# settings in account_settings. Only additions, so the running schema-22 api
# and refresher go on; deploy the new api, frontend and refresher after it.
# MIGRATE_DB=<name> runs it against another database of the same server (the
# scratch rehearsal, ops/scratch_db.sh).
#   1. checks schema_version 22
#   2. ops/migrate_schema23.sql - ONE transaction
#   3. schema.sql (schema 23; idempotent)
#   4. every SQL fixture test
#   5. a check: the version, the users, the new columns
# Rollback: ops/rollback_schema23.sql.
set -eu
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "migrate_schema23: no .env next to docker-compose.yml" >&2; exit 1; }
set -a; . ./.env; set +a
DB="${MIGRATE_DB:-$POSTGRES_DB}"
psql_db() { docker compose exec -T db psql -X -q -U "$POSTGRES_USER" -d "$DB" -v ON_ERROR_STOP=1 "$@"; }

echo "== $(date -u +%FT%TZ) checks (database $DB)"
version=$(echo "SELECT value FROM schema_meta WHERE key = 'schema_version'" | psql_db -At)
[ "$version" = 22 ] || { echo "migrate_schema23: schema_version is '$version', expected 22" >&2; exit 1; }

echo "== $(date -u +%FT%TZ) migration (one transaction)"
psql_db < ops/migrate_schema23.sql

echo "== $(date -u +%FT%TZ) schema.sql (schema 23)"
psql_db < schema.sql

echo "== $(date -u +%FT%TZ) SQL fixture tests"
for t in tests/sql/*_test.sql; do echo "-- $t"; psql_db < "$t"; done

echo "== $(date -u +%FT%TZ) check"
psql_db -At -c "SELECT 'schema_version ' || value FROM schema_meta WHERE key = 'schema_version'" \
        -c "SELECT 'user ' || username || ' of account ' || account_id FROM users ORDER BY id" \
        -c "SELECT 'account ' || account_id || ': ' || cardinality(notify_emails) || ' notification recipient(s)' FROM account_settings ORDER BY account_id"

echo "== $(date -u +%FT%TZ) done - schema 23. Next: build and start the api, frontend and refresher, then change the default password"
