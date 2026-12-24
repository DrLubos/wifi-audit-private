"""Static checks of schema.sql and the schema-7/8/9/10/11/12/13/14 migrations (standard
library, no database):

  cd server && python3 -m unittest discover -s tests -p 'test_*.py'

- the functions and tables the migrations create are the ones schema.sql
  defines (schema 7: the band functions; schema 8: ap_load_hourly,
  ap_channel_at(), load_ap_load_samples(); schema 9: the new tables;
  schema 10: devices.ever_ap, its index and trigger, nothing reads the
  device type for the AP set any more; schema 11: the status reason and its
  constraint, the capture hardware tables, hardware-bounded baselines;
  schema 14: the live-upload tables, the polls / sensor_uploads columns,
  ingest_stage_create() / ingest_merge() / refresh_contact_periods(), and the
  importer's staging columns are the ones ingest_stage_create() creates);
- schema.sql is the complete definition, without upgrade-only statements
  (ADD COLUMN IF NOT EXISTS, DROP INDEX IF EXISTS, view-to-matview DO block);
- the newest migration sets the version schema.sql declares.
"""

import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = open(os.path.join(HERE, "..", "schema.sql"), encoding="utf-8").read()
MIGRATION = open(os.path.join(HERE, "..", "ops", "migrate_schema7.sql"), encoding="utf-8").read()
MIGRATION8 = open(os.path.join(HERE, "..", "ops", "migrate_schema8.sql"), encoding="utf-8").read()
MIGRATION9 = open(os.path.join(HERE, "..", "ops", "migrate_schema9.sql"), encoding="utf-8").read()
MIGRATION10 = open(os.path.join(HERE, "..", "ops", "migrate_schema10.sql"), encoding="utf-8").read()
MIGRATION11 = open(os.path.join(HERE, "..", "ops", "migrate_schema11.sql"), encoding="utf-8").read()
MIGRATION12 = open(os.path.join(HERE, "..", "ops", "migrate_schema12.sql"), encoding="utf-8").read()
MIGRATION13 = open(os.path.join(HERE, "..", "ops", "migrate_schema13.sql"), encoding="utf-8").read()
MIGRATION14 = open(os.path.join(HERE, "..", "ops", "migrate_schema14.sql"), encoding="utf-8").read()
ROLLBACK14 = open(os.path.join(HERE, "..", "ops", "rollback_schema14.sql"), encoding="utf-8").read()
MIGRATION15 = open(os.path.join(HERE, "..", "ops", "migrate_schema15.sql"), encoding="utf-8").read()
ROLLBACK15 = open(os.path.join(HERE, "..", "ops", "rollback_schema15.sql"), encoding="utf-8").read()
MIGRATION16 = open(os.path.join(HERE, "..", "ops", "migrate_schema16.sql"), encoding="utf-8").read()
ROLLBACK16 = open(os.path.join(HERE, "..", "ops", "rollback_schema16.sql"), encoding="utf-8").read()
MIGRATION17 = open(os.path.join(HERE, "..", "ops", "migrate_schema17.sql"), encoding="utf-8").read()
ROLLBACK17 = open(os.path.join(HERE, "..", "ops", "rollback_schema17.sql"), encoding="utf-8").read()
MIGRATION18 = open(os.path.join(HERE, "..", "ops", "migrate_schema18.sql"), encoding="utf-8").read()
ROLLBACK18 = open(os.path.join(HERE, "..", "ops", "rollback_schema18.sql"), encoding="utf-8").read()
MIGRATION19 = open(os.path.join(HERE, "..", "ops", "migrate_schema19.sql"), encoding="utf-8").read()
ROLLBACK19 = open(os.path.join(HERE, "..", "ops", "rollback_schema19.sql"), encoding="utf-8").read()
MIGRATION20 = open(os.path.join(HERE, "..", "ops", "migrate_schema20.sql"), encoding="utf-8").read()
ROLLBACK20 = open(os.path.join(HERE, "..", "ops", "rollback_schema20.sql"), encoding="utf-8").read()
MIGRATION21 = open(os.path.join(HERE, "..", "ops", "migrate_schema21.sql"), encoding="utf-8").read()
ROLLBACK21 = open(os.path.join(HERE, "..", "ops", "rollback_schema21.sql"), encoding="utf-8").read()
MIGRATION22 = open(os.path.join(HERE, "..", "ops", "migrate_schema22.sql"), encoding="utf-8").read()
ROLLBACK22 = open(os.path.join(HERE, "..", "ops", "rollback_schema22.sql"), encoding="utf-8").read()
MIGRATION23 = open(os.path.join(HERE, "..", "ops", "migrate_schema23.sql"), encoding="utf-8").read()
ROLLBACK23 = open(os.path.join(HERE, "..", "ops", "rollback_schema23.sql"), encoding="utf-8").read()
SCHEMA20_TABLES = ("sensor_discard_windows", "sensor_discarded_batches")
SCHEMA20_FUNCTIONS = ("discard_active", "discard_intervals", "sensor_excluded", "discarded_seqs", "ingest_resume",
                      "discard_close", "discard_close_expired", "discard_start", "discard_stop")
SCHEMA14_TABLES = ("sensor_tokens", "sensor_status", "sensor_heartbeats", "ingest_state",
                   "sensor_clock_boots", "sensor_seq_gaps")
SCHEMA14_FUNCTIONS = ("ingest_stage_create", "ingest_merge", "refresh_contact_periods")
SCHEMA9_TABLES = ("accounts", "account_settings", "networks", "aps", "ap_sensors", "sensor_annotations",
                  "sensor_config", "sensor_uploads", "kismet_alert_rules", "audit_log",
                  "ap_security_periods", "sensor_periods")


def function(sql, name):
    m = re.search(r"CREATE OR REPLACE FUNCTION %s\(.*?\n\$\$;" % name, sql, re.S)
    return m.group(0) if m else None


def table_body(sql, table):
    """The column/constraint list of CREATE TABLE [IF NOT EXISTS] <table> (...)."""
    m = re.search(r"CREATE TABLE (?:IF NOT EXISTS )?%s \((.*?)\);" % table, sql, re.S)
    return m.group(1) if m else None


class SchemaFiles(unittest.TestCase):
    def test_migration_band_functions_equal_schema(self):
        for name in ("band_of_channel", "band_of_freq", "ap_band"):
            self.assertIsNotNone(function(SCHEMA, name), name)
            self.assertEqual(function(MIGRATION, name), function(SCHEMA, name), name)

    def test_no_upgrade_only_statements(self):
        code = re.sub(r"--[^\n]*", "", SCHEMA)            # statements, not the version notes
        for pattern in (r"ADD COLUMN IF NOT EXISTS", r"DROP INDEX IF EXISTS", r"DROP VIEW",
                        r"main_freq_khz"):
            self.assertNotRegex(code, pattern)

    def test_migration8_equals_schema(self):
        for name in ("ap_channel_at", "load_ap_load_samples"):
            self.assertIsNotNone(function(SCHEMA, name), name)
            # schema 10 changed only the AP set (devices.ever_ap); the migration stays as it ran
            self.assertEqual(function(MIGRATION8, name), function(SCHEMA, name).replace("d.ever_ap", "d.type = 'ap'"),
                             name)
        self.assertIsNotNone(table_body(SCHEMA, "ap_load_hourly"))
        self.assertEqual(table_body(MIGRATION8, "ap_load_hourly"), table_body(SCHEMA, "ap_load_hourly"))
        self.assertIn("CREATE INDEX ap_load_hourly_hour ON ap_load_hourly (sensor_id, hour);", MIGRATION8)
        self.assertIn("ap_load_hourly_hour ON ap_load_hourly (sensor_id, hour);", SCHEMA)

    def test_migration9_tables_equal_schema(self):
        for t in SCHEMA9_TABLES:
            if t == "sensor_config":       # schema 12 changed its plan CHECK (checked here instead)
                self.assertIn("CONSTRAINT sensor_config_channel_plan_check", table_body(SCHEMA, t))
                self.assertIn("ADD CONSTRAINT sensor_config_channel_plan_check", MIGRATION12)
                continue
            if t == "sensor_annotations":  # schema 13/14 added entry kinds
                self.assertIn("CONSTRAINT sensor_annotations_kind_check", table_body(SCHEMA, t))
                self.assertIn("ADD CONSTRAINT sensor_annotations_kind_check", MIGRATION13)
                self.assertIn("ADD CONSTRAINT sensor_annotations_kind_check", MIGRATION14)
                continue
            if t == "sensor_uploads":      # schema 14 added the batch columns
                self.assertIn("CONSTRAINT sensor_uploads_batch UNIQUE", table_body(SCHEMA, t))
                continue
            if t == "account_settings":    # schema 23 added the notification columns at the end
                self.assertTrue(table_body(SCHEMA, t).startswith(table_body(MIGRATION9, t) + ","))
                continue
            self.assertIsNotNone(table_body(SCHEMA, t), t)
            self.assertEqual(table_body(MIGRATION9, t), table_body(SCHEMA, t), t)

    def test_schema9_detections_and_columns(self):
        body = re.sub(r"--[^\n]*", "", table_body(SCHEMA, "detections"))
        for col in ("kind", "status", "status_at", "status_note", "ts_end", "updated_at"):
            self.assertRegex(body, r"\n\s+%s\s" % col, col)
        for gone in ("acked", "ack_note"):
            self.assertNotRegex(body, r"\b%s\b" % gone, gone)
        # the columns the migration adds exist in the fresh definitions too
        for table, cols in (("sensor_hourly", ("capture_polls", "limited_polls")),
                            ("sensor_summary", ("last_capture_at", "last_hop_n", "last_hop_visited",
                                                "last_hop_ok")),
                            ("ap_summary", ("security", "security_label", "crypt_bits_known",
                                            "rssi_typical")),
                            ("sensors", ("account_id", "hardware"))):
            for c in cols:
                self.assertRegex(table_body(SCHEMA, table), r"\n\s+%s\s" % c, "%s.%s" % (table, c))
                self.assertIn(c, MIGRATION9, c)

    def test_version(self):
        def version(sql):
            return re.search(r"VALUES \('schema_version', '(\d+)'\)", sql).group(1)
        self.assertEqual((version(SCHEMA), version(MIGRATION23), version(MIGRATION22), version(MIGRATION21), version(MIGRATION20), version(MIGRATION19),
                          version(MIGRATION18),
                          version(MIGRATION17), version(MIGRATION16), version(MIGRATION15), version(MIGRATION14),
                          version(MIGRATION13), version(MIGRATION12), version(MIGRATION11), version(MIGRATION10),
                          version(MIGRATION9), version(MIGRATION8), version(MIGRATION)),
                         ("23", "23", "22", "21", "20", "19", "18", "17", "16", "15", "14", "13", "12", "11", "10", "9", "8", "7"))
        self.assertEqual(version(ROLLBACK23), "22")
        self.assertEqual(version(ROLLBACK22), "21")
        self.assertEqual(version(ROLLBACK21), "20")
        self.assertEqual(version(ROLLBACK20), "19")
        self.assertEqual(version(ROLLBACK14), "13")
        self.assertEqual(version(ROLLBACK15), "14")
        self.assertEqual(version(ROLLBACK16), "15")
        self.assertEqual(version(ROLLBACK17), "16")
        self.assertEqual(version(ROLLBACK18), "17")
        self.assertEqual(version(ROLLBACK19), "18")

    def test_schema11_reasons_and_hardware(self):
        body = re.sub(r"--[^\n]*", "", table_body(SCHEMA, "detections"))
        self.assertRegex(body, r"\n\s+status_reason\s+text,")
        constraint = re.search(r"CONSTRAINT detections_status_reason CHECK \((CASE status.*?END)\)(?:\);|,\n)", SCHEMA, re.S)
        self.assertIsNotNone(constraint)
        # schema 12: the migration adds the same constraint as the fresh definition
        norm = lambda t: re.sub(r"\s+", " ", t).strip()
        migrated = re.search(r"ADD CONSTRAINT detections_status_reason CHECK \((CASE status.*?END)\);", MIGRATION12, re.S)
        self.assertEqual(norm(migrated.group(1)), norm(constraint.group(1)))
        for reason in ("security_relevant", "staged_test", "expected_behaviour", "accepted_risk", "rule_defect", "artefact"):
            self.assertIn(reason, constraint.group(1))
        # every resolved branch refuses a NULL reason (a NULL CHECK passes)
        for outcome in ("confirmed", "benign", "false_positive"):
            self.assertRegex(constraint.group(1), r"WHEN '%s' THEN status_reason IS NOT NULL AND" % outcome)
        self.assertIn("'open', 'confirmed', 'benign', 'false_positive'", SCHEMA)
        self.assertNotIn("no_empty_dfs_59", SCHEMA)
        self.assertIn("ADD COLUMN status_reason text;", MIGRATION11)
        self.assertRegex(table_body(SCHEMA, "ap_baselines"), r"\n\s+hw_from\s+timestamptz,")
        self.assertIn("ALTER TABLE ap_baselines ADD COLUMN hw_from timestamptz;", MIGRATION11)
        # a baseline is learned inside one hardware period; the merge keeps the reason
        rab = function(SCHEMA, "refresh_ap_baselines")
        self.assertIn("o.ts >= lower(v_hw) AND o.ts < upper(v_hw)", rab)
        self.assertIn("status_reason = v_reason", function(SCHEMA, "merge_duplicate_kismet_events"))

    def test_schema13_no_antenna_catalog(self):
        code = re.sub(r"--[^\n]*", "", SCHEMA)
        # the catalog and the attachment history are gone from the fresh definition ...
        for gone in ("capture_hardware", "sensor_hardware", "antenna"):
            self.assertNotIn(gone, code, gone)
        # ... and the migration drops them
        for stmt in ("DROP TABLE sensor_hardware;", "DROP TABLE capture_hardware;", "DROP FUNCTION sensor_hardware_kinds();"):
            self.assertIn(stmt, MIGRATION13)
        # the adapter record: the same table as in the fresh definition
        self.assertIsNotNone(table_body(SCHEMA, "sensor_adapters"))
        self.assertEqual(table_body(MIGRATION13, "sensor_adapters"), table_body(SCHEMA, "sensor_adapters"))
        # the boundary is the history entry kind, in the table and in the migration
        self.assertIn("'hardware_change'", table_body(SCHEMA, "sensor_annotations"))
        self.assertIn("'hardware_change'", MIGRATION13)
        # hardware_period() is the same function in both and reads the entries
        hp = function(SCHEMA, "hardware_period")
        self.assertEqual(hp, function(MIGRATION13, "hardware_period"))
        self.assertIn("a.kind = 'hardware_change'", hp)
        self.assertNotIn("sensor_hardware", hp)

    def test_schema10_ever_ap(self):
        body = re.sub(r"--[^\n]*", "", table_body(SCHEMA, "devices"))
        self.assertRegex(body, r"\n\s+ever_ap\s+boolean NOT NULL DEFAULT false,")
        self.assertIn("ADD COLUMN ever_ap boolean NOT NULL DEFAULT false;", MIGRATION10)
        index = "devices_ever_ap ON devices (sensor_id, device_key) WHERE ever_ap;"
        self.assertIn("CREATE INDEX IF NOT EXISTS " + index.replace("devices_ever_ap", "devices_ever_ap  "), SCHEMA)
        self.assertIn("CREATE INDEX " + index, MIGRATION10)
        self.assertIn("CREATE OR REPLACE TRIGGER devices_ever_ap BEFORE INSERT OR UPDATE ON devices", SCHEMA)
        # the AP set is ever_ap everywhere; the type is read only by the trigger
        code = re.sub(r"--[^\n]*", "", SCHEMA)
        self.assertEqual(re.findall(r"type = 'ap'", code), ["type = 'ap'"])
        # schema 14: the rule is ap_evidence(), shared with the live ingest's client filter
        self.assertIn("ap_evidence(NEW.type, NEW.ssid, NEW.crypt, NEW.adv_channel)", function(SCHEMA, "devices_ever_ap"))
        self.assertIn("p_type = 'ap'", function(SCHEMA, "ap_evidence"))

    def test_observations_definition_matches_the_migration(self):
        def cols(sql, table):
            sql = re.sub(r"--[^\n]*", "", sql)
            start = re.search(r"CREATE TABLE (?:IF NOT EXISTS )?%s \(" % table, sql).end()
            body = sql[start:sql.index(";", start)]
            return re.findall(r"^\s+(\w+)\s+(timestamptz|bigint|integer|smallint|boolean|text)\b",
                              body, re.M)
        self.assertEqual(cols(SCHEMA, "observations"), cols(MIGRATION, "observations_new"))
        self.assertEqual([c for c, _ in cols(SCHEMA, "observations")],
                         ["ts", "pk_total", "pk_data", "bss_timestamp", "disconnects_last",
                          "sensor_id", "disconnects", "rssi", "rssi_floor", "device_key"])

    def test_schema14_tables_and_functions_equal_schema(self):
        for t in SCHEMA14_TABLES:
            self.assertIsNotNone(table_body(SCHEMA, t), t)
            # the columns schemas 18 and 21 added by ALTER (the last comment block of the body)
            body = re.sub(r",\n  -- schema (?:18|21):.*\Z", "", table_body(SCHEMA, t), flags=re.S)
            self.assertEqual(table_body(MIGRATION14, t), body, t)
            self.assertIn("DROP TABLE %s;" % t, ROLLBACK14, t)
        for name in SCHEMA14_FUNCTIONS:
            self.assertIsNotNone(function(SCHEMA, name), name)
            # the newest migration that (re)defines it carries schema.sql's text
            newest = next(m for m in (MIGRATION20, MIGRATION18, MIGRATION14) if function(m, name))
            self.assertEqual(function(newest, name), function(SCHEMA, name), name)
            self.assertIn("DROP FUNCTION %s(" % name, ROLLBACK14, name)

    def test_schema14_columns(self):
        for table, cols in (("polls", ("seq", "received_at", "ts_offset_s")),
                            ("sensor_uploads", ("buffer_id", "batch_seq", "sent_at", "attempt", "replays",
                                                "bytes", "duration_ms"))):
            body = re.sub(r"--[^\n]*", "", table_body(SCHEMA, table))
            for c in cols:
                self.assertRegex(body, r"\n\s+%s\s" % c, "%s.%s" % (table, c))
                self.assertRegex(MIGRATION14, r"ADD COLUMN %s\b" % c, "%s.%s" % (table, c))
                self.assertRegex(ROLLBACK14, r"DROP COLUMN %s\b" % c, "%s.%s" % (table, c))
        for kind in ("'lost'", "'unreachable'"):
            self.assertIn(kind, table_body(SCHEMA, "sensor_annotations"))
            self.assertIn(kind, MIGRATION14)

    def test_schema14_merge_is_the_only_writer_of_the_staged_tables(self):
        merge = function(SCHEMA, "ingest_merge")
        for t in ("devices", "polls", "device_config_history", "observations", "ap_load_hourly",
                  "device_freq_hist", "associations", "client_bssids", "probes", "alerts"):
            self.assertRegex(merge, r"INSERT INTO %s\b" % t, t)
        # the AP set of the time series is ever_ap, never the device type
        self.assertNotIn("type = 'ap'", re.sub(r"--[^\n]*", "", merge))
        self.assertIn("load_ap_load_samples(p_sensor_id)", merge)
        # live ingest never writes client data, whatever is staged
        self.assertIn("p_via = 'snapshot'", merge)
        # a newer row without a configuration-change time keeps the stored one (N9)
        self.assertIn("coalesce(EXCLUDED.config_changed_at, devices.config_changed_at)", merge)
        # polls record when the server stored them
        self.assertIn("received_at", merge)
        # session staging tables: created once per connection, emptied by every commit
        stage = function(SCHEMA, "ingest_stage_create")
        self.assertEqual(stage.count("CREATE TEMP TABLE IF NOT EXISTS"), 11)
        self.assertEqual(stage.count("ON COMMIT DELETE ROWS"), 11)

    def test_importer_stages_the_columns_ingest_stage_create_creates(self):
        import sys
        sys.path.insert(0, os.path.join(HERE, "..", "seed"))
        import import_snapshot as imp
        stages = stage_tables(function(SCHEMA, "ingest_stage_create"))
        for spec in imp.TABLES:
            cols = [c[0] for c in spec["stage"]]
            self.assertIn(spec["name"], stages, spec["name"])
            self.assertTrue(set(cols) <= set(stages[spec["name"]]),
                            "%s: %s not in %s" % (spec["name"], cols, stages[spec["name"]]))

    def test_load_samples_stage_matches_the_loader(self):
        stages = stage_tables(function(SCHEMA, "ingest_stage_create"))
        self.assertEqual(stages["load_samples"], ["ts", "device_key", "n_clients", "qbss_stations", "util_pct"])


class Schema15(unittest.TestCase):
    """The incremental refresh (live upload N8): ap_config_changes a table
    filled per AP from the rules view; the migration carries the same
    definitions; the rollback rebuilds the schema-14 materialized view from the
    same rules."""

    def view(self, sql):
        return re.search(r"CREATE OR REPLACE VIEW ap_config_changes_v AS\n.*?new_val <> val;", sql, re.S).group(0)

    def test_table_view_and_functions_equal_the_migration(self):
        self.assertEqual(table_body(MIGRATION15, "ap_config_changes_t"), table_body(SCHEMA, "ap_config_changes"))
        self.assertEqual(self.view(MIGRATION15), self.view(SCHEMA))
        for name in ("refresh_config_changes", "refresh_security_periods", "refresh_rollups"):
            self.assertIsNotNone(function(SCHEMA, name), name)
            self.assertEqual(function(MIGRATION15, name), function(SCHEMA, name), name)

    def test_no_materialized_view_left(self):
        code = re.sub(r"--[^\n]*", "", SCHEMA)
        self.assertNotIn("MATERIALIZED VIEW", code)
        self.assertNotIn("REFRESH MATERIALIZED", code)
        self.assertIn("DROP MATERIALIZED VIEW ap_config_changes;", MIGRATION15)
        self.assertIn("CREATE MATERIALIZED VIEW ap_config_changes AS", ROLLBACK15)

    def test_rules_are_the_same_as_schema_14s(self):
        rules = self.view(SCHEMA).split("AS\n", 1)[1].rstrip(";")
        self.assertIn(rules, ROLLBACK15)

    def test_refresh_is_incremental(self):
        rr = function(SCHEMA, "refresh_rollups")
        self.assertIn("PERFORM refresh_config_changes(p_sensor_id, ARRAY(", rr)
        self.assertIn("WHERE h.sensor_id = p_sensor_id AND h.ts >= v_from));", rr)   # APs with new history only
        self.assertIn("o.device_key = ANY (v_new_keys)", rr)                          # new APs by key
        self.assertIn("WHERE o.sensor_id = p_sensor_id AND o.ts >= v_from", rr)       # one constant bound
        self.assertNotIn("o.ts >= a.since", rr)
        for name in ("refresh_rollups", "refresh_security_periods"):
            body = function(SCHEMA, name)
            # the security functions only inside the per-distinct-input CTE
            self.assertEqual(body.count("security_level("), 1, name)
            self.assertIn("sec AS MATERIALIZED", body, name)

    def test_fixture_tests_build_the_table(self):
        for t in ("ap_config_changes_test", "ap_channel_at_test", "events_test", "refresh_rollups_test"):
            text = open(os.path.join(HERE, "sql", t + ".sql"), encoding="utf-8").read()
            self.assertNotIn("REFRESH MATERIALIZED", text, t)
            self.assertIn("pg_get_viewdef('public.ap_config_changes_v'::regclass)", text, t)


class Schema16(unittest.TestCase):
    def test_refresh_runs_same_in_migration_and_schema(self):
        self.assertIsNotNone(table_body(SCHEMA, "refresh_runs"))
        self.assertEqual(table_body(MIGRATION16, "refresh_runs"), table_body(SCHEMA, "refresh_runs"))
        self.assertIn("CREATE INDEX refresh_runs_started ON refresh_runs (started_at);", MIGRATION16)
        self.assertIn("CREATE INDEX IF NOT EXISTS refresh_runs_started ON refresh_runs (started_at);", SCHEMA)
        self.assertIn("DROP TABLE refresh_runs;", ROLLBACK16)

    def test_refresher_steps_match_the_check(self):
        refresher = open(os.path.join(HERE, "..", "api", "app", "refresher.py"), encoding="utf-8").read()
        steps = re.search(r"CHECK \(step IN \(([^)]*)\)\)", table_body(SCHEMA, "refresh_runs")).group(1)
        for step in re.findall(r"'(\w+)'", steps):
            self.assertIn('"%s"' % step, refresher, step)


class Schema17(unittest.TestCase):
    @staticmethod
    def check(sql):
        return re.search(r"ADD CONSTRAINT detections_status_cause CHECK \((CASE.*?END)\);|"
                         r"CONSTRAINT detections_status_cause CHECK \((CASE.*?END)\)\);", sql, re.S)

    def test_cause_column_and_constraint_same_in_migration_and_schema(self):
        self.assertRegex(re.sub(r"--[^\n]*", "", table_body(SCHEMA, "detections")), r"\n\s+status_cause\s+text,")
        self.assertIn("ALTER TABLE detections ADD COLUMN status_cause text;", MIGRATION17)
        m, s = self.check(MIGRATION19), self.check(SCHEMA)       # the newest migration that sets the constraint
        self.assertIsNotNone(m)
        self.assertIsNotNone(s)
        self.assertEqual(" ".join((m.group(1) or m.group(2)).split()), " ".join((s.group(1) or s.group(2)).split()))
        self.assertIn("DROP COLUMN status_cause;", ROLLBACK17)

    def test_frontend_cause_list_equals_the_api(self):
        api = open(os.path.join(HERE, "..", "api", "app", "v2", "writes.py"), encoding="utf-8").read()
        js = open(os.path.join(HERE, "..", "frontend", "src", "pages", "events", "events.js"), encoding="utf-8").read()
        api_keys = re.findall(r'^\s+\("(\w+)", "', api[api.index("CAUSES = ("):api.index("CAUSE_KEYS")], re.M)
        block = js[js.index("export const CAUSES = ["):]
        block = block[:block.index("];")]
        self.assertEqual(re.findall(r'\["(\w+)", "', block), api_keys)
        self.assertEqual(len(api_keys), 12)
        self.assertIn("duplicate", api_keys)                                  # schema 19


class Schema18(unittest.TestCase):
    def test_new_table_same_in_migration_and_schema(self):
        self.assertEqual(table_body(MIGRATION18, "sensor_config_attempts"), table_body(SCHEMA, "sensor_config_attempts"))
        self.assertIn("DROP TABLE sensor_config_attempts;", ROLLBACK18)

    def test_columns(self):
        for table, cols in (("sensor_config", ("sha256", "delivered_at", "refused_at", "refused_reason")),
                            ("sensor_status", ("capabilities", "capabilities_at")), ("polls", ("config_version",))):
            body = re.sub(r"--[^\n]*", "", table_body(SCHEMA, table))
            for c in cols:
                self.assertRegex(body, r"\n\s+%s\s" % c, "%s.%s" % (table, c))
                self.assertRegex(MIGRATION18, r"ADD COLUMN %s\b" % c, "%s.%s" % (table, c))
                self.assertRegex(ROLLBACK18, r"DROP COLUMN %s\b" % c, "%s.%s" % (table, c))
        self.assertIn("config_version", function(MIGRATION18, "ingest_merge"))
        # the duplicate merge carries the label's cause (schema 17), deployed with 18
        self.assertEqual(function(MIGRATION18, "merge_duplicate_kismet_events"),
                         function(SCHEMA, "merge_duplicate_kismet_events"))
        self.assertIn("status_cause = v_cause", function(SCHEMA, "merge_duplicate_kismet_events"))
        self.assertIn("CREATE INDEX polls_seq ON polls (sensor_id, seq);", MIGRATION18)


def stage_tables(fn):
    """{name: [columns]} of the CREATE TEMP TABLE statements of ingest_stage_create()."""
    out = {}
    for name, body in re.findall(r"CREATE TEMP TABLE IF NOT EXISTS stage_(\w+) \((.*?)\) ON COMMIT", fn, re.S):
        out[name] = [c.strip().split()[0] for c in body.split(",") if c.strip()]
    return out


class Schema23(unittest.TestCase):
    """Sign-in: the tables, the first user and the notification settings are the
    same in schema.sql and the migration; the rollback removes them."""

    def test_same_in_schema_and_migration(self):
        for t in ("users", "sessions"):
            self.assertIsNotNone(table_body(SCHEMA, t), t)
            self.assertEqual(table_body(MIGRATION23, t), table_body(SCHEMA, t), t)
            self.assertIn("DROP TABLE %s;" % t, ROLLBACK23)
        for c in ("notify_emails", "notify_disk_min_gb"):
            of_schema, of_migration = (re.search(r"%s\s+(\w[^\n]*NOT NULL DEFAULT [^\n]*CHECK \(.*\))[,;)]" % c, sql)
                                       for sql in (SCHEMA, MIGRATION23))
            self.assertEqual(of_schema.group(1).rstrip(")"), of_migration.group(1).rstrip(")"), c)
            self.assertIn("DROP COLUMN %s" % c, ROLLBACK23)

    def test_the_default_user_only_while_there_is_none(self):
        a, b = (re.findall(r"INSERT INTO users .*?;", sql, re.S) for sql in (SCHEMA, MIGRATION23))
        self.assertEqual((len(a), a), (1, b))
        self.assertIn("WHERE NOT EXISTS (SELECT 1 FROM users)", a[0])


if __name__ == "__main__":
    unittest.main()


class Schema20(unittest.TestCase):
    """Discard mode (docs/discard-mode.md): the migration carries schema.sql's
    tables and functions, the rollback drops them, the annotation kind."""

    def test_tables_functions_and_rollback(self):
        for name in SCHEMA20_TABLES:
            self.assertIsNotNone(table_body(SCHEMA, name), name)
            self.assertEqual(table_body(MIGRATION20, name), table_body(SCHEMA, name), name)
            self.assertIn("DROP TABLE %s;" % name, ROLLBACK20, name)
        for name in SCHEMA20_FUNCTIONS + ("refresh_sensor_periods", "ingest_merge"):
            self.assertIsNotNone(function(SCHEMA, name), name)
            self.assertEqual(function(MIGRATION20, name), function(SCHEMA, name), name)
        for name in SCHEMA20_FUNCTIONS:
            self.assertIn("DROP FUNCTION %s(" % name, ROLLBACK20, name)
        self.assertIn("DROP VIEW discard_window_totals;", ROLLBACK20)
        self.assertIn("'excluded'", table_body(SCHEMA, "sensor_annotations"))
        self.assertIn("'excluded'", MIGRATION20)
        self.assertNotIn("'excluded'", ROLLBACK20.split("ADD CONSTRAINT sensor_annotations_kind_check", 1)[1])

    def test_every_reader_of_the_periods_and_the_merge_knows_the_windows(self):
        self.assertIn("sensor_excluded(p_sensor_id)", function(SCHEMA, "refresh_sensor_periods"))
        self.assertIn("discard_intervals(p_sensor_id)", function(SCHEMA, "ingest_merge"))
        self.assertIn("'excluded', v_excluded", function(SCHEMA, "ingest_merge"))
        # the fixture tests that run these functions copy the windows' tables (else they would read the live ones)
        for t in ("events_test", "refresh_rollups_test", "ingest_merge_test", "discard_test"):
            src = open(os.path.join(HERE, "sql", t + ".sql"), encoding="utf-8").read()
            self.assertIn("'sensor_discard_windows', 'sensor_discarded_batches'", src, t)


class Schema21(unittest.TestCase):
    """The dirty mark a refresh has taken is kept in ingest_state: the
    migration adds schema.sql's two columns, the rollback puts a taken mark
    back before it drops them, and the refresher uses them."""

    COLS = ("taken_from", "taken_since")

    def test_columns_in_schema_migration_and_rollback(self):
        body = re.sub(r"--[^\n]*", "", table_body(SCHEMA, "ingest_state"))
        for c in self.COLS:
            self.assertRegex(body, r"\n\s+%s\s+timestamptz" % c, c)
            self.assertRegex(MIGRATION21, r"ADD COLUMN %s timestamptz\b" % c, c)
            self.assertRegex(ROLLBACK21, r"DROP COLUMN %s\b" % c, c)
        # nothing but the two columns and the version: no table, function or data statement
        # (the version row's "ON CONFLICT ... DO UPDATE" aside)
        code = re.sub(r"--[^\n]*", "", MIGRATION21).replace("DO UPDATE SET value", "")
        self.assertEqual(re.findall(r"\b(CREATE|DROP|UPDATE|DELETE|ALTER TABLE \w+)\b", code), ["ALTER TABLE ingest_state"])

    def test_rollback_keeps_a_taken_mark(self):
        put_back = ROLLBACK21.index("dirty_from = least(dirty_from, taken_from)")
        self.assertLess(put_back, ROLLBACK21.index("DROP COLUMN taken_from"))
        self.assertIn("dirty_since = least(dirty_since, taken_since)", ROLLBACK21)

    def test_the_fixture_test_runs_the_refreshers_own_statements(self):
        import ast
        src = open(os.path.join(HERE, "..", "api", "app", "refresher.py"), encoding="utf-8").read()
        consts = {n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse(src).body
                  if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "").startswith("SQL_")}
        self.assertEqual(sorted(consts), ["SQL_MARK_DONE", "SQL_RESTORE_TAKEN", "SQL_TAKE_MARK"])
        fixture = open(os.path.join(HERE, "sql", "refresher_marks_test.sql"), encoding="utf-8").read()
        flat = " ".join(re.sub(r"--[^\n]*", "", fixture).split())
        for name, stmt in consts.items():
            self.assertIn(" ".join(stmt.replace("%s", "1").split()), flat, name)
            self.assertEqual(src.count(name), 2, name)          # defined once, executed once
        self.assertIn("least(i.taken_from, o.dirty_from)", consts["SQL_TAKE_MARK"])
        self.assertIn("dirty_from = least(dirty_from, taken_from)", consts["SQL_RESTORE_TAKEN"])
        # every writer of the mark names its columns, so the new ones never shift a value
        for name, sql in (("schema.sql", SCHEMA), ("migrate_schema20.sql", MIGRATION20)):
            self.assertIn("INSERT INTO ingest_state AS i (sensor_id, dirty_from, dirty_since, dirty_at)", sql, name)


class Schema22(unittest.TestCase):
    """refresh_ap_baselines() reads from a histogram: the migration carries the
    two functions schema.sql defines, the rollback brings the sorting form back
    and drops the helper, and nothing in the migration touches a table."""

    def test_functions_in_schema_equal_the_migration(self):
        for name in ("hist_percentile_cont", "refresh_ap_baselines"):
            self.assertIsNotNone(function(SCHEMA, name), name)
            self.assertEqual(function(MIGRATION22, name), function(SCHEMA, name), name)

    def test_migration_changes_only_the_two_functions_and_the_version(self):
        code = re.sub(r"--[^\n]*", "", MIGRATION22).replace("DO UPDATE SET value", "")
        self.assertEqual(sorted(re.findall(r"\b(CREATE OR REPLACE FUNCTION \w+|DROP|ALTER|DELETE|TRUNCATE)\b", code)),
                         ["CREATE OR REPLACE FUNCTION hist_percentile_cont",
                          "CREATE OR REPLACE FUNCTION refresh_ap_baselines"])

    def test_the_new_function_does_not_sort_readings(self):
        body = function(SCHEMA, "refresh_ap_baselines")
        self.assertNotIn("percentile_cont", body.replace("hist_percentile_cont", ""))
        self.assertIn("hist_percentile_cont(0.5", body)

    def test_rollback_restores_the_sorting_form_and_drops_the_helper(self):
        old = function(ROLLBACK22, "refresh_ap_baselines")
        self.assertIsNotNone(old)
        self.assertIn("percentile_cont(0.5)  WITHIN GROUP (ORDER BY rssi)", old)
        self.assertNotIn("hist_percentile_cont", old)
        self.assertIn("DROP FUNCTION hist_percentile_cont(double precision, double precision[], bigint[])", ROLLBACK22)
        self.assertLess(ROLLBACK22.index("CREATE OR REPLACE FUNCTION refresh_ap_baselines"),
                        ROLLBACK22.index("DROP FUNCTION hist_percentile_cont"))

    def test_the_fixture_test_exists_and_the_migration_script_runs_it(self):
        fixture = open(os.path.join(HERE, "sql", "baseline_hist_test.sql"), encoding="utf-8").read()
        self.assertIn("baseline_hist: PASS", fixture)
        self.assertIn("hist_percentile_cont", fixture)
        script = open(os.path.join(HERE, "..", "ops", "migrate_schema22.sh"), encoding="utf-8").read()
        self.assertIn("tests/sql/*_test.sql", script)
