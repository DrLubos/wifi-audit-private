-- GET /api/v2/settings/* (the stored rows) and the configured networks the
-- Networks page lists even when none of their BSSIDs was seen.

-- name: networks
SELECT n.id, n.ssid, n.kind, n.expected_security, n.require_mfp,
       ARRAY(SELECT upper(b::text) FROM unnest(n.allowed_bssids) AS b ORDER BY 1) AS allowed_bssids,
       ARRAY(SELECT upper(left(trunc(o)::text, 8)) FROM unnest(n.allowed_ouis) AS o ORDER BY 1) AS allowed_ouis,
       n.note, n.created_at, n.updated_at
FROM networks n
WHERE n.account_id = %(account_id)s
ORDER BY n.kind, n.ssid

-- name: account_settings
SELECT st.ignore_random_bssid, st.suspicious_unallowed, st.managed_by_vendor, st.ignore_weaker_dbm,
       st.mobile_vendors, st.deauth_min_bursts, st.deauth_window_s, st.evil_twin_k, st.evil_twin_min_db,
       st.evil_twin_guard_s, st.sensor_offline_min, st.updated_at
FROM account_settings st
WHERE st.account_id = %(account_id)s

-- name: notifications
SELECT st.notify_emails AS emails, st.notify_disk_min_gb AS disk_min_gb, st.sensor_offline_min AS offline_min,
       st.updated_at
FROM account_settings st
WHERE st.account_id = %(account_id)s

-- name: sensor_config
-- Every capture configuration version of the account's sensors, newest
-- first (the newest is the desired one; confirmed_at NULL = not applied yet).
SELECT se.name AS sensor, c.version, c.channel_plan, c.channels, c.n_channels, c.dwell_s, c.poll_s,
       c.created_at, c.created_by, c.confirmed_at, c.note,
       c.delivered_at, c.refused_at, c.refused_reason       -- schema 18 (docs/config-delivery.md)
FROM sensor_config c
JOIN sensors se ON se.id = c.sensor_id AND se.account_id = %(account_id)s
ORDER BY se.id, c.version DESC

-- name: sensor_delivery
-- Per sensor what its uploader reports about configuration delivery (schema
-- 18): whether it accepts configurations (CONFIG_APPLY), when it last
-- reported its capabilities, and its newest attempt.
SELECT se.name AS sensor, (st.heartbeat #>> '{config_state,accepting}')::boolean AS accepting,
       st.capabilities_at,
       (SELECT json_build_object('version', a.version, 'result', a.result, 'reason', a.reason,
                                 'reported_at', a.reported_at)
        FROM sensor_config_attempts a WHERE a.sensor_id = se.id
        ORDER BY a.reported_at DESC, a.version DESC LIMIT 1) AS attempt
FROM sensors se
LEFT JOIN sensor_status st ON st.sensor_id = se.id
WHERE se.account_id = %(account_id)s

-- name: sensor_history
-- The documented changes of the account's sensors, newest first; boundary =
-- a data boundary (a channel-plan change splits measurements for analysis,
-- a hardware_change - entered by hand - splits the RSSI baselines). Schema
-- 20: the excluded windows of discard mode, with what each discarded.
SELECT se.name AS sensor, a.starts_at AS ts, a.ends_at, a.boundary, a.label, a.ref, a.kind,
       CASE WHEN t.id IS NOT NULL THEN json_build_object(
         'until', t.until, 'ended_by', t.ended_by, 'active', t.active, 'polls', t.polls, 'batches', t.batches,
         'late_polls', t.late_polls, 'seq_from', t.seq_from, 'seq_to', t.seq_to) END AS discard
FROM sensor_annotations a
JOIN sensors se ON se.id = a.sensor_id AND se.account_id = %(account_id)s
LEFT JOIN discard_window_totals t ON a.kind = 'excluded' AND t.sensor_id = a.sensor_id
                                   AND a.ref = 'sensor_discard_windows ' || t.id
WHERE a.kind IN ('change', 'hardware_change', 'excluded')
   OR (a.kind = 'coverage' AND a.ref LIKE 'sensor_config v%%')   -- a delivered configuration rolled back (schema 18)
ORDER BY a.starts_at DESC

-- name: sensor_discard
-- Per sensor of the account its discard window that is on now (schema 20,
-- docs/discard-mode.md) and what it discarded so far.
SELECT se.name AS sensor, t.id, t.started_at, t.until, t.note, t.polls, t.batches, t.last_at
FROM sensors se
JOIN discard_window_totals t ON t.sensor_id = se.id AND t.active
WHERE se.account_id = %(account_id)s

-- name: sensor_meta
-- The editable details of the account's sensors (Settings > Sensors).
SELECT se.id, se.name, se.location, se.description, se.hardware
FROM sensors se
WHERE se.account_id = %(account_id)s
ORDER BY se.id

-- name: sensor_adapters
-- The adapter of each sensor of the account (read-only: seeded now, reported by
-- the sensor in the live-upload phase).
SELECT se.name AS sensor, a.name, a.usb_id, a.mac, a.chipset, a.driver, a.interface, a.bands, a.reported_by,
       a.updated_at
FROM sensor_adapters a
JOIN sensors se ON se.id = a.sensor_id AND se.account_id = %(account_id)s
ORDER BY se.id

-- name: classification_affected
-- What the rules act on today: the account's APs, of them with a randomized
-- (locally administered) BSSID - phone hotspots, "ignored" by the first rule.
SELECT count(DISTINCT x.ap_id)::int AS aps,
       count(DISTINCT x.ap_id) FILTER (WHERE su.random_bssid)::int AS random_bssid
FROM ap_sensors x
JOIN aps a ON a.id = x.ap_id AND a.account_id = %(account_id)s
JOIN ap_summary su ON su.sensor_id = x.sensor_id AND su.device_key = x.device_key

-- name: oui_vendors
-- The vendor of each OUI the account's networks allow, from the manufacturer
-- of the account's APs with that prefix (the tags of the Networks tab).
SELECT DISTINCT ON (o) upper(left(o::text, 8)) AS oui, d.manuf
FROM networks n
CROSS JOIN LATERAL unnest(n.allowed_ouis) AS o
JOIN devices d ON trunc(d.mac) = o AND d.ever_ap AND d.manuf IS NOT NULL
               AND d.sensor_id IN (SELECT s.id FROM sensors s WHERE s.account_id = %(account_id)s)
WHERE n.account_id = %(account_id)s
ORDER BY o, d.manuf

-- name: sensor_data_tables
-- The tables with a sensor_id column (not its configuration: sensor_config,
-- sensor_annotations, sensor_adapters, sensor_tokens) and whether one has a row
-- of the sensor (a sensor that ever uploaded has sensor_status / heartbeat rows);
-- the guard of "Delete sensor": a sensor with any observation, poll, device
-- or rollup row is never deleted. Table names come from the catalog and are
-- quoted as identifiers by format(). sensor_summary counts only when it
-- summarises something: refresh_rollups() writes an all-zero row for a sensor
-- without data (the schema-15 migration did for 'test', 2026-10-17), which
-- blocked deleting it; that row goes with the sensor (sensor_delete_config).
SELECT t.table_name,
       (xpath('/row/c/text()', query_to_xml(
          format('SELECT count(*) AS c FROM (SELECT 1 FROM public.%%I WHERE sensor_id = %%s LIMIT 1) x',
                 t.table_name, %(sensor_id)s::int), false, true, '')))[1]::text::int AS has_rows
FROM information_schema.tables t
WHERE t.table_schema = 'public' AND t.table_type = 'BASE TABLE'
  AND EXISTS (SELECT 1 FROM information_schema.columns c
              WHERE c.table_schema = t.table_schema AND c.table_name = t.table_name AND c.column_name = 'sensor_id')
  AND t.table_name NOT IN ('sensor_config', 'sensor_annotations', 'sensor_adapters', 'sensor_tokens',
                           'sensor_summary', 'refresh_runs')     -- refresh_runs: the refresher's log (schema 16)
UNION ALL
SELECT 'sensor_summary', count(*)::int
FROM sensor_summary
WHERE sensor_id = %(sensor_id)s
  AND (polls > 0 OR obs_total > 0 OR alerts > 0 OR baselines > 0 OR first_poll IS NOT NULL
       OR devices_by_type <> '{}'::jsonb)
ORDER BY 1

-- name: sensor_capabilities
-- What the sensor reported it can tune (schema 18): a saved configuration is checked against it.
SELECT capabilities FROM sensor_status WHERE sensor_id = %(sensor_id)s
