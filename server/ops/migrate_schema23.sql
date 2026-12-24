-- Server schema 22 -> 23 (schema.sql, schema 23): sign-in and the settings that
-- belong to the account instead of the server's .env.
-- New tables users and sessions, the first user (TODO: default password), two
-- columns of account_settings (constant defaults: no table rewrite). No
-- existing row changes; the schema-22 api and refresher keep working on it.
-- ONE transaction: any error leaves schema 22. Run through
-- ops/migrate_schema23.sh.
\set ON_ERROR_STOP on
\pset pager off

BEGIN;
SET LOCAL lock_timeout = '10s';
DO $$
BEGIN
  IF (SELECT value FROM schema_meta WHERE key = 'schema_version') IS DISTINCT FROM '22' THEN
    RAISE EXCEPTION 'migrate_schema23: expected schema_version 22';
  END IF;
END $$;

\echo [1/3] users, sessions, the first user
-- The people who sign in to the dashboard (schema 23; api/app/v2/auth.py).
-- A user belongs to one account and sees and changes that account only.
-- password_hash: scrypt with its parameters and salt, never a password.
-- password_changed_at NULL: still the password the user was created with.
CREATE TABLE IF NOT EXISTS users (
  id                  serial PRIMARY KEY,
  account_id          integer NOT NULL REFERENCES accounts(id),
  username            text NOT NULL,
  password_hash       text NOT NULL,
  created_at          timestamptz NOT NULL DEFAULT now(),
  password_changed_at timestamptz,
  last_login_at       timestamptz);
CREATE UNIQUE INDEX IF NOT EXISTS users_username ON users (lower(username));

-- Open sessions: the SHA-256 of the cookie's random token, never the token.
-- Expired rows are deleted at the next sign-in.
CREATE TABLE IF NOT EXISTS sessions (
  token_hash bytea PRIMARY KEY CHECK (length(token_hash) = 32),
  user_id    integer NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions (user_id);

-- The first user, only while there is none (re-applying this file never
-- brings the default back once a user exists).
-- TODO(lubos): the password is the user name. Change it in Settings > Account
-- before the app is used for real.
INSERT INTO users (account_id, username, password_hash)
SELECT 1, 'lubos', 'scrypt$16384$8$1$633d98f1b4e6a50f38f2b8adf0beb8c1$f0e34eb5ccaee9cbd674972710069a9856b558351e939487f7475ced757d049b'
WHERE NOT EXISTS (SELECT 1 FROM users);

\echo [2/3] account_settings: the notification recipients and the disk alarm
ALTER TABLE account_settings
  ADD COLUMN notify_emails        text[] NOT NULL DEFAULT '{}' CHECK (cardinality(notify_emails) <= 20),
  ADD COLUMN notify_disk_min_gb   real NOT NULL DEFAULT 2 CHECK (notify_disk_min_gb > 0);

\echo [3/3] version
INSERT INTO schema_meta (key, value) VALUES ('schema_version', '23')
  ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
COMMIT;
