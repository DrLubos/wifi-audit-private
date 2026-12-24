-- Server schema 23 -> 22: drops users, sessions and the notification settings
-- of account_settings - the users' passwords and the recipients are gone with
-- them. Deploy the schema-22 api, refresher and frontend first (the schema-23
-- ones read these) and put WRITE_TOKEN back into .env: without it writes are
-- disabled. ONE transaction, as the database owner, from server/:
--
--   docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 < ops/rollback_schema23.sql
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '10s';
DO $$
BEGIN
  IF (SELECT value FROM schema_meta WHERE key = 'schema_version') IS DISTINCT FROM '23' THEN
    RAISE EXCEPTION 'rollback_schema23: expected schema_version 23';
  END IF;
END $$;
ALTER TABLE account_settings DROP COLUMN notify_emails, DROP COLUMN notify_disk_min_gb;
DROP TABLE sessions;
DROP TABLE users;
INSERT INTO schema_meta (key, value) VALUES ('schema_version', '22')
  ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
COMMIT;
