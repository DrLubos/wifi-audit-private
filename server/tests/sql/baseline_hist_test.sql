-- Fixture test of the histogram baselines (schema.sql, schema 22):
-- hist_percentile_cont() and refresh_ap_baselines() give the numbers the
-- sorting form (percentile_cont over every reading, schema 4-21) gave.
--
-- Writes nothing: everything runs in one transaction that is rolled back. A
-- scratch schema first on the search path gets empty copies of the tables
-- the functions read or write (as hardware_test.sql does). Run it as the
-- owner (CREATE SCHEMA):
--
--   docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
--     -v ON_ERROR_STOP=1 < tests/sql/baseline_hist_test.sql
--
-- Prints NOTICE "baseline_hist: PASS". Cases:
--   1. hist_percentile_cont() equals percentile_cont() for 60 groups of
--      1..400 whole-number readings with many ties, at p = 0.05 / 0.5 / 0.95
--      (the group sizes cover odd, even and one-reading groups); an empty
--      histogram is NULL;
--   2. refresh_ap_baselines() over eight APs with random readings, floors
--      (raw -106 / -120, the v5 flag with no reading), three local days in
--      Europe/Bratislava (a reading at 23:30 UTC belongs to the next day)
--      equals the reference computed by sorting: median, p5, p95, n_obs,
--      n_floor, n_days, window_start/end exactly, mean, sd and the robust sd
--      to 1e-4 (the stored columns are real); the APs below 200 readings,
--      below 2 days or with floors only get no baseline;
--   3. a second call (an upsert) and a window (p_from / p_until) still equal
--      the reference.

\set ON_ERROR_STOP on
BEGIN;

DO $$
DECLARE t text;
BEGIN
  CREATE SCHEMA baseline_hist_test;
  PERFORM set_config('search_path', 'baseline_hist_test, public', true);
  FOREACH t IN ARRAY ARRAY['accounts', 'sensors', 'devices', 'device_freq_hist', 'observations', 'ap_baselines',
                           'sensor_annotations', 'sensor_adapters'] LOOP
    EXECUTE format('CREATE TABLE %I (LIKE public.%I INCLUDING ALL)', t, t);
  END LOOP;
END $$;

SELECT setseed(0.42);

-- --- 1. the helper against percentile_cont ---------------------------------------------------
CREATE TEMP TABLE pc_readings AS
SELECT g AS grp, (-100 + floor(random() * 40))::smallint AS r
FROM generate_series(1, 60) g
CROSS JOIN LATERAL generate_series(1, 1 + (g * 7) % 400) i;

DO $$
DECLARE bad integer; p double precision;
BEGIN
  FOREACH p IN ARRAY ARRAY[0.05, 0.5, 0.95] LOOP
    SELECT count(*) INTO bad FROM (
      SELECT grp, percentile_cont(p) WITHIN GROUP (ORDER BY r) AS want FROM pc_readings GROUP BY grp) w
    JOIN (
      SELECT grp, hist_percentile_cont(p, array_agg(r::double precision ORDER BY r), array_agg(c ORDER BY r)) AS got
      FROM (SELECT grp, r, count(*)::bigint AS c FROM pc_readings GROUP BY grp, r) h GROUP BY grp) x USING (grp)
    WHERE x.got IS DISTINCT FROM w.want;
    IF bad <> 0 THEN
      RAISE EXCEPTION 'baseline_hist: FAIL (hist_percentile_cont differs from percentile_cont in % group(s) at p=%)', bad, p;
    END IF;
  END LOOP;
  IF hist_percentile_cont(0.5, ARRAY[]::double precision[], ARRAY[]::bigint[]) IS NOT NULL THEN
    RAISE EXCEPTION 'baseline_hist: FAIL (an empty histogram is not NULL)';
  END IF;
END $$;

-- --- 2. the function against the sorting reference ------------------------------------------
INSERT INTO accounts (id, name) VALUES (1, 'test');
INSERT INTO sensors (id, account_id, name, tz) VALUES (1, 1, 'pi-test', 'Europe/Bratislava');
INSERT INTO devices (sensor_id, device_key, mac, type, first_seen, last_seen, ssid, adv_channel, ever_ap)
SELECT 1, 'A' || k, ('A8:00:00:00:00:0' || k)::macaddr, 'ap', '2026-10-01 00:00+00', '2026-10-04 00:00+00',
       'Net' || k, '6', true
FROM generate_series(1, 8) k;

-- A1..A4: 3 days, 480 readings each (A1 narrow, A2 wide, A3 a two-level AP, A4 with floors);
-- A5: 3 days but only 50 readings; A6: ONE day, 400 readings; A7: floors only; A8: half the readings of A1
INSERT INTO observations (sensor_id, ts, device_key, rssi, rssi_floor)
SELECT 1, t, 'A' || k,
       CASE k
         WHEN 1 THEN -60 - floor(random() * 3)
         WHEN 2 THEN -90 + floor(random() * 55)
         WHEN 3 THEN CASE WHEN random() < 0.5 THEN -45 ELSE -71 END - floor(random() * 2)
         WHEN 4 THEN CASE WHEN random() < 0.2 THEN -106 WHEN random() < 0.05 THEN -120 ELSE -70 - floor(random() * 12) END
         WHEN 8 THEN -55 - floor(random() * 9)
         ELSE -65 - floor(random() * 6)
       END::smallint,
       CASE WHEN k = 4 AND random() < 0.1 THEN true ELSE false END
FROM unnest(ARRAY[1, 2, 3, 4, 8]) k
CROSS JOIN generate_series(timestamptz '2026-10-01 00:30+00', timestamptz '2026-10-03 23:30+00', interval '9 minutes') t
WHERE (k <> 8 OR extract(minute FROM t)::int % 2 = 0);
INSERT INTO observations (sensor_id, ts, device_key, rssi, rssi_floor)
SELECT 1, t, 'A5', -70 - (extract(minute FROM t)::int % 4), false
FROM generate_series(timestamptz '2026-10-01 00:00+00', timestamptz '2026-10-03 23:59+00', interval '85 minutes') t;
INSERT INTO observations (sensor_id, ts, device_key, rssi, rssi_floor)
SELECT 1, t, 'A6', -62 - (extract(minute FROM t)::int % 7), false
FROM generate_series(timestamptz '2026-10-02 08:00+00', timestamptz '2026-10-02 18:40+00', interval '96 seconds') t;
-- A7: floors only - a raw floor value, and the v5 flag with no reading
INSERT INTO observations (sensor_id, ts, device_key, rssi, rssi_floor)
SELECT 1, t, 'A7', CASE WHEN extract(minute FROM t)::int % 2 = 0 THEN -106 ELSE NULL END, true
FROM generate_series(timestamptz '2026-10-01 00:00+00', timestamptz '2026-10-03 23:59+00', interval '7 minutes') t;
-- a reading of A1 at 23:30 UTC (00:30 local): the next local day
INSERT INTO observations (sensor_id, ts, device_key, rssi, rssi_floor) VALUES (1, '2026-10-04 23:30:01+00', 'A1', -61, false)
ON CONFLICT DO NOTHING;

-- the reference: the sorting form of schema 4-21, as one query over a window
CREATE FUNCTION reference_baselines(p_from timestamptz, p_until timestamptz)
RETURNS TABLE (device_key text, n_obs integer, n_floor integer, n_days integer, med double precision,
               mean numeric, sd double precision, p5 smallint, p95 smallint, rsd double precision,
               w_start timestamptz, w_end timestamptz)
LANGUAGE sql AS $$
  WITH obs AS (
    SELECT o.device_key, o.ts, rssi_valid(o.rssi) AS rssi,
           rssi_is_floor(o.rssi, o.rssi_floor) AS is_floor,
           (o.ts AT TIME ZONE 'Europe/Bratislava')::date AS obs_day
    FROM observations o JOIN devices d ON d.sensor_id = o.sensor_id AND d.device_key = o.device_key
    WHERE o.sensor_id = 1 AND d.ever_ap AND (o.rssi IS NOT NULL OR o.rssi_floor)
      AND (p_from IS NULL OR o.ts >= p_from) AND (p_until IS NULL OR o.ts < p_until)
  ), stats AS (
    SELECT o.device_key,
           count(rssi)::integer AS n_obs,
           count(*) FILTER (WHERE is_floor)::integer AS n_floor,
           count(DISTINCT obs_day) FILTER (WHERE rssi IS NOT NULL)::integer AS n_days,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY rssi) AS med,
           avg(rssi) AS mean, stddev_pop(rssi)::double precision AS sd,
           percentile_cont(0.05) WITHIN GROUP (ORDER BY rssi) AS p5,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY rssi) AS p95,
           min(ts) FILTER (WHERE rssi IS NOT NULL) AS w_start,
           max(ts) FILTER (WHERE rssi IS NOT NULL) AS w_end
    FROM obs o GROUP BY o.device_key
    HAVING count(rssi) >= 200 AND count(DISTINCT obs_day) FILTER (WHERE rssi IS NOT NULL) >= 2
  ), mad AS (
    SELECT o.device_key, percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(o.rssi - s.med)) AS mad
    FROM obs o JOIN stats s ON s.device_key = o.device_key WHERE o.rssi IS NOT NULL GROUP BY o.device_key
  )
  SELECT s.device_key, s.n_obs, s.n_floor, s.n_days, s.med, s.mean, s.sd,
         round(s.p5)::smallint, round(s.p95)::smallint, 1.4826 * m.mad, s.w_start, s.w_end
  FROM stats s JOIN mad m ON m.device_key = s.device_key
$$;

CREATE FUNCTION compare_with_reference(p_from timestamptz, p_until timestamptz, expect integer, what text)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE n integer; bad text;
BEGIN
  n := refresh_ap_baselines(1, 200, 2, p_from, p_until);
  IF n <> expect THEN
    RAISE EXCEPTION 'baseline_hist: FAIL (%: % baselines, expected %)', what, n, expect;
  END IF;
  SELECT string_agg(r.device_key, ', ') INTO bad
  FROM reference_baselines(p_from, p_until) r
  LEFT JOIN ap_baselines b ON b.sensor_id = 1 AND b.device_key = r.device_key AND b.rssi_median IS NOT NULL
  WHERE b.device_key IS NULL
     OR (b.rssi_median, b.rssi_p5, b.rssi_p95, b.n_obs, b.n_floor, b.n_days, b.window_start, b.window_end)
        IS DISTINCT FROM (r.med::real, r.p5, r.p95, r.n_obs, r.n_floor, r.n_days, r.w_start, r.w_end)
     OR abs(b.rssi_mean - r.mean::real) > 1e-4 OR abs(b.rssi_sd - r.sd::real) > 1e-4
     OR abs(b.rssi_robust_sd - r.rsd::real) > 1e-4;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'baseline_hist: FAIL (%: the baseline of % differs from the sorting reference)', what, bad;
  END IF;
  IF (SELECT count(*) FROM ap_baselines WHERE rssi_median IS NOT NULL) <> expect THEN
    RAISE EXCEPTION 'baseline_hist: FAIL (%: a baseline outside the reference)', what;
  END IF;
END $$;

DO $$
BEGIN
  -- A1..A4 and A8 qualify; A5 (50 readings), A6 (one day) and A7 (floors only) do not
  PERFORM compare_with_reference(NULL, NULL, 5, 'whole history');
  -- 3. again (an upsert over the existing rows), then a window that cuts the first day off:
  -- A8 keeps ~170 readings there (below 200), so its statistics are cleared
  PERFORM compare_with_reference(NULL, NULL, 5, 'second call');
  -- one transaction: now() is constant, so the clearing step (computed_at < now()) needs the earlier rows in the past
  UPDATE ap_baselines SET computed_at = now() - interval '1 day';
  PERFORM compare_with_reference('2026-10-01 22:00+00', '2026-10-04 00:00+00', 4, 'window');
  RAISE NOTICE 'baseline_hist: PASS (hist_percentile_cont equals percentile_cont; refresh_ap_baselines equals the sorting reference: whole history, upsert, window)';
END $$;

ROLLBACK;
