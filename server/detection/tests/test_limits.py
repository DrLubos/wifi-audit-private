"""The detectors' limits: an option on the command line, else the setting of
the sensor's account (account_settings), else the built-in default. The whole
run() against a fake connection, no database."""

import argparse
import contextlib
import io
import json
import os
import re
import sys
import unittest
from datetime import timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))

from detection import common, deauth_flood as df, evil_twin as et, fp_audit as fa   # noqa: E402
from test_evil_twin_run import KT, EtConn, T, deviation, inv_row, meta_row            # noqa: E402
from test_run import K1, FakeConn, FakeResult                                         # noqa: E402

# what the schema gives every account, in the types the driver returns
DEFAULTS = {"deauth_min_bursts": 3, "deauth_window_s": 600,
            "evil_twin_k": 6.0, "evil_twin_min_db": 8.0, "evil_twin_guard_s": 0}
SENSOR = {"id": 1, "name": "pi-fri", "location": "FRI", "tz": "Europe/Bratislava"}


def parse(mod, argv=()):
    p = argparse.ArgumentParser()
    mod.add_arguments(p)
    return p.parse_args(list(argv))


class ResolveTest(unittest.TestCase):
    def test_deauth_flood_takes_the_accounts_limits(self):
        p = df.Params.from_args(parse(df), dict(DEFAULTS, deauth_min_bursts=5, deauth_window_s=1200))
        self.assertEqual((p.min_bursts, p.burst_window_s), (5, 1200))
        self.assertEqual(p.limits_from, {"min_bursts": "account", "burst_window_s": "account"})

    def test_evil_twin_takes_the_accounts_limits(self):
        p = et.Params.from_args(parse(et), dict(DEFAULTS, evil_twin_k=4.5, evil_twin_min_db=10.0, evil_twin_guard_s=600))
        self.assertEqual((p.k, p.floor_db, p.channel_guard_s), (4.5, 10.0, 600))
        self.assertEqual(set(p.limits_from.values()), {"account"})

    def test_an_option_on_the_command_line_wins(self):
        stored = {"deauth_min_bursts": 9, "deauth_window_s": 900, "evil_twin_k": 9.0, "evil_twin_min_db": 9.0,
                  "evil_twin_guard_s": 3600}
        p = df.Params.from_args(parse(df, ["--min-bursts", "3"]), stored)         # equal to the built-in value
        self.assertEqual((p.min_bursts, p.burst_window_s), (3, 900))
        self.assertEqual(p.limits_from, {"min_bursts": "option", "burst_window_s": "account"})
        p = et.Params.from_args(parse(et, ["--floor-db", "8", "--channel-guard", "0"]), stored)   # 0 is a value
        self.assertEqual((p.k, p.floor_db, p.channel_guard_s), (9.0, 8.0, 0))
        self.assertEqual(p.limits_from, {"k": "account", "floor_db": "option", "channel_guard_s": "option"})

    def test_the_default_settings_change_nothing(self):
        # as JSON: the evidence is byte for byte the one of a run without settings
        for mod, limits in ((df, '"min_bursts": 3, "burst_window_s": 600, '), (et, '"k": 6.0, "floor_db": 8.0, ')):
            built_in = json.dumps(mod.Params.from_args(parse(mod)).as_dict())
            self.assertIn(limits, built_in)
            for stored in (None, {}, dict.fromkeys(DEFAULTS), DEFAULTS):
                self.assertEqual(json.dumps(mod.Params.from_args(parse(mod), stored).as_dict()), built_in)

    def test_the_schema_defaults_are_the_built_in_ones(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "..", "schema.sql")) as f:
            table = f.read().split("CREATE TABLE IF NOT EXISTS account_settings (")[1].split(");\n")[0]
        for mod in (df, et):
            for name, column in mod.ACCOUNT_OPTIONS.values():
                default = re.search(r"\n\s+%s\s+\w+ NOT NULL DEFAULT ([\d.]+)," % column, table).group(1)
                self.assertEqual(float(default), getattr(mod.Params(), name), column)
                self.assertIn("st.%s" % column, common.LIMITS_SQL)

    def test_the_origin_is_not_in_the_evidence(self):
        for mod in (df, et):
            self.assertNotIn("limits_from", mod.Params.from_args(parse(mod), DEFAULTS).as_dict())


class SettingsConn:
    """run()'s statements around a fake detector connection; LIMITS = the settings
    row, None = the sensor does not exist in the join."""

    def __init__(self, inner, limits):
        self.inner, self.limits = inner, limits
        self.readings = getattr(inner, "readings", None)
        self.log, self.limits_params = [], []

    def transaction(self):
        self.log.append("begin")
        return contextlib.nullcontext()

    def close(self):
        self.log.append("close")

    def execute(self, sql, params=None):
        if sql.startswith("SET TRANSACTION READ ONLY"):
            self.log.append("read only")
            return FakeResult([])
        if "FROM sensors WHERE name" in sql or "FROM sensors ORDER BY id" in sql:
            return FakeResult([SENSOR])
        if sql is common.LIMITS_SQL:
            self.log.append("limits")
            self.limits_params.append(params)
            return FakeResult([self.limits] if self.limits is not None else [])
        return self.inner.execute(sql, params)


class RunTest(unittest.TestCase):
    def setUp(self):
        self._connect, self._stream = common.connect, et._stream_readings
        et._stream_readings = lambda conn, sql, a: iter(
            [r for r in sorted(conn.readings, key=lambda r: (r[0], r[1])) if a["scan_from"] <= r[1] < a["scan_to"]])

    def tearDown(self):
        common.connect, et._stream_readings = self._connect, self._stream

    def run_mod(self, mod, conn, argv):
        """(findings as printed by --json, the report) of one run()."""
        common.connect = lambda *a: conn
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(mod.run(parse(mod, [*argv, "--json"])), 0)
        return json.loads(out.getvalue()), err.getvalue()

    def slow_flood(self, limits, *extra):
        """A deauth frame in six consecutive polls, no Kismet alert: rule B alone."""
        start = T("2026-11-10 12:00:00")
        bursts = [dict(device_key=K1, ts=start + timedelta(seconds=30 * i), poll_ts=start + timedelta(seconds=30 * i),
                       source="last", prev=None, cur=None, since_prev_s=30, mgmt_delta=40) for i in range(6)]
        inner = FakeConn(alerts=[], bursts=bursts, baselines=lambda params: [])
        conn = SettingsConn(inner, limits)
        found, report = self.run_mod(df, conn, ["--from", "2026-11-10T11:00Z", "--to", "2026-11-10T13:00Z", *extra])
        return conn, found, report

    def test_deauth_flood_uses_the_limits_of_the_sensors_account(self):
        conn, found, report = self.slow_flood(DEFAULTS)
        self.assertEqual([f["evidence"]["bursts"]["threshold"] for f in found], [3])
        self.assertEqual(conn.log, ["begin", "read only", "limits", "begin", "close"])   # read in the read-only part
        self.assertEqual(conn.limits_params, [{"sid": 1}])
        self.assertIn("\n  limits: --min-bursts 3 (account), --burst-window 600 (account)\n", report)
        # the account asks for more bursts than the flood has: no event, nothing written
        conn, found, _ = self.slow_flood(dict(DEFAULTS, deauth_min_bursts=7))
        self.assertEqual((found, conn.inner.stored), ([], []))
        # six are enough, but not within a minute
        _, found, _ = self.slow_flood(dict(DEFAULTS, deauth_min_bursts=6))
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0]["evidence"]["params"]["min_bursts"], found[0]["evidence"]["params"]["burst_window_s"]),
                         (6, 600))
        _, found, _ = self.slow_flood(dict(DEFAULTS, deauth_min_bursts=6, deauth_window_s=60))
        self.assertEqual(found, [])

    def test_deauth_flood_option_beats_the_account(self):
        _, found, report = self.slow_flood(dict(DEFAULTS, deauth_min_bursts=7), "--min-bursts", "3", "--dry-run")
        self.assertEqual([f["evidence"]["params"]["min_bursts"] for f in found], [3])
        self.assertIn("--min-bursts 3 (option), --burst-window 600 (account)", report)

    def test_default_settings_give_the_result_of_the_explicit_defaults(self):
        def strip(found):
            for f in found:
                f["evidence"]["params"] = {k: float(v) if k == "burst_window_s" else v
                                           for k, v in f["evidence"]["params"].items()}
            return found
        _, by_account, _ = self.slow_flood(DEFAULTS, "--dry-run")
        _, no_row, _ = self.slow_flood(None, "--dry-run")
        _, by_option, _ = self.slow_flood(dict(DEFAULTS, deauth_min_bursts=50), "--min-bursts", "3",
                                          "--burst-window", "600", "--dry-run")
        self.assertEqual(by_account, no_row)
        self.assertEqual(strip(by_account), strip(by_option))

    def weaker_ap(self, limits, *extra):
        """A known AP 13 dB below its baseline (sigma 1 dB) for 15 minutes."""
        inner = EtConn([meta_row(KT, "EC:58:EA:11:11:11", True)],
                       [inv_row(KT, "EC:58:EA:11:11:11", True, "2026-11-13 00:00:00", "2026-11-14 00:00:00", 2800)],
                       deviation(KT, T("2026-11-13 10:00:00")))
        conn = SettingsConn(inner, limits)
        found, report = self.run_mod(et, conn, ["--from", "2026-11-13", "--to", "2026-11-14", *extra])
        return conn, found, report

    def test_evil_twin_uses_the_limits_of_the_sensors_account(self):
        _, found, report = self.weaker_ap(DEFAULTS)
        self.assertEqual([f["evidence"]["rssi"]["threshold"]["floor_db"] for f in found], [8.0])
        self.assertIn("\n  limits: --k 6 (account), --floor-db 8 (account), --channel-guard 0 (account)\n", report)
        for quiet in ({"evil_twin_min_db": 14.0}, {"evil_twin_k": 14.0}):      # either one above the 13 dB step
            conn, found, _ = self.weaker_ap(dict(DEFAULTS, **quiet))
            self.assertEqual((found, conn.inner.stored), ([], []), quiet)
        _, found, report = self.weaker_ap(dict(DEFAULTS, evil_twin_min_db=14.0), "--floor-db", "8", "--dry-run")
        self.assertEqual(len(found), 1)
        self.assertIn("--k 6 (account), --floor-db 8 (option)", report)

    def test_evil_twin_guard_of_the_account_reads_the_channel_changes(self):
        def changes_read(limits):
            seen = []
            execute = EtConn.execute

            def spy(conn, sql, params=None):
                if sql is et.CHANNEL_CHANGES_SQL:
                    seen.append(params)
                    return FakeResult([{"device_key": KT, "ts": T("2026-11-13 10:05:00")}])
                return execute(conn, sql, params)
            EtConn.execute = spy
            try:
                _, found, _ = self.weaker_ap(limits)
            finally:
                EtConn.execute = execute
            return len(seen), len(found)
        self.assertEqual(changes_read(DEFAULTS), (0, 1))                            # off: not even asked
        self.assertEqual(changes_read(dict(DEFAULTS, evil_twin_guard_s=3600)), (1, 0))


class FpAuditTest(unittest.TestCase):
    def test_the_audit_keeps_the_built_in_limits(self):
        # it calls from_args() without settings; only its own options move it
        class Stop(Exception):
            pass
        seen = []

        def audit(conn, sensor, frm, to, params, ks, split_at):
            seen.append(params.as_dict())
            raise Stop

        class Conn(SettingsConn):
            def execute(self, sql, params=None):
                if sql is fa.HARDWARE_CHANGES_SQL:
                    return FakeResult([])
                return super().execute(sql, params)
        conn = Conn(FakeConn(), dict(DEFAULTS, evil_twin_k=20.0, evil_twin_min_db=30.0, evil_twin_guard_s=3600))
        connect, run_audit = common.connect, fa.run_audit
        common.connect, fa.run_audit = lambda *a: conn, audit
        try:
            for argv in ([], ["--channel-guard", "3600"]):
                with self.assertRaises(Stop):
                    fa.run(parse(fa, ["--from", "2026-09-15", "--to", "2026-09-28", *argv]))
        finally:
            common.connect, fa.run_audit = connect, run_audit
        self.assertEqual(seen, [et.Params().as_dict(), et.Params(channel_guard_s=3600.0).as_dict()])
        self.assertNotIn("limits", conn.log)


if __name__ == "__main__":
    unittest.main()
