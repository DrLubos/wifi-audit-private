"""The refresher's dirty-mark handling (app/refresher.py) against a fake
connection: a refresh that does not finish - it fails, its connection dies
(Postgres restarting after a crash) or the refresher itself dies with it -
must not lose the mark it took: the mark waits in ingest_state.taken_from
(schema 21) and the next round puts it back. Standard library only - psycopg
is stubbed."""

import os
import sys
import types
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

if "psycopg" not in sys.modules:
    try:
        import psycopg  # noqa: F401
    except ImportError:
        stub = types.ModuleType("psycopg")
        stub.Error = type("Error", (Exception,), {})
        stub.errors = types.ModuleType("psycopg.errors")
        stub.errors.UndefinedTable = type("UndefinedTable", (stub.Error,), {})
        stub.errors.UndefinedFunction = type("UndefinedFunction", (stub.Error,), {})
        stub.connect = None
        rows = types.ModuleType("psycopg.rows")
        rows.dict_row = None
        stub.rows = rows
        sys.modules["psycopg"], sys.modules["psycopg.rows"] = stub, rows

import psycopg  # noqa: E402

from app import refresher  # noqa: E402

T1 = datetime(2026, 10, 17, 21, 10, tzinfo=timezone.utc)
T2 = datetime(2026, 10, 17, 21, 20, tzinfo=timezone.utc)


class Result:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class FakeConn:
    """ingest_state as two dicts (dirty_from, taken_from per sensor);
    refresh_rollups() fails (and closes) on demand. `sql` keeps the order of
    the statements on ingest_state and of the refreshes."""

    def __init__(self, marks, fail=False, taken=None):
        self.marks, self.fail, self.closed, self.refreshed, self.runs = dict(marks), fail, False, [], []
        self.taken = dict(taken or {})
        self.no_table = False
        self.sql = []

    def execute(self, sql, params=(), prepare=None):
        if self.closed:
            raise psycopg.Error("closed")
        if sql.startswith("SELECT i.sensor_id"):
            return Result([{"sensor_id": s, "name": "s%d" % s, "dirty_from": f, "dirty_at": f, "dirty_since": f}
                           for s, f in sorted(self.marks.items()) if f is not None])
        if sql.startswith("UPDATE ingest_state SET dirty_from = least(dirty_from, taken_from)"):
            self.sql.append("restore")
            out = []
            for sid, t in sorted(self.taken.items()):
                if t is None:
                    continue
                cur = self.marks.get(sid)
                self.marks[sid] = t if cur is None else min(cur, t)
                self.taken[sid] = None
                out.append({"sensor_id": sid, "dirty_from": self.marks[sid]})
            return Result(out)
        if sql.startswith("UPDATE ingest_state i SET taken_from = least(i.taken_from, o.dirty_from)"):
            self.sql.append("take")
            f = self.marks.get(params[0])
            if f is None:
                return Result([])
            old = self.taken.get(params[0])
            f = f if old is None else min(old, f)
            self.marks[params[0]], self.taken[params[0]] = None, f
            return Result([{"dirty_from": f, "dirty_since": f}])
        if sql.startswith("UPDATE ingest_state SET taken_from = NULL"):
            self.sql.append("done")
            self.taken[params[0]] = None
            return Result([])
        if sql.startswith("SELECT * FROM refresh_rollups"):
            self.sql.append("refresh")
            if self.fail:
                self.closed = True
                raise psycopg.Error("server closed the connection unexpectedly")
            self.refreshed.append(params)
            return Result([{"ap_hours": 1, "sensor_hours": 1}])
        if "refresh_contact_periods" in sql:
            return Result([{"sensor_id": 1, "gaps": 0}])
        if "discard_close_expired" in sql:          # discard mode's auto-expiry (schema 20)
            return Result([])
        if sql.startswith("INSERT INTO refresh_runs"):
            if self.no_table:
                raise psycopg.errors.UndefinedTable("relation refresh_runs does not exist")
            cols = sql.split("(", 1)[1].split(")", 1)[0].replace(" ", "").split(",")
            self.runs.append(dict(zip(cols, params)))
            return Result([])
        raise AssertionError(sql)


class DirtyMarks(unittest.TestCase):
    def setUp(self):
        refresher._recording = True
        self._baselines, refresher.BASELINES = refresher.BASELINES, False

    def tearDown(self):
        refresher.BASELINES = self._baselines

    def test_a_refresh_takes_the_mark_and_gives_it_up_only_when_done(self):
        conn = FakeConn({1: T1})
        refresher.round_once(conn, {})
        self.assertEqual(conn.sql, ["restore", "take", "refresh", "done"])
        self.assertEqual(conn.refreshed, [(1, T1)])
        self.assertEqual((conn.marks, conn.taken), ({1: None}, {1: None}))

    def test_mark_survives_a_dead_connection(self):
        dead = FakeConn({1: T1}, fail=True)
        with self.assertRaises(psycopg.Error):
            refresher.round_once(dead, {})
        self.assertEqual((dead.marks, dead.taken), ({1: None}, {1: T1}))    # in the table, not in memory
        fresh = FakeConn({1: T2}, taken=dead.taken)   # an ingest marked a later window meanwhile
        refresher.round_once(fresh, {})
        self.assertEqual(fresh.refreshed, [(1, T1)])  # the earlier, unfinished window is refreshed
        self.assertEqual([(r["step"], r["ok"]) for r in fresh.runs], [("rollups", True), ("contact_periods", True)])
        self.assertEqual(fresh.runs[0]["refresh_from"], T1)
        self.assertEqual(fresh.runs[0]["sensor_id"], 1)
        self.assertEqual((fresh.marks, fresh.taken), ({1: None}, {1: None}))

    def test_mark_survives_a_dead_refresher(self):
        # the refresher was killed between taking the mark and the end of the
        # refresh (the stack restarted, the box rebooted) and no ingest came
        # since: a new process knows nothing, the table does
        conn = FakeConn({1: None}, taken={1: T1})
        refresher.round_once(conn, {})
        self.assertEqual(conn.refreshed, [(1, T1)])
        self.assertEqual((conn.marks, conn.taken), ({1: None}, {1: None}))

    def test_the_earliest_of_an_unfinished_mark_and_a_new_one_wins(self):
        for dirty, taken, want in ((T2, T1, T1), (T1, T2, T1)):
            conn = FakeConn({1: dirty}, taken={1: taken})
            refresher.round_once(conn, {})
            self.assertEqual(conn.refreshed, [(1, want)], (dirty, taken))
            self.assertEqual((conn.marks, conn.taken), ({1: None}, {1: None}))

    def test_restore_on_a_live_connection(self):
        conn = FakeConn({1: T1}, fail=True)
        conn.closed = False

        def fail_but_stay_open(sql, params=(), prepare=None, _orig=conn.execute):
            if sql.startswith("SELECT * FROM refresh_rollups"):
                raise psycopg.Error("canceling statement")
            return _orig(sql, params, prepare)
        conn.execute = fail_but_stay_open
        with self.assertRaises(psycopg.Error):
            refresher.round_once(conn, {})
        self.assertEqual((conn.marks, conn.taken), ({1: T1}, {1: None}))    # back at once, not a round later

    def test_a_lost_last_statement_costs_one_more_refresh_not_the_window(self):
        conn = FakeConn({1: T1})

        def die_at_done(sql, params=(), prepare=None, _orig=conn.execute):
            if sql.startswith("UPDATE ingest_state SET taken_from = NULL"):
                conn.closed = True
                raise psycopg.Error("server closed the connection unexpectedly")
            return _orig(sql, params, prepare)
        conn.execute = die_at_done
        with self.assertRaises(psycopg.Error):
            refresher.round_once(conn, {})
        self.assertEqual(conn.taken, {1: T1})
        again = FakeConn(conn.marks, taken=conn.taken)
        refresher.round_once(again, {})
        self.assertEqual(again.refreshed, [(1, T1)])


class Recording(unittest.TestCase):
    def setUp(self):
        refresher._recording = True
        self._baselines, refresher.BASELINES = refresher.BASELINES, False

    def tearDown(self):
        refresher.BASELINES = self._baselines
        refresher._recording = True

    def test_failed_refresh_is_recorded(self):
        conn = FakeConn({1: T1})

        def fail_but_stay_open(sql, params=(), prepare=None, _orig=conn.execute):
            if sql.startswith("SELECT * FROM refresh_rollups"):
                raise psycopg.Error("canceling statement due to statement timeout")
            return _orig(sql, params, prepare)
        conn.execute = fail_but_stay_open
        with self.assertRaises(psycopg.Error):
            refresher.round_once(conn, {})
        self.assertEqual(len(conn.runs), 1)
        self.assertEqual((conn.runs[0]["step"], conn.runs[0]["ok"]), ("rollups", False))
        self.assertIn("statement timeout", conn.runs[0]["error"])

    def test_missing_table_turns_recording_off(self):
        conn = FakeConn({1: T1})
        conn.no_table = True
        refresher.round_once(conn, {})           # the refresh itself goes on
        self.assertEqual(conn.refreshed, [(1, T1)])
        self.assertFalse(refresher._recording)
        conn.no_table = False
        refresher.round_once(conn, {})
        self.assertEqual(conn.runs, [])          # stays off until the next start

    def test_round_row(self):
        conn = FakeConn({})
        refresher.record(conn, "round", T2, 3.14159, next_in_s=56.9)
        self.assertEqual(conn.runs, [{"started_at": T2, "step": "round", "sensor_id": None, "duration_s": 3.142,
                                      "ok": True, "refresh_from": None, "waited_s": None, "ap_hours": None,
                                      "sensor_hours": None, "gaps": None, "baselines": None, "next_in_s": 56.9,
                                      "error": None}])


class BaselineConn(FakeConn):
    """FakeConn that also answers the nightly baseline: the sensors query and
    refresh_ap_baselines(), which raises a statement error (the connection
    stays open) while `baseline_error` is set."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.baseline_error, self.baseline_calls = None, 0

    def execute(self, sql, params=(), prepare=None):
        if "FROM sensors s JOIN accounts a" in sql and "last_run" in sql:
            return Result([{"id": 1, "name": "pi-test", "tz": "Europe/Bratislava", "last_run": None}])
        if sql.startswith("SELECT refresh_ap_baselines"):
            self.baseline_calls += 1
            if self.baseline_error:
                raise self.baseline_error
            return Result([{"n": 202}])
        return super().execute(sql, params, prepare)


class Baselines(unittest.TestCase):
    """The nightly baseline (step 4): once a local day; a statement that fails
    (a full disk on 2026-12-20: gigabytes of temporary files, dead after
    minutes, retried every 30 s for hours) is logged, recorded and left for an
    hour - the rollups behind it go on every round."""

    NOON = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)      # 13:00 in Bratislava, past 03:30

    def setUp(self):
        refresher._recording = True
        refresher._baseline_retry_at.clear()
        self._now, refresher.rs.utc_now = refresher.rs.utc_now, lambda: self.NOON

    def tearDown(self):
        refresher.rs.utc_now = self._now
        refresher._baseline_retry_at.clear()

    def test_it_runs_once_a_day_and_is_recorded(self):
        conn, dates = BaselineConn({1: None}), {}
        refresher.round_once(conn, dates)
        refresher.round_once(conn, dates)
        self.assertEqual(conn.baseline_calls, 1)
        self.assertEqual(dates, {1: "2026-12-20"})
        self.assertEqual([(r["step"], r["ok"], r["baselines"]) for r in conn.runs if r["step"] == "ap_baselines"],
                         [("ap_baselines", True, 202)])

    def test_a_failing_statement_does_not_stop_the_round_and_waits_an_hour(self):
        conn, dates = BaselineConn({1: T1}), {}
        conn.baseline_error = psycopg.Error("could not write to file \"base/pgsql_tmp/x\": No space left on device\nCONTEXT: ...")
        refresher.round_once(conn, dates)                      # does not raise
        self.assertEqual(conn.refreshed, [(1, T1)])           # the rollups of the same round were done
        self.assertEqual(dates, {})                           # today is still due
        failed = [r for r in conn.runs if r["step"] == "ap_baselines"]
        self.assertEqual((len(failed), failed[0]["ok"]), (1, False))
        self.assertIn("No space left on device", failed[0]["error"])
        self.assertNotIn("CONTEXT", failed[0]["error"])       # the first line only
        conn.marks[1] = T2
        refresher.round_once(conn, dates)                      # the next round: no second try yet
        self.assertEqual(conn.baseline_calls, 1)
        self.assertEqual(conn.refreshed, [(1, T1), (1, T2)])
        refresher._baseline_retry_at[1] = 0                    # the hour is over
        conn.baseline_error = None
        refresher.round_once(conn, dates)
        self.assertEqual((conn.baseline_calls, dates), (2, {1: "2026-12-20"}))

    def test_a_dead_connection_still_goes_to_the_main_loop(self):
        conn = BaselineConn({1: None})
        conn.baseline_error = psycopg.Error("server closed the connection unexpectedly")
        orig = conn.execute

        def die(sql, params=(), prepare=None):
            if sql.startswith("SELECT refresh_ap_baselines"):
                conn.closed = True
            return orig(sql, params, prepare)
        conn.execute = die
        with self.assertRaises(psycopg.Error):
            refresher.round_once(conn, {})
        self.assertEqual(refresher._baseline_retry_at, {})


class Detectors(unittest.TestCase):
    """Step 5: each detector its own process; only its summary lines are logged."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        os.mkdir(os.path.join(self.tmp.name, "detection"))
        with open(os.path.join(self.tmp.name, "detection", "__init__.py"), "w"):
            pass
        with open(os.path.join(self.tmp.name, "detection", "__main__.py"), "w") as f:
            f.write("import sys\n"
                    "name = sys.argv[1]\n"
                    "print('%s  sensor %s  window ...' % (name, sys.argv[3]))\n"
                    "print('  limits: --k 6 (account)')\n"
                    "print('  scanned a .. b: 3 APs')\n"
                    "print('  1  b  SomeSSID  02:00:00:00:00:01  ...')\n"
                    "sys.exit(2 if name == 'broken' else 0)\n")
        self._dir, refresher.DETECT_DIR = refresher.DETECT_DIR, self.tmp.name

    def tearDown(self):
        refresher.DETECT_DIR = self._dir
        self.tmp.cleanup()

    def test_summary_lines_only(self):
        ok, dur, lines = refresher.run_detector("evil-twin", "pi-fri", T1, T2)
        self.assertTrue(ok)
        self.assertEqual(lines, ["limits: --k 6 (account)", "scanned a .. b: 3 APs"])           # no table row with an SSID / BSSID

    def test_a_failing_detector_is_reported_not_raised(self):
        ok, dur, lines = refresher.run_detector("broken", "pi-fri", T1, T2)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
