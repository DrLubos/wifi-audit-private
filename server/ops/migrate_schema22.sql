-- Server schema 21 -> 22 (schema.sql, schema 22): refresh_ap_baselines() reads
-- the AP's history once into a histogram (reading -> count) and takes the
-- median, p5/p95 and MAD from the counts (hist_percentile_cont(), new), not by
-- sorting every reading twice. The numbers are the same; the cost is not: the
-- nightly run took ~50 min and wrote gigabytes of temporary files, and on
-- 2026-12-20 the full disk made it fail and retry all day.
-- Two CREATE OR REPLACE FUNCTIONs and the version; no table, no data.
-- ONE transaction: any error leaves schema 21. Run through
-- ops/migrate_schema22.sh. The refresher needs no restart (it calls the
-- function by name).
\set ON_ERROR_STOP on
\pset pager off

BEGIN;
SET LOCAL lock_timeout = '10s';
DO $$
BEGIN
  IF (SELECT value FROM schema_meta WHERE key = 'schema_version') IS DISTINCT FROM '21' THEN
    RAISE EXCEPTION 'migrate_schema22: expected schema_version 21';
  END IF;
END $$;

\echo [1/3] hist_percentile_cont() and refresh_ap_baselines()
-- percentile_cont(p) over a histogram: vals ascending, cnts the number of readings of
-- each value (schema 22). The very rule of PostgreSQL's percentile_cont: row
-- index p*(n-1) (0-based), linear between the two rows around it, so on the
-- same readings it returns the same number. refresh_ap_baselines() builds one
-- histogram per AP in a single pass instead of sorting every reading.
CREATE OR REPLACE FUNCTION hist_percentile_cont(p double precision, vals double precision[], cnts bigint[])
RETURNS double precision
LANGUAGE plpgsql IMMUTABLE PARALLEL SAFE AS $$
DECLARE
  n     bigint := 0;
  c     bigint;
  cum   bigint := 0;
  rnk   double precision;
  lo    bigint;
  hi    bigint;
  v_lo  double precision;
  v_hi  double precision;
  got   boolean := false;
BEGIN
  FOREACH c IN ARRAY cnts LOOP n := n + c; END LOOP;
  IF n = 0 THEN RETURN NULL; END IF;
  rnk := p * (n - 1);
  lo := floor(rnk)::bigint;
  hi := ceil(rnk)::bigint;
  FOR i IN 1 .. array_length(vals, 1) LOOP
    cum := cum + cnts[i];
    IF NOT got AND cum > lo THEN v_lo := vals[i]; got := true; END IF;
    IF cum > hi THEN v_hi := vals[i]; EXIT; END IF;
  END LOOP;
  IF lo = hi THEN RETURN v_lo; END IF;
  RETURN v_lo + (rnk - lo) * (v_hi - v_lo);
END
$$;

-- Since schema 22 the statistics come from one histogram per AP (reading value
-- -> count), not from sorting every reading: RSSI is a whole number of dBm, so
-- the median, the 5th/95th percentile and the MAD are exact from the counts
-- (hist_percentile_cont()) and the numbers are the same as before. The old
-- form sorted the AP's whole history twice (about 50 min and gigabytes of
-- temporary files on the box by December 2026).
CREATE OR REPLACE FUNCTION refresh_ap_baselines(
    p_sensor_id integer,
    p_min_obs   integer     DEFAULT 200,
    p_min_days  integer     DEFAULT 2,
    p_from      timestamptz DEFAULT NULL,
    p_until     timestamptz DEFAULT NULL)
RETURNS integer
LANGUAGE plpgsql SET work_mem = '32MB' AS $$
DECLARE
  v_tz text;
  v_n  integer;
  v_hw tstzrange;
BEGIN
  SELECT tz INTO v_tz FROM sensors WHERE id = p_sensor_id;
  IF v_tz IS NULL THEN
    RAISE EXCEPTION 'refresh_ap_baselines: unknown sensor_id %', p_sensor_id;
  END IF;
  -- the hardware period of the window's end (p_until is exclusive)
  v_hw := hardware_period(p_sensor_id, coalesce(p_until - interval '1 microsecond', 'infinity'));

  WITH obs AS (
    SELECT o.device_key, o.ts,
           rssi_valid(o.rssi)                                AS rssi,
           rssi_is_floor(o.rssi, o.rssi_floor)               AS is_floor,
           (o.ts AT TIME ZONE v_tz)::date                    AS obs_day
    FROM observations o
    JOIN devices d ON d.sensor_id = o.sensor_id AND d.device_key = o.device_key
    WHERE o.sensor_id = p_sensor_id
      AND d.ever_ap
      AND (o.rssi IS NOT NULL OR o.rssi_floor)
      AND (p_from  IS NULL OR o.ts >= p_from)
      AND (p_until IS NULL OR o.ts <  p_until)
      AND o.ts >= lower(v_hw) AND o.ts < upper(v_hw)
  ), g AS (
    -- the only pass over observations, feeding three small hash aggregates
    -- (tens of thousands of groups, not one per AP, day and reading):
    --   gid 1: per AP and valid reading   - the histogram (NULL = floor / no reading)
    --   gid 2: per AP and local day       - the days with a valid reading
    --   gid 3: per AP                     - the floors and the first / last valid reading
    SELECT device_key, rssi, obs_day,
           GROUPING(rssi, obs_day)                                          AS gid,
           count(*)::bigint                                                 AS c,
           count(rssi)::bigint                                              AS cv,
           count(*) FILTER (WHERE is_floor)::bigint                         AS fl,
           min(ts) FILTER (WHERE rssi IS NOT NULL)                          AS t0,
           max(ts) FILTER (WHERE rssi IS NOT NULL)                          AS t1
    FROM obs
    GROUP BY GROUPING SETS ((device_key, rssi), (device_key, obs_day), (device_key))
  ), per_ap AS (
    SELECT device_key,
           sum(c)::integer                                   AS n_obs,
           sum(rssi::numeric * c)                            AS s1,
           sum(rssi::numeric * rssi * c)                     AS s2,
           array_agg(rssi::double precision ORDER BY rssi)   AS vals,
           array_agg(c ORDER BY rssi)                        AS cnts
    FROM g WHERE gid = 1 AND rssi IS NOT NULL
    GROUP BY device_key
  ), days AS (
    SELECT device_key, count(*)::integer AS n_days
    FROM g WHERE gid = 2 AND cv > 0
    GROUP BY device_key
  ), whole AS (
    SELECT device_key, fl::integer AS n_floor, t0 AS w_start, t1 AS w_end
    FROM g WHERE gid = 3
  ), stats AS (
    SELECT p.device_key, p.n_obs, w.n_floor, dy.n_days, w.w_start, w.w_end,
           hist_percentile_cont(0.5,  p.vals, p.cnts)        AS med,
           p.s1 / p.n_obs                                    AS mean,
           sqrt(greatest((p.s2 - p.s1 * p.s1 / p.n_obs) / p.n_obs, 0))::double precision AS sd,
           hist_percentile_cont(0.05, p.vals, p.cnts)        AS p5,
           hist_percentile_cont(0.95, p.vals, p.cnts)        AS p95,
           p.vals, p.cnts
    FROM per_ap p
    JOIN days dy ON dy.device_key = p.device_key
    JOIN whole w ON w.device_key  = p.device_key
    WHERE p.n_obs >= p_min_obs AND dy.n_days >= p_min_days
  ), mad AS (
    -- the median absolute deviation, again from the counts: the deviations of
    -- the distinct values from the median, weighted by how often each occurs
    SELECT s.device_key, hist_percentile_cont(0.5, a.devs, a.cs) AS mad
    FROM stats s
    CROSS JOIN LATERAL (
      SELECT array_agg(abs(u.v - s.med) ORDER BY abs(u.v - s.med), u.v) AS devs,
             array_agg(u.c               ORDER BY abs(u.v - s.med), u.v) AS cs
      FROM unnest(s.vals, s.cnts) AS u(v, c)) a
  )
  INSERT INTO ap_baselines (
      sensor_id, device_key, bssid, ssid, crypt,
      rssi_median, rssi_mean, rssi_sd, rssi_robust_sd, rssi_p5, rssi_p95,
      band, n_obs, n_floor, n_days, window_start, window_end, hw_from, computed_at)
  SELECT p_sensor_id, s.device_key, d.mac, d.ssid, d.crypt,
         s.med, s.mean, s.sd, 1.4826 * m.mad,
         round(s.p5)::smallint, round(s.p95)::smallint,
         ap_band(p_sensor_id, s.device_key), s.n_obs, s.n_floor, s.n_days, s.w_start, s.w_end,
         nullif(lower(v_hw), '-infinity'), now()
  FROM stats s
  JOIN mad m ON m.device_key = s.device_key
  JOIN devices d ON d.sensor_id = p_sensor_id AND d.device_key = s.device_key
  ON CONFLICT (sensor_id, device_key) DO UPDATE SET
      bssid = EXCLUDED.bssid,
      ssid  = CASE WHEN ap_baselines.trusted THEN ap_baselines.ssid  ELSE EXCLUDED.ssid  END,
      crypt = CASE WHEN ap_baselines.trusted THEN ap_baselines.crypt ELSE EXCLUDED.crypt END,
      rssi_median    = EXCLUDED.rssi_median,
      rssi_mean      = EXCLUDED.rssi_mean,
      rssi_sd        = EXCLUDED.rssi_sd,
      rssi_robust_sd = EXCLUDED.rssi_robust_sd,
      rssi_p5        = EXCLUDED.rssi_p5,
      rssi_p95       = EXCLUDED.rssi_p95,
      band           = EXCLUDED.band,
      n_obs          = EXCLUDED.n_obs,
      n_floor        = EXCLUDED.n_floor,
      n_days         = EXCLUDED.n_days,
      window_start   = EXCLUDED.window_start,
      window_end     = EXCLUDED.window_end,
      hw_from        = EXCLUDED.hw_from,
      computed_at    = EXCLUDED.computed_at;
  GET DIAGNOSTICS v_n = ROW_COUNT;

  -- Schema 4: a baseline row this call did not refresh (the AP no longer
  -- qualifies on valid readings in the window) loses its statistics, so no
  -- consumer keeps using a stale or floor-dominated baseline. The row itself,
  -- with trusted/note, stays.
  UPDATE ap_baselines SET
      rssi_median = NULL, rssi_mean = NULL, rssi_sd = NULL, rssi_robust_sd = NULL,
      rssi_p5 = NULL, rssi_p95 = NULL, band = NULL,
      n_obs = NULL, n_floor = NULL, n_days = NULL, window_start = NULL, window_end = NULL, hw_from = NULL,
      computed_at = now()
  WHERE sensor_id = p_sensor_id AND computed_at < now();

  RETURN v_n;
END
$$;

\echo [2/3] schema_meta 22
INSERT INTO schema_meta (key, value) VALUES ('schema_version', '22')
  ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
\echo [3/3] commit
COMMIT;
