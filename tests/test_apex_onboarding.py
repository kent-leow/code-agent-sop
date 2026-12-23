"""apex-onboarding skill: card check, OP SQL, reconcile (create / update / done), plan + progress, verify — all offline.
Fixtures are synthetic (no real contact data); their shapes follow the Paws-created MOLBLT APEX cards."""
import contextlib
import csv
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github" / "skills" / "apex-onboarding" / "scripts" / "apex_onboard.py"
_spec = importlib.util.spec_from_file_location("apex_onboard", SCRIPT)
ao = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ao)

CARD_GOBIZ = """MOLBLT-1 — [APEX][STG][Agy] Widget Permit (WP) (2001)
Type: Task · Status: To Do · Assignee: Someone
Labels: apex-onboarding

=== Description ===

## Problem / Impact / Background
| Field | Value |
| Licence Name | Widget Permit (WP) |
| Licence ID | 2001 |
| Agency | AGY (from contact email domain) |
| Agency contact | someone@agy.gov.sg |
| Environment | Non-Production |
| APIs onboarding to | APIs Exposed to GoBiz (Status Update, Common APIs, Validation) |
| APIs exposed by GoBiz | None selected |
APIs exposed to GoBiz
| Field | Value |
| Server Zone | Internet |
| APEX setup | We don't have an APEX subscription |
| API authentication | Static HTTP Headers (in addition to APEX auth) |
| Static HTTP headers | X-Api-Key: supersecret123 (value provided in FormSG submission) |
| Other properties provided | Host: api.agy.example, Accept: application/json |
| AWS SigV4 properties | Not provided (N/A) |
Endpoints
| API | URL |
| CreateApplication | https://api.agy.example/gobiz/v1/2001/create |
| Validate | https://api.agy.example/gobiz/v1/2001/validate |
| StatusUpdate | https://api.agy.example/gobiz/v1/2001/statusUpdate |
| Pre-populate | NA |
## Tech Notes
| Step | Status | Remarks |
| Step 1: APEX configuration | To Do | Gobiz Internet — 1. GobizInternet |
| Step 5: Connectivity test | To Do |  |
"""

CARD_AGENCY = """MOLBLT-2 — [APEX][STG][NEA] Pond Licence (PL)
=== Description ===
[image: 1234]| Field | Value |
| Licence Name | Pond Licence (PL) |
| Licence ID | Not provided in submission (TBC) |
| Agency | NEA |
| Environment | Non-Production |
| APIs exposed by GoBiz | None selected |
| Server Zone | Internet |
| APEX setup | We have an APEX API in APEX Internet Zone |
| APEX API name (Internet Zone) | GB-PL-v1 v1.0.0 |
| Static HTTP headers | None provided |
Endpoints
| API | URL |
| CreateApplication | https://public-stg.api.gov.sg/nea/nea/gb/pl/createapplication |
| Validate | https://public-stg.api.gov.sg/nea/nea/gb/pl/validation |
| CalculateFee | NA |
Additional APIs
| Name | URL | Sample Request / Response |
| /giro-reference | https://public-stg.api.gov.sg/nea/nea/gb/giro-reference | Follow existing |
## Tech Notes
| Step | Status | Remarks |
| Step 1: APEX configuration | To Do | Agency Internet — 4. AgencyInternet |
"""

CARD_FREE_TEXT = """MOLBLT-3 — [APEX][PRD][SCDF] Configure new /prepopulate API for TP (3001)
=== Description ===
Endpoint to onboard (PRD): https://gw.int.api.gov.sg/scdf/scdf/tp/prepopulate
## Tech Notes
| Step | Status | Remarks |
| Step 1: APEX configuration | Check with PMs | not stated |
"""

STATE_COLS = ["src", "short_name", "apex_cloud_base_url", "apex_cloud_enabled", "l1t_licence_id", "name",
              "apex_cloud_licence_base_path", "common_api_type", "http_method", "host_endpoint", "is_apex_enabled",
              "apex_cloud_api_url_path", "ic_name", "ic_header_type", "ic_arguments"]
GW = "https://public-stg.api.gov.sg/gvt/gobusiness"


def state_row(src, lid, base=None, t=None, path=None, enabled="t", name="L", gw=GW, ic=None):
    r = dict.fromkeys(STATE_COLS, "")
    r.update(src=src, short_name="AGY", l1t_licence_id=str(lid))
    if src == "ic":
        r.update(common_api_type=t or "", ic_name=ic[0], ic_header_type=ic[1], ic_arguments=ic[2])
        return r
    r.update(apex_cloud_base_url=gw or "", apex_cloud_enabled="t" if gw else "f", name=name,
             apex_cloud_licence_base_path=base or "")
    if t:
        r.update(common_api_type=t, http_method="POST", host_endpoint="APEX", is_apex_enabled=enabled,
                 apex_cloud_api_url_path=path)
    return r


def write_csv(path: Path, rows, cols=STATE_COLS):
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            ao.main([str(a) for a in argv])
        except SystemExit as e:
            code = e.code or 0
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.run_dir = self.tmp / "run"

    def card(self, text, name="card.txt"):
        p = self.tmp / name
        p.write_text(text)
        return p

    def check(self, text, *extra, env="stg"):
        return run_cli("check", self.card(text), "--env", env, "--out", self.run_dir, *extra)

    def req(self):
        return json.loads((self.run_dir / "request.json").read_text())

    def reconcile(self, rows, *extra):
        p = self.tmp / "state.csv"
        write_csv(p, rows)
        return run_cli("reconcile", self.run_dir, p, *extra)

    def rec(self):
        return json.loads((self.run_dir / "reconcile.json").read_text())


class CheckTests(Base):
    def test_gobiz_card(self):
        code, out, err = self.check(CARD_GOBIZ)
        self.assertEqual(code, 0, err)
        r = self.req()
        self.assertEqual((r["env"], r["licence_id"], r["agency"]), ("stg", 2001, "AGY"))
        self.assertEqual(r["scenario"], 2, "the scenario NAME wins over the card's number")
        self.assertTrue(any("number 1" in w for w in r["warnings"]))
        self.assertEqual([e["type"] for e in r["endpoints"]], ["CREATE_APPLICATION", "VALIDATION", "STATUS_UPDATE"])
        self.assertEqual(r["na"], ["Pre-populate"])
        self.assertEqual(r["headers"], ["X-Api-Key"])
        self.assertFalse(any("'Host'" in o or "'Accept'" in o for o in r["open_items"]),
                         "standard headers are a note, not a question")
        self.assertTrue(any("'Host'" in w and "not added" in w for w in r["warnings"]))
        self.assertTrue(any("'Accept'" in w for w in r["warnings"]))

    def test_never_stores_header_value_or_email(self):
        self.check(CARD_GOBIZ)
        text = (self.run_dir / "request.json").read_text()
        self.assertNotIn("supersecret123", text)
        self.assertNotIn("someone@agy.gov.sg", text)

    def test_agency_card_tbc_licence_inline_image_additional(self):
        code, _, err = self.check(CARD_AGENCY)
        self.assertEqual(code, 0, err)
        r = self.req()
        self.assertIsNone(r["licence_id"])
        self.assertEqual(r["licence_name"], "Pond Licence (PL)")
        self.assertEqual(r["scenario"], 4)
        self.assertEqual(r["headers"], [])
        self.assertEqual(len(r["additional"]), 1)
        self.assertEqual(len(r["endpoints"]), 2)
        self.assertTrue(any("Licence ID on the card" in o for o in r["open_items"]))
        self.assertIn("ilike '%Pond Licence (PL)%'", ao.state_sql(r))

    def test_free_text_card_needs_endpoint_and_scenario(self):
        code, _, err = self.check(CARD_FREE_TEXT, env="prod")
        self.assertEqual(code, 2)
        self.assertIn("gw.int.api.gov.sg", err)
        self.assertFalse((self.run_dir / "request.json").exists())
        code, _, err = self.check(CARD_FREE_TEXT, "--endpoint",
                                  "PRE_POPULATE=https://gw.int.api.gov.sg/scdf/scdf/tp/prepopulate",
                                  "--scenario", "1", env="prod")
        self.assertEqual(code, 0, err)
        r = self.req()
        self.assertEqual((r["licence_id"], r["env"], r["scenario"]), (3001, "prod", 1))
        self.assertTrue(any("Check with PMs" in o for o in r["open_items"]))

    def test_env_mismatch_and_bad_type(self):
        code, _, err = self.check(CARD_GOBIZ, env="prod")
        self.assertEqual(code, 2)
        self.assertIn("card is for stg", err)
        code, _, err = self.check(CARD_GOBIZ, "--endpoint", "FOO=https://x.example/a")
        self.assertEqual(code, 2)
        self.assertIn("not an OP common_api_type", err)


class ReconcileTests(Base):
    def gobiz_siblings(self):
        return [
            state_row("own", 2001, name="Widget Permit"),
            state_row("agency", 1500, base="/agy/old", t="CREATE_APPLICATION", path="/createApplication"),
            state_row("agency", 1600, base="/agy/x/gobiz/v1", t="CREATE_APPLICATION", path="/1600/create"),
            state_row("ic", 1600, t="CREATE_APPLICATION",
                      ic=("AGYX_X-X-API-KEY", "AddFixedValue", "X-API-Key, ${MOLB_APEX_AGYX_X_X_API_KEY}")),
        ]

    def test_plan_refused_without_state(self):
        self.check(CARD_GOBIZ)
        code, _, err = run_cli("plan", self.run_dir)
        self.assertEqual(code, 2)
        self.assertIn("OP state not fetched", err)

    def test_new_licence(self):
        self.check(CARD_GOBIZ)
        code, out, _ = self.reconcile([])
        self.assertEqual(code, 0)
        self.assertEqual(self.rec()["change_type"], "new-licence")
        code, out, _ = run_cli("plan", self.run_dir)
        self.assertEqual(code, 0)
        self.assertIn("Create the licence in OP first", out)

    def test_new_endpoints_default_new_interceptor_then_record(self):
        self.check(CARD_GOBIZ)
        self.reconcile(self.gobiz_siblings())
        rec = self.rec()
        self.assertEqual(rec["change_type"], "new-endpoints")
        self.assertEqual(rec["pattern"], "id_action", "card URL has the licence ID → sibling 1600 pattern")
        self.assertEqual(rec["questions"], [], "a new interceptor is the default: no question")
        ic = rec["interceptors"][0]
        self.assertEqual((ic["status"], ic["name"], ic.get("default")), ("new", "AGYX_WP-X-API-KEY", True))
        self.assertTrue(any("reuse one" in w and "AGYX_X-X-API-KEY" in w for w in rec["warnings"]))
        self.assertIn("header sent is the first value", (self.run_dir / "reconcile.md").read_text())
        self.assertEqual(ic["arguments"], "X-Api-Key, ${MOLB_APEX_AGYX_WP_X_API_KEY}")
        self.assertEqual(rec["base_path"]["status"], "needs-input")
        rows = json.loads((self.run_dir / "op-rows.json").read_text())
        self.assertEqual([r["apex_cloud_api_url_path"] for r in rows], ["/2001/create", "/2001/validate",
                                                                        "/2001/statusUpdate"])
        self.assertTrue(all(r["interceptors"] == ["AGYX_WP-X-API-KEY"] for r in rows))

        code, out, _ = run_cli("plan", self.run_dir)
        self.assertEqual(code, 0)
        self.assertIn("👉 Now | #1 Create the APEX API (Staging · Internet)", out)
        self.assertIn("https://api.agy.example/gobiz/v1", out)
        code, _, err = run_cli("record", self.run_dir, "--gateway-path", "/agy/wp/gobiz/v1")
        self.assertEqual(code, 0, err)
        rec = self.rec()
        self.assertEqual((rec["base_path"]["status"], rec["base_path"]["expected"]), ("required", "/agy/wp/gobiz/v1"))
        self.assertIn("/agy/wp/gobiz/v1", (self.run_dir / "run-plan.md").read_text())

    def test_reuse_interceptor(self):
        self.check(CARD_GOBIZ)
        self.reconcile(self.gobiz_siblings(), "--answer", "header:X-Api-Key=reuse:AGYX_X-X-API-KEY")
        rec = self.rec()
        self.assertEqual(rec["interceptors"][0]["status"], "reuse")
        code, out, _ = run_cli("plan", self.run_dir)
        self.assertNotIn("Secrets Manager key", out)

    def test_agency_gateway_derives_base_path(self):
        self.check(CARD_AGENCY)
        gw = "https://public-stg.api.gov.sg/nea/nea"
        self.reconcile([state_row("own", 2002, gw=gw),
                        state_row("agency", 900, base="/gb/other", t="CREATE_APPLICATION", path="/createapplication", gw=gw)])
        rec = self.rec()
        self.assertEqual(rec["licence"]["l1t_licence_id"], 2002)
        self.assertTrue(any("found by name" in w for w in rec["warnings"]))
        self.assertEqual(rec["pattern"], "action")
        self.assertEqual((rec["base_path"]["status"], rec["base_path"]["expected"]), ("required", "/gb/pl"))
        self.assertEqual([e["expected"]["apex_cloud_api_url_path"] for e in rec["endpoints"]],
                         ["/createapplication", "/validation"])
        code, out, _ = run_cli("plan", self.run_dir)
        self.assertIn("Subscribe L1T to the agency API `GB-PL-v1 v1.0.0`", out)
        self.assertNotIn("Record the gateway path", out)

    def test_update_and_already_configured(self):
        self.check(CARD_AGENCY)
        gw = "https://public-stg.api.gov.sg/nea/nea"
        rows = [state_row("own", 2002, base="/gb/pl", t="CREATE_APPLICATION", path="/createapplication", gw=gw),
                state_row("own", 2002, base="/gb/pl", t="VALIDATION", path="/validate", gw=gw),
                state_row("own", 2002, base="/gb/pl", t="CALCULATE_FEE", path="/calculatefee", gw=gw)]
        self.reconcile(rows)
        rec = self.rec()
        self.assertEqual(rec["change_type"], "update")
        self.assertEqual([q["id"] for q in rec["questions"]], ["path:VALIDATION"])
        self.assertTrue(any("CALCULATE_FEE: the card says NA" in w for w in rec["warnings"]))
        self.reconcile(rows, "--answer", "path:VALIDATION=update")
        rec = self.rec()
        st = {e["type"]: e["status"] for e in rec["endpoints"]}
        self.assertEqual(st, {"CREATE_APPLICATION": "done", "VALIDATION": "update"})
        out_rows = json.loads((self.run_dir / "op-rows.json").read_text())
        self.assertEqual([(r["common_api_type"], r["apex_cloud_api_url_path"]) for r in out_rows],
                         [("VALIDATION", "/validation")])

        rows[1]["apex_cloud_api_url_path"] = "/validation"
        self.reconcile(rows)
        self.assertEqual(self.rec()["change_type"], "already-configured")

    def test_disabled_row_is_update_without_question(self):
        self.check(CARD_AGENCY)
        gw = "https://public-stg.api.gov.sg/nea/nea"
        self.reconcile([state_row("own", 2002, base="/gb/pl", t="CREATE_APPLICATION", path="/createapplication",
                                  enabled="f", gw=gw),
                        state_row("own", 2002, base="/gb/pl", t="VALIDATION", path="/validation", gw=gw)])
        rec = self.rec()
        self.assertEqual(rec["questions"], [])
        e = rec["endpoints"][0]
        self.assertEqual((e["status"], e["diffs"]), ("update", ["is_apex_enabled"]))

    def test_base_path_change_is_a_question(self):
        self.check(CARD_AGENCY)
        gw = "https://public-stg.api.gov.sg/nea/nea"
        rows = [state_row("own", 2002, base="/gb/old", t="CREATE_APPLICATION", path="/createapplication", gw=gw)]
        self.reconcile(rows)
        self.assertIn("base_path", [q["id"] for q in self.rec()["questions"]])
        self.reconcile(rows, "--answer", "base_path=keep")
        b = self.rec()["base_path"]
        self.assertEqual((b["status"], b["expected"], b["card_value"]), ("kept", "/gb/old", "/gb/pl"))


class VerifyAndProgressTests(Base):
    VCOLS = ["src", "common_api_type", "a", "b", "c", "d", "e"]

    def setup_plan(self):
        self.check(CARD_AGENCY)
        gw = "https://public-stg.api.gov.sg/nea/nea"
        self.reconcile([state_row("own", 2002, gw=gw),
                        state_row("agency", 900, base="/gb/other", t="CREATE_APPLICATION", path="/createapplication", gw=gw)])
        code, _, err = run_cli("plan", self.run_dir)
        self.assertEqual(code, 0, err)
        return gw

    def verify(self, rows, *extra):
        p = self.tmp / f"verify-{len(list(self.tmp.glob('verify-*.csv')))}.csv"
        write_csv(p, [dict(zip(self.VCOLS, r)) for r in rows], self.VCOLS)
        return run_cli("verify", self.run_dir, p, *extra)

    def test_verdicts_and_auto_close(self):
        gw = self.setup_plan()
        lic = ["lic", "", gw, "/gb/pl", "true", "", ""]
        apis = [["api", "CREATE_APPLICATION", "POST", "APEX", "true", "/createapplication", ""],
                ["api", "VALIDATION", "POST", "APEX", "true", "/validation", ""]]
        code, out, _ = self.verify([lic, *apis,
                                    ["log", "CREATE_APPLICATION", gw + "/gb/pl/createapplication", "401", "2026-01-01T00:00:00Z", "", ""],
                                    ["log", "VALIDATION", gw + "/validation", "404", "2026-01-01T00:00:01Z", "", ""]])
        self.assertEqual(code, 0)
        self.assertIn("subscription or access", out)
        self.assertIn("not the expected URL", out)
        code, out, _ = self.verify([lic, *apis,
                                    ["log", "CREATE_APPLICATION", gw + "/gb/pl/createapplication", "200", "2026-01-02T00:00:00Z",
                                     '{"ok":true,"by":"a.b@c.gov.sg","nric":"S1234567D"}', ""],
                                    ["log", "VALIDATION", gw + "/gb/pl/validation", "422", "2026-01-02T00:00:01Z", '{"error":"x"}', ""]])
        self.assertIn("**PASS**", out)
        self.assertNotIn("a.b@c.gov.sg", out)
        self.assertNotIn("S1234567D", out)
        ver = json.loads((self.run_dir / "verify" / "verify-2.json").read_text())
        self.assertTrue(ver["config_ok"] and ver["all_pass"])
        code, out, _ = run_cli("status", self.run_dir)
        self.assertIn("✅ Done", out)
        self.assertRegex(out, r"\| \d+ \| ✅ done \| — \| Step 5 \| D \|")

    def test_526_and_not_tested(self):
        gw = self.setup_plan()
        code, out, _ = self.verify([["lic", "", gw, "/gb/pl", "true", "", ""],
                                    ["api", "CREATE_APPLICATION", "POST", "APEX", "true", "/createapplication", ""],
                                    ["log", "CREATE_APPLICATION", gw + "/gb/pl/createapplication", "526", "2026-01-01T00:00:00Z", "", ""]])
        self.assertIn("certificate", out)
        self.assertIn("NOT TESTED", out)
        self.assertIn("no row", out)

    def test_done_guards(self):
        self.setup_plan()
        plan = json.loads((self.run_dir / "run-plan.json").read_text())
        ids = [r["id"] for r in plan["rows"]]
        code, _, err = run_cli("done", self.run_dir, "--row", ids.index("verify-config") + 1)
        self.assertEqual(code, 2)
        self.assertIn("closed by `verify`", err)
        code, _, err = run_cli("done", self.run_dir, "--row", 1, "--skip")
        self.assertEqual(code, 2)
        code, out, _ = run_cli("done", self.run_dir, "--row", 1, "--note", "subscribed")
        self.assertEqual(code, 0)
        self.assertIn("-> done", out)
        self.assertNotIn("## Plan (in order)", out, "done prints the brief view")

    def test_done_early_is_noted_and_several_rows(self):
        self.setup_plan()
        plan = json.loads((self.run_dir / "run-plan.json").read_text())
        ids = [r["id"] for r in plan["rows"]]
        code, out, err = run_cli("done", self.run_dir, "--row", ids.index("hand-back") + 1, "--note", "comment 1")
        self.assertEqual(code, 0, err)
        self.assertIn("marked done before", err)
        marks = json.loads((self.run_dir / "progress.json").read_text())
        self.assertIn("done before #", marks["hand-back"]["note"])
        code, out, err = run_cli("done", self.run_dir, "--row", 1, 2, "--note", "both")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.count("-> done"), 2)
        code, out, _ = run_cli("status", self.run_dir, "--brief")
        self.assertIn("## Progress", out)
        self.assertNotIn("## Plan (in order)", out)
        code, out, _ = run_cli("status", self.run_dir)
        self.assertIn("## Plan (in order)", out)

    def test_backend_url_split_kept_and_routed_agency_error(self):
        """Backend card URLs; OP already has a base path that holds part of the backend path. Once the APEX
        backend base URL is recorded, that split composes the expected URL: kept, no question; verify judges by
        the composed URL; an agency 5xx proven by the APEX trace is ROUTED and closes the test row."""
        self.check(CARD_GOBIZ)
        own_base = "/agy/wp/gobiz/v1/2001"
        rows = [state_row("own", 2001, base=own_base, name="Widget Permit"),
                state_row("agency", 1600, base="/agy/x/gobiz/v1", t="CREATE_APPLICATION", path="/1600/create"),
                state_row("ic", 1600, t="CREATE_APPLICATION",
                          ic=("AGYX_X-X-API-KEY", "AddFixedValue", "X-API-Key, ${MOLB_APEX_AGYX_X_X_API_KEY}"))]
        self.reconcile(rows)
        self.assertEqual(self.rec()["base_path"]["status"], "done-unverified")
        code, _, err = run_cli("record", self.run_dir, "--gateway-path", "/agy/wp")
        self.assertEqual(code, 0, err)
        q = self.rec()["questions"]
        self.assertEqual([x["id"] for x in q], ["base_path"], "backend prefix in OP but not recorded: ask")
        self.assertIn("--backend-base-url", q[0]["ask"])
        code, _, err = run_cli("record", self.run_dir, "--backend-base-url", "https://api.agy.example")
        self.assertEqual(code, 0, err)
        rec = self.rec()
        self.assertEqual(rec["questions"], [])
        self.assertEqual((rec["base_path"]["status"], rec["base_path"]["expected"]), ("done", own_base))
        self.assertEqual([e["expected"]["apex_cloud_api_url_path"] for e in rec["endpoints"]],
                         ["/create", "/validate", "/statusUpdate"])
        self.assertEqual(rec["endpoints"][0]["expected_url"], GW + "/agy/wp/gobiz/v1/2001/create")
        code, _, err = run_cli("plan", self.run_dir)
        self.assertEqual(code, 0, err)
        self.assertIn("| servers[0].url / Backend base URL | https://api.agy.example |",
                      (self.run_dir / "run-plan.md").read_text(), "the recorded backend base URL")

        ic = "AGYX_WP-X-API-KEY"
        alt = "/agy/wp/gobiz/v1"   # another split of the same URLs: base path + /2001/<action>
        lic = ["lic", "", GW, alt, "true", "", ""]
        apis = [["api", t, "POST", "APEX", "true", "/2001/" + p, ic]
                for t, p in (("CREATE_APPLICATION", "create"), ("VALIDATION", "validate"),
                             ("STATUS_UPDATE", "statusUpdate"))]
        logs = [["log", "CREATE_APPLICATION", GW + alt + "/2001/create", "500", "2026-01-01T00:00:00Z", "{}", ""],
                ["log", "VALIDATION", GW + alt + "/2001/validate", "422", "2026-01-01T00:00:01Z", "{}", ""],
                ["log", "STATUS_UPDATE", GW + alt + "/2001/statusUpdate", "200", "2026-01-01T00:00:02Z", "{}", ""]]
        code, out, _ = self.verify([lic, *apis, *logs])
        ver = json.loads((self.run_dir / "verify" / "verify-1.json").read_text())
        self.assertTrue(ver["config_ok"], ver)
        self.assertEqual([e["verdict"] for e in ver["endpoints"]], ["UNCLEAR", "PASS", "PASS"])
        self.assertIn("investigate-apex", out)
        code, out, _ = self.verify([lic, *apis, *logs], "--routed", "CREATE_APPLICATION=corr abc: agency 500")
        ver = json.loads((self.run_dir / "verify" / "verify-2.json").read_text())
        self.assertEqual(ver["endpoints"][0]["verdict"], "ROUTED")
        self.assertTrue(ver["all_routed"] and not ver["all_pass"])
        self.assertIn("ROUTED (agency errors: CREATE_APPLICATION 500)", out)
        plan = json.loads((self.run_dir / "run-plan.json").read_text())
        rows_now = ao.progress_rows(self.run_dir, plan)
        self.assertEqual(next(r for r in rows_now if r["id"] == "conn-test")["state"], "done")
        code, out, _ = self.verify([lic, *apis, *logs])   # kept for the same call
        self.assertIn("ROUTED", out)
        bad = [["api", "CREATE_APPLICATION", "POST", "APEX", "true", "/create", ic], *apis[1:]]
        code, out, _ = self.verify([lic, *bad])
        self.assertIn("OP calls …/agy/wp/gobiz/v1/create ≠ …/agy/wp/gobiz/v1/2001/create", out)


# APIs exposed by GoBiz (agency -> GoBiz): Confluence BIZSG "Status push onboarding guide for Devs" + its included
# page "Granting Agencies access to Gobiz exposed APIs". Shape follows the Paws-created Status Push cards.
CARD_STATUS_PUSH = """MOLBLT-4 — [APEX][STG] Widget Permit (WP) (ID 2001) — Status Push onboarding
Type: Task · Status: To Do · Assignee: Someone
Labels: apex-onboarding

=== Description ===
| Field | Value |
| Licence ID | 2001 |
| Environment | Non-Production (Staging) |
| APIs onboarding to | APIs Exposed by GoBiz (Status Push, Licence Create Push, Licence Auto Renewal) |
| APIs exposed by GoBiz selected | {exposed} |
| Calling zone | {zone} |
| APEX Organization ID ({zone} Zone) | {org} |
| APEX Application ID ({zone} Zone) | {app} |
| APEX {other} Org / App ID | Not provided |
| Static HTTP headers | Not provided |
| Endpoint URLs (APIs exposed to GoBiz) | Not provided in this submission |
## Tech Notes
| Step | Status | Remarks |
| Step 1: APEX configuration | To Do | Agency calls GoBiz from APEX {zone} Zone |
| Step 2: Configure endpoint URLs in OP | N.A. | No agency endpoints |
| Step 4: Onboard Status Push / Licence Create Push | To Do | Status Push |
"""
APP_ID = "00000000-0000-4000-8000-000000000001"


def sp_card(zone="Internet", org="[GVT] Agy Org", app=APP_ID, exposed="Status Push"):
    return CARD_STATUS_PUSH.format(zone=zone, other="Intranet" if zone == "Internet" else "Internet",
                                   org=org, app=app, exposed=exposed)


class GobizExposedTests(Base):
    def plan_rows(self, *own_rows):
        self.reconcile([state_row("own", 2001, name="Widget Permit"), *own_rows])
        code, out, err = run_cli("plan", self.run_dir)
        self.assertEqual(code, 0, err)
        plan = json.loads((self.run_dir / "run-plan.json").read_text())
        return {r["id"]: r for r in ao.progress_rows(self.run_dir, plan)}, out

    def test_card_reads_org_app_and_calling_zone(self):
        code, out, err = self.check(sp_card())
        self.assertEqual(code, 0, err)
        r = self.req()
        self.assertEqual((r["org_id"], r["app_id"], r["calling_zone"]), ("[GVT] Agy Org", APP_ID, "Internet"))
        self.assertEqual(r["inbound_setup"], "AgencyInternet-GobizInternet")
        self.assertEqual(r["gobiz_apis"], ["molb-l1t-status-push"])
        self.assertTrue(r["status_push"])
        self.assertIn("AgencyInternet-GobizInternet", out)

    def test_status_push_internet_plan(self):
        self.check(sp_card())
        rows, out = self.plan_rows()
        self.assertEqual(self.rec()["change_type"], "status-push-only")
        grant = rows["sp-grant"]
        self.assertEqual(grant["state"], "ready", "org and zone are on the card: not blocked")
        f = dict(map(tuple, grant["fields"]))
        self.assertIn("Staging · Internet", f["Portal banner \"You are currently on\""])
        self.assertIn("molb-l1t-status-push", f["Where"])
        self.assertIn("Grant access to organization", f["Where"])
        self.assertIn("[GVT] Agy Org", f["Org"])
        self.assertIn("internet", f["Org"])
        self.assertIn("View by Organizations", f["Check"])
        share = dict(map(tuple, rows["sp-share"]["fields"]))
        self.assertIn("manager or authorised person", share["How"])
        agency = dict(map(tuple, rows["sp-agency"]["fields"]))
        self.assertIn(APP_ID, agency["Check"])
        self.assertIn("View by Applications", agency["Check"])
        self.assertIn("step-3-test-apex-connection", agency["Test"])
        self.assertEqual(rows["sp-agency"]["after"], ["sp-grant", "sp-share"],
                         "ask the agency to subscribe only after the key is shared")
        self.assertNotIn("sp-decom", rows)
        self.assertEqual(rows["hand-back"]["after"], ["sp-agency"])

    def test_intranet_setup_grants_intranet_org_in_intranet_portal(self):
        self.check(sp_card(zone="Intranet", org="Agy Intranet Org"))
        r = self.req()
        self.assertEqual((r["calling_zone"], r["inbound_setup"]),
                         ("Intranet", "AgencyIntranet-GobizIntranet-GobizInternet"))
        rows, _ = self.plan_rows()
        f = dict(map(tuple, rows["sp-grant"]["fields"]))
        self.assertIn("Staging · Intranet", f["Portal banner \"You are currently on\""])
        self.assertIn("Agy Intranet Org", f["Org"])
        self.assertIn("intranet", f["Org"])

    def test_no_org_on_card_blocks_the_grant(self):
        self.check(sp_card(org="Not provided"))
        self.assertIsNone(self.req()["org_id"])
        rows, _ = self.plan_rows()
        self.assertEqual(rows["sp-grant"]["state"], "blocked")

    def test_other_gobiz_apis_get_the_grant_only(self):
        code, out, err = self.check(sp_card(exposed="Status Push, Licence Create Push"))
        self.assertEqual(code, 0, err)
        r = self.req()
        self.assertEqual(r["gobiz_apis"], ["molb-l1t-status-push", "molb-l1t-licence-create-push"])
        self.assertTrue(any("molb-l1t-licence-create-push" in o and "grant" in o for o in r["open_items"]))
        rows, _ = self.plan_rows()
        f = dict(map(tuple, rows["sp-grant"]["fields"]))
        self.assertIn("molb-l1t-licence-create-push", f["Where"])
        self.assertIn("molb-l1t-licence-create-push", rows["sp-grant"]["title"])

    def test_create_push_only_has_no_key_rows(self):
        code, _, err = self.check(sp_card(exposed="Licence Create Push"))
        self.assertEqual(code, 0, err)
        self.assertFalse(self.req()["status_push"])
        rows, _ = self.plan_rows()
        self.assertEqual(self.rec()["change_type"], "gobiz-apis-only")
        self.assertIn("sp-grant", rows)
        self.assertNotIn("sp-key", rows)
        self.assertEqual(rows["sp-agency"]["after"], ["sp-grant"])

    def test_migration_off_status_update_mentions_dynamodb(self):
        self.check(sp_card())
        rows, _ = self.plan_rows(state_row("own", 2001, name="Widget Permit", t="STATUS_UPDATE", path="/su"))
        f = dict(map(tuple, rows["sp-decom"]["fields"]))
        self.assertIn("DynamoDB", f["DynamoDB"])
        self.assertIn("shared", f["DynamoDB"])
        self.assertIn("go-live", f["When"])


if __name__ == "__main__":
    unittest.main()
