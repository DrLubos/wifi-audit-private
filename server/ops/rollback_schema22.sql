-- Server schema 22 -> 21: the sorting refresh_ap_baselines() of schema 21 comes
-- back and hist_percentile_cont() goes. Same results either way. ONE
-- transaction, as the database owner, from server/:
--
--   docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 < ops/rollback_schema22.sql
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '10s';
DO $$
BEGIN
  IF (SELECT value FROM schema_meta WHERE key = 'schema_version') IS DISTINCT FROM '22' THEN
    RAISE EXCEPTION 'rollback_schema22: expected schema_version 22';
  END IF;
END $$;

CREATE OR REPLACE FUNCTION refresh_ap_baselines(
    p_sensor_id integer,
    p_min_obs   integer     DEFAULT 200,
    p_min_days  integer     DEFAULT 2,
    p_from      timestamptz DEFAULT NULL,
    p_until     timestamptz DEFAULT NULL)
RETURNS integer
LANGUAGE plpgsql AS $$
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
    SELECT o.device_key, o.ts, rssi_valid(o.rssi) AS rssi,
           rssi_is_floor(o.rssi, o.rssi_floor) AS is_floor,
           (o.ts AT TIME ZONE v_tz)::date AS obs_day
    FROM observations o
    JOIN devices d ON d.sensor_id = o.sensor_id AND d.device_key = o.device_key
    WHERE o.sensor_id = p_sensor_id
      AND d.ever_ap
      AND (o.rssi IS NOT NULL OR o.rssi_floor)
      AND (p_from  IS NULL OR o.ts >= p_from)
      AND (p_until IS NULL OR o.ts <  p_until)
      AND o.ts >= lower(v_hw) AND o.ts < upper(v_hw)
  ), stats AS (
    -- statistics over valid readings only; floors are counted, never averaged
    SELECT device_key,
           count(rssi)::integer                                  AS n_obs,
           count(*) FILTER (WHERE is_floor)::integer             AS n_floor,
           count(DISTINCT obs_day) FILTER (WHERE rssi IS NOT NULL)::integer AS n_days,
           percentile_cont(0.5)  WITHIN GROUP (ORDER BY rssi)    AS med,
           avg(rssi)                                             AS mean,
           stddev_pop(rssi)                                      AS sd,
           percentile_cont(0.05) WITHIN GROUP (ORDER BY rssi)    AS p5,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY rssi)    AS p95,
           min(ts) FILTER (WHERE rssi IS NOT NULL)               AS w_start,
           max(ts) FILTER (WHERE rssi IS NOT NULL)               AS w_end
    FROM obs
    GROUP BY device_key
    HAVING count(rssi) >= p_min_obs
       AND count(DISTINCT obs_day) FILTER (WHERE rssi IS NOT NULL) >= p_min_days
  ), mad AS (
    SELECT o.device_key,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(o.rssi - s.med)) AS mad
    FROM obs o
    JOIN stats s ON s.device_key = o.device_key
    WHERE o.rssi IS NOT NULL
    GROUP BY o.device_key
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

DROP FUNCTION hist_percentile_cont(double precision, double precision[], bigint[]);
INSERT INTO schema_meta (key, value) VALUES ('schema_version', '21')
  ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
COMMIT;
