-- Sign-in (schema 23; app/v2/auth.py, routes/auth.py): the reads. The
-- statements that write users and sessions are in writes.sql. Not a group of
-- tests/perf/ep_v2.py: point reads by a unique key.

-- name: session
-- The user behind a session cookie (the SHA-256 of its token), while it lasts.
SELECT u.id AS user_id, u.account_id, u.username, u.password_changed_at IS NULL AS default_password
FROM sessions s JOIN users u ON u.id = s.user_id
WHERE s.token_hash = %(token_hash)s AND s.expires_at > now()

-- name: user
-- A user by name; upper and lower case are the same name.
SELECT u.id AS user_id, u.account_id, u.username, u.password_hash,
       u.password_changed_at IS NULL AS default_password
FROM users u
WHERE lower(u.username) = lower(%(username)s)
