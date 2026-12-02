"""Safety guarantees of the integration scripts — all offline (no network, no real credentials used)."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".github" / "skills"
SECRET = "sentinel-secret-value-do-not-print"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def clean_env(**extra) -> dict:
    keep = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "LANG")}
    return {**keep, **extra}


class PostgresReadOnlyScreen(unittest.TestCase):
    pg = load("pg_query", SKILLS / "postgres-query" / "scripts" / "pg_query.py")

    def test_reads_pass(self):
        for sql in ["select 1", "with x as (select 1) select * from x", "explain select * from t",
                    "select 'delete from t' as s", "select 1 -- drop table t", "show search_path"]:
            with self.subTest(sql=sql):
                self.assertEqual(self.pg.write_reasons(sql), [])

    def test_writes_refused(self):
        for sql in ["delete from t", "update t set a=1", "insert into t values (1)", "drop table t",
                    "select 1; delete from t", "truncate t", "with d as (delete from t returning *) select * from d",
                    "\\! rm -rf /", "alter table t add c int", "grant all on t to x"]:
            with self.subTest(sql=sql):
                self.assertNotEqual(self.pg.write_reasons(sql), [])

    def test_prod_write_refused_before_connecting(self):
        env = clean_env(**{f"DB_LICENCE_PROD_{f}": v for f, v in
                           {"HOST": "127.0.0.1", "PORT": "1", "NAME": "x", "USER": "x", "PASSWORD": SECRET}.items()})
        r = subprocess.run([sys.executable, str(SKILLS / "postgres-query" / "scripts" / "pg_query.py"), "query",
                            "--db", "licence", "--env", "prod", "--sql", "delete from t", "--write"],
                           capture_output=True, text=True, env=env, timeout=30)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("read-only", r.stderr.lower() + r.stdout.lower())
        self.assertNotIn(SECRET, r.stdout + r.stderr)


class AwsWriteGuard(unittest.TestCase):
    script = SKILLS / "aws-access" / "scripts" / "aws_ro.sh"

    def run_ro(self, *args):
        return subprocess.run(["bash", str(self.script), *args], capture_output=True, text=True,
                              env=clean_env(), timeout=30)

    def test_write_refused_without_flag(self):
        r = self.run_ro("--env", "staging", "--", "ecs", "update-service", "--cluster", "c", "--service", "s")
        self.assertEqual(r.returncode, 1)
        self.assertIn("refused", r.stderr)

    def test_sensitive_refused_without_flag(self):
        r = self.run_ro("--env", "prod", "--", "secretsmanager", "get-secret-value", "--secret-id", "x")
        self.assertEqual(r.returncode, 1)
        self.assertIn("refused", r.stderr)

    def test_prod_write_needs_double_confirmation(self):
        r = self.run_ro("--env", "prod", "--write", "--", "ecs", "update-service", "--cluster", "c")
        self.assertEqual(r.returncode, 1)
        self.assertIn("confirm twice", r.stderr)

    def test_classify(self):
        cases = {("ecs", "describe-services"): "read", ("logs", "start-query"): "read",
                 ("ssm", "get-parameter", "--with-decryption"): "sensitive", ("ssm", "get-parameter"): "read",
                 ("lambda", "invoke"): "sensitive", ("ecs", "update-service"): "write", ("s3", "rm"): "sensitive"}
        lib = SKILLS / "aws-access" / "scripts" / "_lib.sh"
        for args, want in cases.items():
            with self.subTest(args=args):
                r = subprocess.run(["bash", "-c", f'source "{lib}"; classify "$@"', "_", *args],
                                   capture_output=True, text=True, timeout=10)
                self.assertEqual(r.stdout.strip(), want)


class IntegrationHealthNoLeak(unittest.TestCase):
    script = SKILLS / "integration-health" / "scripts" / "health.py"

    def test_offline_never_prints_values(self):
        env = clean_env(JIRA_EMAIL=SECRET, JIRA_TOKEN=SECRET, JIRA_BASE_URL=SECRET, GITLAB_TOKEN=SECRET,
                        FIGMA_TOKEN=SECRET, OPENSEARCH_URL_NONPROD=SECRET, OPENSEARCH_URL_PROD=SECRET,
                        APEX_LOG_TOKEN_STAGING=SECRET, SLACK_TOKEN=SECRET)
        outputs = []
        for args in ([], ["--json"]):
            r = subprocess.run([sys.executable, str(self.script), *args],
                               capture_output=True, text=True, env=env, timeout=60)
            self.assertNotIn(SECRET, r.stdout + r.stderr)
            outputs.append(r.stdout)
        rows = {x["name"]: x for x in json.loads(outputs[1])["integrations"]}
        self.assertTrue(rows["jira"]["configured"])
        self.assertTrue(rows["slack"]["optional"])

    def test_unknown_integration_rejected(self):
        r = subprocess.run([sys.executable, str(self.script), "--only", "bogus"],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 1)


class TimelineInputs(unittest.TestCase):
    tl = load("timeline", SKILLS / "change-timeline" / "scripts" / "timeline.py")
    now = datetime(2026, 11, 6, 6, 0, tzinfo=timezone.utc)

    def test_relative_and_absolute_times(self):
        self.assertEqual(self.tl.parse_time("6h", self.now), self.now - timedelta(hours=6))
        self.assertEqual(self.tl.parse_time("2d", self.now), self.now - timedelta(days=2))
        naive_sgt = self.tl.parse_time("2026-11-06 14:00", self.now)
        self.assertEqual(naive_sgt.astimezone(timezone.utc), self.now)

    def test_bad_input_exits(self):
        script = SKILLS / "change-timeline" / "scripts" / "timeline.py"
        for args in (["--env", "uat"], ["--env", "stg", "--since", "1h", "--until", "2h"],
                     ["--env", "stg", "--since", "yesterday"]):
            with self.subTest(args=args):
                r = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True,
                                   env=clean_env(), timeout=30)
                self.assertEqual(r.returncode, 1)
                self.assertIn("ERROR", r.stderr)


class JiraScriptsNoArgvSecrets(unittest.TestCase):
    def test_scripts_use_curl_config_not_argv(self):
        for sh in (SKILLS / "jira-ticket" / "scripts").glob("*.sh"):
            text = sh.read_text()
            with self.subTest(script=sh.name):
                self.assertNotRegex(text, r"-u\s+\"?\$JIRA_EMAIL")
                self.assertNotRegex(text, r"-H\s+\"Authorization")

    def test_search_requires_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = clean_env(JIRA_BASE_URL="https://example.invalid", JIRA_EMAIL="x", JIRA_TOKEN=SECRET, TMPDIR=tmp)
            for script in ("search-issues.sh", "search-pages.sh"):
                r = subprocess.run(["bash", str(SKILLS / "jira-ticket" / "scripts" / script)],
                                   capture_output=True, text=True, env=env, timeout=30)
                with self.subTest(script=script):
                    self.assertEqual(r.returncode, 1)
                    self.assertNotIn(SECRET, r.stdout + r.stderr)


class TrimRecordingTiming(unittest.TestCase):
    path = SKILLS / "qa-evidence-testing" / "scripts" / "trim_recording.py"
    trim = load("trim_recording", path)

    def test_still_gap_capped_motion_sped_result_held(self):
        # 0 -> 0.2 motion, 0.2 -> 5.2 idle wait, 5.2 -> 5.3 motion, 5.3 last (result)
        d = self.trim.retime([0.0, 0.2, 5.2, 5.3], 9.0, still_cap=1.0, motion_speed=2.0, hold=1.5)
        self.assertEqual(len(d), 4)                      # every distinct frame kept
        self.assertAlmostEqual(d[0], 0.1)
        self.assertAlmostEqual(d[1], 1.0)
        self.assertAlmostEqual(d[2], 0.05)
        self.assertAlmostEqual(d[3], 1.5)

    def test_short_still_not_stretched_and_min_frame(self):
        d = self.trim.retime([0.0, 0.8, 0.801], 2.0, still_cap=1.0, motion_speed=2.0, hold=1.5)
        self.assertAlmostEqual(d[0], 0.8)                # under the cap → real length
        self.assertAlmostEqual(d[1], 1 / 30)             # never below one output frame

    def test_no_frames_refused(self):
        with self.assertRaises(ValueError):
            self.trim.retime([], 1.0, 1.0, 2.0, 1.5)

    def test_refuses_overwriting_raw(self):
        with tempfile.TemporaryDirectory() as d:
            raw = os.path.join(d, "x.mp4"); Path(raw).write_bytes(b"")
            r = subprocess.run([sys.executable, str(self.path), raw, raw], capture_output=True, text=True,
                               env=clean_env())
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("OUT must differ from RAW", r.stderr)


class AnnotateRecordingWindows(unittest.TestCase):
    path = SKILLS / "qa-evidence-comment" / "scripts" / "annotate_recording.py"
    ann = load("annotate_recording", path)

    def test_window_is_contiguous_run_around_best(self):
        best, a, b = self.ann.window([0.5, 0.97, 0.99, 1.0, 0.98, 0.6, 0.99], 0.9)
        self.assertEqual((best, a, b), (1.0, 1, 4))      # later 0.99 is a different run → not joined

    def test_window_absent_step(self):
        self.assertEqual(self.ann.window([0.5, 0.8], 0.9)[1:], (None, None))
        self.assertEqual(self.ann.window([], 0.9)[1:], (None, None))

    def test_plan_freezes_short_screen_instead_of_overlapping_next(self):
        wins = self.ann.plan([{"name": "s2", "a": 30, "b": 60}, {"name": "s1", "a": 0, "b": 40}], 30, 1.0)
        s1, s2 = wins                                     # sorted by start
        self.assertEqual(s1["b"], 29)                     # clipped before the next step's first frame
        self.assertEqual(s1["hold"], 0)                   # 30 frames = 1.0 s already
        self.assertEqual(s2["hold"], 0)
        short = self.ann.plan([{"name": "a", "a": 10, "b": 19}, {"name": "b", "a": 20, "b": 80}], 30, 1.0)
        self.assertEqual(short[0]["hold"], 20)            # 10 frames on screen → frozen 20 more on its last frame
        self.assertEqual(short[0]["loop_start"], 19)
        self.assertAlmostEqual(short[0]["t1"], 40 / 30)
        self.assertAlmostEqual(short[1]["t0"], 40 / 30)   # next step shifted by the freeze, no overlap
        self.assertEqual(short[1]["loop_start"], 80 + 20)

    def test_plan_refuses_two_steps_on_same_frames(self):
        with self.assertRaises(ValueError):
            self.ann.plan([{"name": "a", "a": 5, "b": 9}, {"name": "b", "a": 5, "b": 9}], 30, 1.0)

    def test_refuses_overwriting_input(self):
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, "x.mp4"); Path(v).write_bytes(b"")
            r = subprocess.run([sys.executable, str(self.path), "--video", v, "--spec", v, "--art", d, "--steps", "s",
                                "--title", "t", "--out", v], capture_output=True, text=True, env=clean_env())
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("--out must differ from --video", r.stderr)

    def test_ffmpeg_never_reads_callers_stdin(self):
        # in a `while read` job loop, ffmpeg inheriting stdin swallows the remaining job lines
        import unittest.mock as mock
        with mock.patch.object(self.ann.subprocess, "run") as run:
            self.ann.run(["ffmpeg", "-version"])
        self.assertIs(run.call_args.kwargs.get("stdin"), subprocess.DEVNULL)


class EvidenceAuditCoversRecordings(unittest.TestCase):
    ec = load("evidence_comment", SKILLS / "qa-evidence-comment" / "scripts" / "evidence_comment.py")

    def manifest(self, d):
        files = []
        for name in ("AC1-AFTER-x-ann.mp4", "AC1-AFTER-step1.png"):
            p = os.path.join(d, name); Path(p).write_bytes(name.encode())
            files.append((name, p, os.path.getsize(p)))
        return {"acs": [{"id": "AC1", "cases": [{"phase": "AFTER", "title": "t", "evidence": [
            {"file": "AC1-AFTER-x-ann.mp4", "caption": "Recording"},
            {"file": "AC1-AFTER-step1.png", "caption": "Shot"}]}]}], "_files": files}

    def test_audit_init_lists_recordings_and_keeps_their_verdict(self):
        with tempfile.TemporaryDirectory() as d:
            m, man = self.manifest(d), os.path.join(d, "m.json")
            self.ec.audit_init(m, man)
            rows = json.load(open(man + ".audit.json"))
            self.assertEqual({r["file"] for r in rows}, {"AC1-AFTER-x-ann.mp4", "AC1-AFTER-step1.png"})
            for r in rows:
                r.update(verdict="ok", shows="viewed")
            json.dump(rows, open(man + ".audit.json", "w"))
            self.ec.audit_init(m, man)                    # re-run must not drop or reset the clip row
            self.assertTrue(all(r["verdict"] == "ok" for r in json.load(open(man + ".audit.json"))))
            self.ec.audit_gate(m, man)                    # passes

    def test_gate_refuses_unaudited_or_changed_recording(self):
        with tempfile.TemporaryDirectory() as d:
            m, man = self.manifest(d), os.path.join(d, "m.json")
            self.ec.audit_init(m, man)
            rows = json.load(open(man + ".audit.json"))
            for r in rows:
                if r["file"].endswith(".png"):
                    r.update(verdict="ok", shows="viewed")
            json.dump(rows, open(man + ".audit.json", "w"))
            with self.assertRaises(SystemExit):           # clip still todo
                self.ec.audit_gate(m, man)
            for r in rows:
                r.update(verdict="ok", shows="viewed")
            json.dump(rows, open(man + ".audit.json", "w"))
            Path(m["_files"][0][1]).write_bytes(b"re-encoded")
            with self.assertRaises(SystemExit):           # clip changed after its audit
                self.ec.audit_gate(m, man)


if __name__ == "__main__":
    unittest.main()
