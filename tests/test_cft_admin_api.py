"""cft-admin-api skill: form check, call plan, call guards, job settings, report — all offline (no network)."""
import base64
import contextlib
import csv
import hashlib
import http.server
import importlib.util
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".github" / "skills" / "cft-admin-api" / "scripts"
ONBOARD = SCRIPTS / "cft_onboard.py"
CALL = SCRIPTS / "cft_call.py"
SECRET = "sentinel-secret-value-do-not-print"
EMAIL = "sentinel.person@example.invalid"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def clean_env(**extra) -> dict:
    keep = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "LANG")}
    return {**keep, **extra}


def ssh_rsa_b64(seed: bytes = b"k") -> str:
    blob = struct.pack(">I", 7) + b"ssh-rsa" + struct.pack(">I", 3) + b"\x01\x00\x01" + struct.pack(">I", 64) + seed * 64
    return base64.b64encode(blob).decode()


def ssh2_block(b64: str) -> str:
    lines = [b64[i:i + 70] for i in range(0, len(b64), 70)]
    return "\n".join(["---- BEGIN SSH2 PUBLIC KEY ----", 'Comment: "rsa-key-20261211 \\', 'continued"', *lines,
                      "---- END SSH2 PUBLIC KEY ----"])


def pgp_block(tag_byte: int = 0x99, kind: str = "PUBLIC") -> str:
    b64 = base64.b64encode(bytes([tag_byte, 0x01, 0x0D]) + b"\x04" + b"p" * 60).decode()
    return f"'-----BEGIN PGP {kind} KEY BLOCK-----\n\n{b64[:64]}\n{b64[64:]}\n=ab12\n-----END PGP {kind} KEY BLOCK-----"


HEADER = ["Response ID", "Timestamp", "Download Status", "Agency", "Is this application meant for Staging or Production?",
          "Which protocol will you be using for file transfers", "Which zone/environment is your app hosted on?",
          "Next step for Intranet GCC on AWS", "Next steps", "Next steps (HTTPS Internet)",
          "Please upload a screenshot showing your successful SFTP / HTTPS connectivity test to the CFT server",
          "Next step (IP address(es) / CIDR block(s))", "Do you want to subscribe to file event notification via webhook",
          "Webhook URL", "Webhook password", "Public key for SSH client authentication",
          "Do you require file transfer from GoBusiness to Agency?", "Do you require file encryption from GoBusiness to Agency?",
          "Public key for PGP file encryption", "Do you require file transfer from Agency to GoBusiness?",
          "Do you require file encryption from Agency to GoBusiness?", "Email address",
          "Please indicate preferred month of onboarding", "Please indicate preferred month for test support"]


def response(**over) -> dict:
    """Shape of kent-cft-onboarding.csv: HTTPS, Intranet — Others, webhook yes, GoBiz to agency encrypted."""
    r = {"Response ID": "6b1b5ce5a3e6fe5fe68d530d", "Timestamp": "11 Dec 2026 10:16:07 AM",
         "Download Status": "Success (with Downloaded Attachment)", "Agency": "National Environment Agency (NEA)",
         "Is this application meant for Staging or Production?": "Staging",
         "Which protocol will you be using for file transfers": "HTTPS",
         "Which zone/environment is your app hosted on?": "Intranet — Others",
         "Do you want to subscribe to file event notification via webhook": "Yes",
         "Webhook URL": "https://agency.example.invalid/api/webhooks/cft", "Webhook password": SECRET,
         "Do you require file transfer from GoBusiness to Agency?": "Yes",
         "Do you require file encryption from GoBusiness to Agency?": "Yes",
         "Public key for PGP file encryption": pgp_block(),
         "Do you require file transfer from Agency to GoBusiness?": "No", "Email address": EMAIL}
    r.update(over)
    return r


def export_csv(*responses, summary_rows: int = 5) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    for i in range(summary_rows):
        w.writerow([f"Summary {i}", "1"] + [""] * (len(HEADER) - 2))
    w.writerow(HEADER)
    for r in responses:
        w.writerow([r.get(h, "") for h in HEADER])
    return buf.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.run_dir = self.dir / "run"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text: str, name: str = "form.csv") -> Path:
        p = self.dir / name
        p.write_text(text, encoding="utf-8")
        return p

    def onboard(self, *args):
        return subprocess.run([sys.executable, "-B", str(ONBOARD), *args], capture_output=True, text=True,
                              env=clean_env(), timeout=30)

    def check(self, *responses, extra=(), summary_rows=5):
        csv_path = self.write(export_csv(*responses, summary_rows=summary_rows))
        return self.onboard("check", str(csv_path), "--env", "staging", "--out", str(self.run_dir), *extra)

    def all_outputs(self, r) -> str:
        files = "".join(p.read_text() for p in self.run_dir.rglob("*") if p.is_file()) if self.run_dir.exists() else ""
        return r.stdout + r.stderr + files

    def plan(self, *responses, extra=()):
        r = self.check(*responses, extra=extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        r2 = self.onboard("plan", str(self.run_dir / "request.json"), "--out", str(self.run_dir))
        self.assertEqual(r2.returncode, 0, r2.stderr)
        return json.loads((self.run_dir / "run-plan.json").read_text()), r2


class FormCheck(Base):
    def test_happy_https_row_never_copies_password_or_email(self):
        r = self.check(response())
        self.assertEqual(r.returncode, 0, r.stderr)
        req = json.loads((self.run_dir / "request.json").read_text())
        self.assertEqual((req["agency"]["code"], req["app_type"], req["zone"]), ("NEA", "HTTPS Client", "Intranet"))
        self.assertTrue(req["directions"]["gobiz_to_agency"]["encrypted"])
        self.assertFalse(req["directions"]["agency_to_gobiz"]["enabled"])
        self.assertTrue(req["contact_present"])
        out = self.all_outputs(r)
        self.assertNotIn(SECRET, out)
        self.assertNotIn(EMAIL, out)

    def test_sftp_ssh2_key_converted(self):
        b64 = ssh_rsa_b64()
        r = self.check(response(**{"Which protocol will you be using for file transfers": "SFTP",
                                   "Which zone/environment is your app hosted on?": "Intranet",
                                   "Public key for SSH client authentication": ssh2_block(b64)}))
        self.assertEqual(r.returncode, 0, r.stderr)
        req = json.loads((self.run_dir / "request.json").read_text())
        self.assertEqual(req["agency_ssh_public_key"], f"ssh-rsa {b64}")
        self.assertIn("converted from SSH2", r.stdout)

    def test_problems_listed_and_nothing_written(self):
        cases = {
            "ssh_public_key: required": {"Which protocol will you be using for file transfers": "SFTP"},
            "ssh_public_key: must be one line": {"Which protocol will you be using for file transfers": "SFTP",
                                                 "Public key for SSH client authentication": "ssh-ed25519 AAAA x"},
            "pgp_public_key: required": {"Public key for PGP file encryption": ""},
            "pgp_public_key: this is a private key": {"Public key for PGP file encryption": pgp_block(0x95, "PRIVATE")},
            "pgp_public_key: PGP block does not start": {"Public key for PGP file encryption": pgp_block(0x88)},
            "agency: expected": {"Agency": "National Environment Agency"},
            "agency: TEST is the test agency": {"Agency": "Test Agency (TEST)"},
            "env: form asks for prod": {"Is this application meant for Staging or Production?": "Production"},
            "zone: must name": {"Which zone/environment is your app hosted on?": "Cloud"},
            "webhook_url: required": {"Webhook URL": ""},
            "webhook_url: must be an https": {"Webhook URL": "http://agency.example.invalid/hook"},
            "directions: at least one": {"Do you require file transfer from GoBusiness to Agency?": "No"},
            "ip_addresses: required": {"Which protocol will you be using for file transfers": "SFTP",
                                       "Which zone/environment is your app hosted on?": "Internet",
                                       "Public key for SSH client authentication": f"ssh-rsa {ssh_rsa_b64()} me"},
        }
        for expected, over in cases.items():
            with self.subTest(expected=expected):
                r = self.check(response(**over))
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn(expected, r.stderr)
                self.assertIn("nothing written, no CFT call made", r.stderr)
                self.assertFalse((self.run_dir / "request.json").exists())
                self.assertNotIn(SECRET, r.stdout + r.stderr)

    def test_spec_limits_on_keys_and_webhooks(self):
        ago = 100 * 86400
        cases = {
            "the key expired on": pgp_signed_block(life=50 * 86400, created=days_from_now(-100)),
            "within a month": pgp_signed_block(life=ago + 10 * 86400, created=days_from_now(-100)),
        }
        for expected, key in cases.items():
            with self.subTest(expected=expected):
                r = self.check(response(**{"Public key for PGP file encryption": key}))
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn(f"pgp_public_key: {expected}" if "expired" in expected else expected, r.stderr)
        long_url = "https://agency.example.invalid/" + "a" * 200
        r = self.check(response(**{"Webhook URL": long_url}))
        self.assertIn(f"webhook_url: {len(long_url)} characters; CFT allows 200", r.stderr)
        for pw in ("x" * 7, "x" * 51):
            r = self.check(response(**{"Webhook password": pw}))
            self.assertEqual(r.returncode, 2)
            self.assertIn(f"webhook_password: must be 8-50 characters (CFT rule); the form's has {len(pw)}", r.stderr)
            self.assertNotIn(pw, r.stdout + r.stderr)

    def test_rotate_by_follows_the_agency_key_expiry(self):
        from datetime import datetime, timezone
        created, life = days_from_now(-10), 400 * 86400
        key = pgp_signed_block(life=life, created=created)
        plan, _ = self.plan(response(**{"Public key for PGP file encryption": key}))
        two = next(s for s in plan["steps"] if s["kind"] == "key" and s["body"]["keyType"] == "RECEIVER")
        self.assertEqual(two["body"]["rotateBy"],
                         datetime.fromtimestamp(created + life, timezone.utc).strftime("%Y-%m-%d"))

    def test_gobiz_pgp_key_checked_and_noted_when_not_needed(self):
        bad = self.write("not a key", "gobiz.asc")
        both = {"Do you require file transfer from Agency to GoBusiness?": "Yes",
                "Do you require file encryption from Agency to GoBusiness?": "Yes"}
        r = self.check(response(**both), extra=("--gobiz-pgp-pub", str(bad)))
        self.assertEqual(r.returncode, 2)
        self.assertIn("gobiz_pgp_pub: ", r.stderr)
        old = self.write(pgp_signed_block(life=50 * 86400, created=days_from_now(-100)), "old.asc")
        r = self.check(response(**both), extra=("--gobiz-pgp-pub", str(old)))
        self.assertIn("gobiz_pgp_pub: the key expired on", r.stderr)
        good = self.write(pgp_signed_block(), "good.asc")
        r = self.check(response(), extra=("--gobiz-pgp-pub", str(good)))           # agency → GoBiz not requested
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("gobiz_pgp_pub: given but agency to GoBiz encryption is not requested; not used", r.stdout)
        self.assertIsNone(json.loads((self.run_dir / "request.json").read_text())["gobiz_pgp_public_key"])

    def test_every_problem_reported_at_once(self):
        r = self.check(response(**{"Agency": "x", "Webhook URL": "", "Public key for PGP file encryption": ""}))
        self.assertEqual(r.returncode, 2)
        self.assertIn("3 problem(s)", r.stderr)

    def test_test_agency_allowed_with_flag(self):
        r = self.check(response(Agency="Test Agency (TEST)"), extra=("--allow-test",))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_two_responses_need_response_id(self):
        two = (response(), response(**{"Response ID": "second"}))
        r = self.check(*two)
        self.assertEqual(r.returncode, 2)
        self.assertIn("2 responses found", r.stderr)
        r = self.check(*two, extra=("--response-id", "second"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads((self.run_dir / "request.json").read_text())["source"]["response_id"], "second")

    def test_header_row_found_anywhere(self):
        for rows in (0, 2, 9):
            with self.subTest(summary_rows=rows):
                self.assertEqual(self.check(response(), summary_rows=rows).returncode, 0)

    def test_not_an_export(self):
        r = self.onboard("check", str(self.write("a,b\n1,2\n")), "--env", "staging", "--out", str(self.run_dir))
        self.assertEqual(r.returncode, 2)
        self.assertIn("no header row", r.stderr)

    def test_name_over_24_with_team_and_env_label_fix(self):
        both = response(**{"Do you require file transfer from Agency to GoBusiness?": "Yes",
                           "Do you require file encryption from Agency to GoBusiness?": "No"})
        r = self.check(both, extra=("--team", "eaisx"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("gobiz-to-nea-eaisx-staging is 26 characters", r.stderr)
        r = self.check(both, extra=("--team", "eaisx", "--env-label", "stg"))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_internet_sftp_with_ip_list(self):
        r = self.check(response(**{"Which protocol will you be using for file transfers": "SFTP",
                                   "Which zone/environment is your app hosted on?": "Internet",
                                   "Public key for SSH client authentication": f"ssh-rsa {ssh_rsa_b64()} me",
                                   "Next step (IP address(es) / CIDR block(s))": "203.0.113.5, 198.51.100.0/24"}))
        self.assertEqual(r.returncode, 0, r.stderr)
        req = json.loads((self.run_dir / "request.json").read_text())
        self.assertEqual(req["ip_allow_list"], {"needed": True, "entries": ["203.0.113.5/32", "198.51.100.0/24"]})

    def test_ip_given_for_https_is_a_note(self):
        r = self.check(response(**{"Next step (IP address(es) / CIDR block(s))": "203.0.113.5"}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("allow-list applies only to Internet SFTP", r.stdout)


class CallPlan(Base):
    m = load("cft_onboard", ONBOARD)

    def gobiz_key(self) -> str:
        p = self.dir / "gobiz.pub"
        p.write_text(f"ssh-rsa {ssh_rsa_b64(b'g')} engineer@laptop\n")
        return str(p)

    def test_both_directions_follow_the_guide(self):
        plan, _ = self.plan(response(**{"Do you require file transfer from Agency to GoBusiness?": "Yes",
                                        "Do you require file encryption from Agency to GoBusiness?": "Yes"}),
                            extra=("--gobiz-ssh-pub", self.gobiz_key()))
        steps = {s["name"]: s for s in plan["steps"]}
        self.assertEqual(list(steps), ["gobiz (nea)", "nea",
                                       "gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea",
                                       "cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea",
                                       "nea-uses-this-public-key-to-encrypt-files-via-cft-to-gobiz",
                                       "cft-uses-this-key-to-encrypt-files-from-nea-via-cft-to-gobiz",
                                       "gobiz-to-nea-staging", "nea-to-gobiz-staging"])
        gobiz = steps["gobiz (nea)"]["body"]
        self.assertEqual((gobiz["appZone"], gobiz["appType"], gobiz["sftpClientAuth"]),
                         ("Internet", "SFTP Client", "SSH Key AND Password"))
        self.assertNotIn("engineer@laptop", gobiz["sftpClientSSH"])
        self.assertIs(steps["nea"]["body"]["httpsspa"], False)
        out, back = steps["gobiz-to-nea-staging"]["body"], steps["nea-to-gobiz-staging"]["body"]
        self.assertEqual(out["vanityId"], out["workflowName"])
        self.assertEqual(out["senderApp"], {"appId": {"$ref": "app:gobiz (nea)"}})
        self.assertEqual(back["senderApp"], {"appId": {"$ref": "app:nea"}})
        self.assertEqual(out["metadata"], {"sender_agency": "GovTech", "receiver_agency": "NEA",
                                           "workflow_type": "inter-agency", "structured": True,
                                           "structured_data_types": "xlsx,xls", "others": True,
                                           "others_data_types": "doc, docx, jpeg, jpg, pdf, png, dfx",
                                           "description": "gobiz-to-nea-staging workflow"})
        self.assertEqual((back["metadata"]["sender_agency"], back["metadata"]["receiver_agency"]), ("NEA", "GovTech"))
        self.assertEqual(out["policyConfig"]["senderDecrypt"]["keyId"],
                         {"$ref": "key:gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea"})
        self.assertEqual(back["policyConfig"]["receiverEncrypt"],
                         {"type": "PGP", "keyId": {"$ref": "key:cft-uses-this-key-to-encrypt-files-from-nea-via-cft-to-gobiz"},
                          "format": "Binary"})
        self.assertEqual(back["policyConfig"]["allowedFileExt"], "doc,docx,jpeg,jpg,pdf,png,xls,xlsx,dfx")
        hooks_out = {h["webhookId"]["$ref"]: h["eventSubs"] for h in out["webhooks"]}
        hooks_back = {h["webhookId"]["$ref"]: h["eventSubs"] for h in back["webhooks"]}
        self.assertEqual(hooks_out, {
            "webhook:staging-cft-notification-service": ["File Not Clean", "File Decrypt Failure", "File Encrypt Failure"],
            "webhook:nea-staging-webhook": ["File Encrypt Failure", "File Ready For Download"]})
        self.assertEqual(hooks_back["webhook:staging-cft-webhook-consumer"], ["File Ready For Download"])
        self.assertEqual(hooks_back["webhook:nea-staging-webhook"], ["File Decrypt Failure", "File Not Clean"])
        back_step = steps["nea-to-gobiz-staging"]
        self.assertEqual(back_step["needs"], ["webhook:nea-staging-webhook", "webhook:staging-cft-notification-service",
                                              "webhook:staging-cft-webhook-consumer"])   # a person records these
        self.assertEqual(back_step["after"], [                                          # earlier creates make these
            "app:gobiz (nea)", "app:nea", "key:cft-uses-this-key-to-encrypt-files-from-nea-via-cft-to-gobiz",
            "key:nea-uses-this-public-key-to-encrypt-files-via-cft-to-gobiz"])
        self.assertIn("GoBiz PGP public key not given", steps[
            "cft-uses-this-key-to-encrypt-files-from-nea-via-cft-to-gobiz"]["blocked"])   # KEY 4 needs --gobiz-pgp-pub

    def test_one_direction_unencrypted_sftp(self):
        plan, _ = self.plan(response(**{"Which protocol will you be using for file transfers": "SFTP",
                                        "Public key for SSH client authentication": f"ssh-rsa {ssh_rsa_b64()} me",
                                        "Do you require file encryption from GoBusiness to Agency?": "No",
                                        "Do you want to subscribe to file event notification via webhook": "No"}),
                            extra=("--gobiz-ssh-pub", self.gobiz_key()))
        self.assertEqual([s["name"] for s in plan["steps"]], ["gobiz (nea)", "nea", "gobiz-to-nea-staging"])
        agency = plan["steps"][1]["body"]
        self.assertEqual((agency["appType"], agency["sftpClientAuth"]), ("SFTP Client", "SSH Key AND Password"))
        wf = plan["steps"][2]
        self.assertNotIn("policyConfig", wf["body"])
        self.assertEqual(wf["needs"], ["webhook:staging-cft-notification-service"])
        self.assertNotIn("Step 5a", [m["guide"] for m in plan["manual"]])

    def test_gobiz_app_blocked_without_ssh_key(self):
        plan, r = self.plan(response())
        self.assertIn("GoBiz SSH key not given", plan["steps"][0]["blocked"])
        self.assertIn("(1 blocked)", r.stdout)
        self.assertIn("Step 2", [m["guide"] for m in plan["manual"]])

    def test_manual_steps_and_markdown_have_no_secret(self):
        plan, r = self.plan(response(), extra=("--gobiz-ssh-pub", self.gobiz_key()))
        guides = [m["guide"] for m in plan["manual"]]
        self.assertEqual(guides, ["Step 6", "Step 7a", "Step 8", "Step 9", "Step 10"])   # keys are creates now
        md = (self.run_dir / "run-plan.md").read_text()
        self.assertIn("| 7 | ⏳ waiting | 👤 check portal → 🤖 create | Step 7 + 7a | Create workflow `gobiz-to-nea-staging`", md)
        self.assertIn("never copied by this tool", md)
        out = self.all_outputs(r)
        self.assertNotIn(SECRET, out)
        self.assertNotIn(EMAIL, out)

    def test_plan_order_says_who_and_puts_inputs_first(self):
        plan, _ = self.plan(response(**{"Do you require file transfer from Agency to GoBusiness?": "Yes",
                                        "Do you require file encryption from Agency to GoBusiness?": "Yes"}))
        steps = {s["id"]: s for s in plan["steps"]}
        guides = [steps[o["call"]]["guide"] if "call" in o else plan["manual"][o["manual"]]["guide"]
                  for o in plan["order"]]
        self.assertEqual(guides, ["Step 2", "Step 3", "Step 4.2", "Step 5b", "Step 5a", "Step 5a", "Step 5b", "Step 5b",
                                  "Step 6", "Step 7a", "Step 7 + 7a", "Step 7 + 7a", "Step 8", "Step 9", "Step 10"])
        self.assertEqual(len(plan["order"]), len(plan["steps"]) + len(plan["manual"]))
        recorded_at = {r: i for i, o in enumerate(plan["order"]) if "manual" in o
                       for r in plan["manual"][o["manual"]].get("record", [])}
        for i, o in enumerate(plan["order"]):
            if "call" in o:
                self.assertEqual(o["who"], "agent")
                for r in steps[o["call"]]["needs"]:
                    self.assertLess(recorded_at[r], i, f"{r} must be recorded before {steps[o['call']]['name']}")
                for r in steps[o["call"]]["after"]:
                    made_at = next(j for j, x in enumerate(plan["order"])
                                   if "call" in x and f"{steps[x['call']]['kind']}:{steps[x['call']]['name']}" == r)
                    self.assertLess(made_at, i, f"{r} must be created before {steps[o['call']]['name']}")
        step9 = next(o for o in plan["order"] if "manual" in o and plan["manual"][o["manual"]]["guide"] == "Step 9")
        self.assertEqual(step9["who"], "agent+person")
        md = (self.run_dir / "run-plan.md").read_text()
        self.assertIn("cannot list applications, keys or workflows", md)
        self.assertIn("| 1 | 👉 **now** · ▶️ ready | 👤 you | Step 2 |", md)
        self.assertIn("| 2 | ⛔ blocked | 👤 check portal → 🤖 create | Step 3 | Create app `gobiz (nea)`", md)
        self.assertIn("| 4 | ▶️ ready | 👤 you | Step 5b | Generate the GoBiz PGP key pair", md)
        self.assertIn("| 5 | ▶️ ready | 👤 check portal → 🤖 create | Step 5a | Create key "
                      "`gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea` (Sender, PGP, CFT makes the key pair, "
                      "tags gobiz-to-nea) |", md)
        self.assertIn("| 8 | ⛔ blocked | 👤 check portal → 🤖 create | Step 5b | Create key "
                      "`cft-uses-this-key-to-encrypt-files-from-nea-via-cft-to-gobiz`", md)

    def test_env_label_shortens_workflows_only(self):
        both = response(**{"Do you require file transfer from Agency to GoBusiness?": "Yes",
                           "Do you require file encryption from Agency to GoBusiness?": "No"})
        plan, _ = self.plan(both, extra=("--team", "eaisx", "--env-label", "stg", "--gobiz-ssh-pub", self.gobiz_key()))
        steps = {s["name"]: s for s in plan["steps"]}
        self.assertEqual(list(steps), ["gobiz (nea)", "nea-eaisx", "gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea",
                                       "cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea-eaisx",
                                       "gobiz-to-nea-eaisx-stg", "nea-eaisx-to-gobiz-stg"])
        hooks = {h["webhookId"]["$ref"] for s in plan["steps"] for h in s["body"].get("webhooks", [])}
        self.assertEqual(hooks, {"webhook:staging-cft-notification-service", "webhook:staging-cft-webhook-consumer",
                                 "webhook:nea-eaisx-staging-webhook"})
        step6 = next(m for m in plan["manual"] if m["guide"] == "Step 6")
        self.assertEqual(step6["record"], ["webhook:nea-eaisx-staging-webhook"])

    def test_key_steps_carry_guide_tags_and_names(self):
        both = response(**{"Do you require file transfer from Agency to GoBusiness?": "Yes",
                           "Do you require file encryption from Agency to GoBusiness?": "Yes"})
        plan, _ = self.plan(both, extra=("--team", "eaisx", "--env-label", "stg", "--gobiz-ssh-pub", self.gobiz_key()))
        keys = {s["name"]: s for s in plan["steps"] if s["kind"] == "key"}
        k1, k2 = "gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea", \
            "cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea-eaisx"
        k3, k4 = "nea-uses-this-public-key-to-encrypt-files-via-cft-to-gobiz", \
            "cft-uses-this-key-to-encrypt-files-from-nea-via-cft-to-gobiz"
        self.assertEqual(list(keys), [k1, k2, k3, k4])
        self.assertEqual({k: (s["guide"], s["op"]) for k, s in keys.items()},
                         {k1: ("Step 5a", "create-key"), k2: ("Step 5a", "create-key"),
                          k3: ("Step 5b", "create-key"), k4: ("Step 5b", "create-key")})
        one = keys[k1]["body"]
        self.assertEqual(one, {"keyName": k1, "keyType": "SENDER", "encryptionStandard": "PGP",
                               "rotationReminder": {"value": 1, "unit": "MONTH"}, "keyTags": ["gobiz-to-nea"]})
        two = keys[k2]["body"]                                          # the agency's key, Rotate By = 1 year
        self.assertEqual((two["keyType"], two["keyTags"]), ("RECEIVER", ["gobiz-to-nea-eaisx"]))
        self.assertTrue(two["publicKey"].startswith("-----BEGIN PGP PUBLIC KEY BLOCK-----"))
        self.assertEqual(two["rotateBy"], self.m.add_months(self.m.today(), 12))
        self.assertEqual(keys[k3]["body"]["keyTags"], ["nea-to-gobiz"])
        self.assertIn("GoBiz PGP public key not given", keys[k4]["blocked"])
        gen = next(m for m in plan["manual"] if m["guide"] == "Step 5b")
        self.assertIn("name and comment `GoBusiness Staging for file transfers from nea via cft`", gen["what"])
        self.assertIn("--gobiz-pgp-pub", gen["what"])
        self.assertNotIn("Step 5a", [m["guide"] for m in plan["manual"]])

        gobiz_pgp = self.dir / "gobiz.asc"                              # with the GoBiz key: KEY 4 can be created
        gobiz_pgp.write_text(pgp_signed_block())
        plan, _ = self.plan(both, extra=("--team", "eaisx", "--env-label", "stg", "--gobiz-ssh-pub", self.gobiz_key(),
                                         "--gobiz-pgp-pub", str(gobiz_pgp)))
        four = next(s for s in plan["steps"] if s["name"] == k4)
        kid = self.m.pgp_key_id(pgp_signed_block())
        self.assertNotIn("blocked", four)
        self.assertEqual((four["body"]["keyType"], four["body"]["keyTags"]), ("RECEIVER", ["nea-to-gobiz", kid]))
        self.assertEqual(four["body"]["publicKey"], pgp_signed_block())
        self.assertNotIn("Step 5b", [m["guide"] for m in plan["manual"]])
        md = (self.run_dir / "run-plan.md").read_text()
        self.assertIn("| Public Key | the GoBiz key given to `check --gobiz-pgp-pub` |", md)
        self.assertIn("add that PGP key ID as a second Key Tag in the portal", md)
    def test_plan_rejects_foreign_json(self):
        p = self.write("{}", "x.json")
        r = self.onboard("plan", str(p), "--out", str(self.run_dir))
        self.assertEqual(r.returncode, 1)
        self.assertIn("not a request.json", r.stderr)


class JobSettingsAndReport(Base):
    both = {"Do you require file transfer from Agency to GoBusiness?": "Yes",
            "Do you require file encryption from Agency to GoBusiness?": "Yes"}

    def record(self, name, id_, *extra):
        return self.onboard("record", str(self.run_dir), "--name", name, "--id", id_, *extra)

    def config(self):
        return self.onboard("config", str(self.run_dir), "--out", str(self.run_dir / "job-config"))

    def report(self):
        r = self.onboard("report", str(self.run_dir), "--out", str(self.run_dir / "run-report.md"))
        self.assertEqual(r.returncode, 0, r.stderr)
        return (self.run_dir / "run-report.md").read_text()

    def test_record_checks_id_name_and_overwrite(self):
        self.plan(response())
        self.assertEqual(self.record("gobiz (nea)", "not-a-ulid").returncode, 2)
        self.assertIn("not a name in this run", self.record("nobody", APP_ID).stderr)
        r = self.record("gobiz (nea)", APP_ID)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.record("gobiz (nea)", APP_ID).returncode, 0)  # same ID again is fine
        self.assertIn("already recorded", self.record("gobiz (nea)", KEY_ID).stderr)
        r = self.record("staging-cft-notification-service", KEY_ID)
        self.assertEqual(r.returncode, 0, r.stderr)
        items = json.loads((self.run_dir / "ids.json").read_text())["items"]
        self.assertEqual(items["app:gobiz (nea)"]["id"], APP_ID)
        self.assertEqual(items["webhook:staging-cft-notification-service"]["source"], "manual")
        self.assertEqual(self.record("other-key", KEY_ID, "--kind", "key").returncode, 0)

    def test_config_both_directions_match_job_yaml(self):
        self.plan(response(**self.both))
        self.record("gobiz (nea)", APP_ID)
        r = self.config()
        self.assertEqual(r.returncode, 0, r.stderr)
        out = self.run_dir / "job-config"
        send = (out / "send-to-agency-job.application-staging.yml.txt").read_text()
        recv = (out / "receive-from-agency-job.application-staging.yml.txt").read_text()
        self.assertIn("molb-sftp-send-to-agency-job/src/main/resources/application-staging.yml", send)
        self.assertIn("\n".join(["      NEA:", "        root:", "        upload-folders:",
                                 "          gobiz-to-nea-staging:",
                                 "            encryption-key: ${MOLB_PGP_FILE_ENCRYPTION_NEA_PUBLIC_KEY_BASE64}",
                                 "        sftp-credentials:", "          username: ${MOLB_INTERNET_CFT_NEA_USER_NAME}",
                                 "          password: ${MOLB_INTERNET_CFT_NEA_PASSWORD}",
                                 "          privateKey: ${MOLB_INTERNET_CFT_NEA_PRIVATE_KEY}"]), send)
        self.assertIn("\n".join(["        NEA:", "          agencyCode: NEA", "          download-folders:",
                                 "            nea-to-gobiz-staging:",
                                 "              decryption-key: ${MOLB_SFTP_PGP_FILE_ENCRYPTION_NEA_RECEIVER_PRIVATE_KEY_BASE64}",
                                 "          sftp-credentials:"]), recv)
        self.assertTrue(recv.rstrip().endswith("passphrase:"))
        tg = (out / "terragrunt-staging.txt").read_text()
        self.assertIn(f'MOLB_INTERNET_CFT_NEA_USER_NAME = "{APP_ID}"', tg)
        self.assertIn("deploy_fargate/staging/staging/terragrunt.hcl", tg)
        self.assertIn('MOLB_SFTP_PGP_FILE_ENCRYPTION_NEA_RECEIVER_PRIVATE_KEY_BASE64 = "<KMS ciphertext', tg)
        self.assertIn("npm run generate-terragrunt-config", tg)
        for line in send.splitlines() + recv.splitlines():
            m = re.match(r"\s+([a-z0-9-]+-(?:staging|stg)):", line)
            if m:
                self.assertLessEqual(len(m.group(1)), 24)

    def test_config_one_direction_without_gobiz_id(self):
        self.plan(response(**{"Do you require file encryption from GoBusiness to Agency?": "No"}))
        r = self.config()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("missing: app:gobiz (nea)", r.stdout)
        files = sorted(p.name for p in (self.run_dir / "job-config").iterdir())
        self.assertEqual(files, ["send-to-agency-job.application-staging.yml.txt", "terragrunt-staging.txt"])
        send = (self.run_dir / "job-config" / files[0]).read_text()
        self.assertIn("gobiz-to-nea-staging: {}  # no encryption", send)
        tg = (self.run_dir / "job-config" / "terragrunt-staging.txt").read_text()
        self.assertIn("not recorded yet", tg)
        self.assertNotIn("MOLB_PGP_FILE_ENCRYPTION_NEA", tg)

    def status(self) -> str:
        r = self.onboard("status", str(self.run_dir))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(r.stdout.split("## How to do it")[0], (self.run_dir / "run-plan.md").read_text())  # same view
        return r.stdout

    def done(self, row, *extra):
        return self.onboard("done", str(self.run_dir), "--row", str(row), *extra)

    def test_progress_shows_done_now_ready_and_waiting(self):
        self.plan(response(), extra=("--gobiz-ssh-pub", CallPlan.gobiz_key(self)))
        k1, k2 = "gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea", "cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea"
        st = self.status()
        self.assertIn("**0 of 10 steps done**", st)
        self.assertIn("| 👉 Now | #1 Create app `gobiz (nea)` — needs your portal check", st)
        self.assertIn(f"| ▶️ Also ready (any order) | #2 Create app `nea` · #3 Create key `{k1}` · #4 Create key `{k2}` "
                      "· #5 Step 6:", st)
        self.assertIn("#7 Create workflow `gobiz-to-nea-staging` (after #1, #2, #3, #4, #5, #6)", st)
        self.assertIn("#8 Step 8: Test the connection and a file transfer with the agency (after #1, #2, #3, #4, #7)", st)
        self.assertIn("| 7 | ⏳ waiting | 👤 check portal → 🤖 create | Step 7 + 7a |", st)
        self.assertIn("| after #1, #2, #3, #4, #5, #6 |", st)
        brief = self.onboard("status", str(self.run_dir), "--brief")
        self.assertEqual(brief.returncode, 0, brief.stderr)
        self.assertIn("| 👉 Now | #1 Create app `gobiz (nea)` — needs your portal check", brief.stdout)
        self.assertIn("## How to do it (the steps to do now)", brief.stdout)
        self.assertNotIn("## Plan (in order)", brief.stdout)

        out = self.record("gobiz (nea)", APP_ID).stdout          # record refreshes the progress
        self.assertIn("| ✅ Done | #1 Reuse app `gobiz (nea)` |", out)
        self.assertIn(f"| 1 | ✅ recorded | — | Step 3 | Reuse app `gobiz (nea)` (`{APP_ID}`), already in the portal |",
                      (self.run_dir / "run-plan.md").read_text())
        self.record("nea", ulid("NEA"))
        st = self.record(k1, K1_ID).stdout                     # a key already in the portal: recorded, not created
        self.assertIn(f"| 3 | ✅ recorded | — | Step 5a | Reuse key `{k1}` (`{K1_ID}`), already in the portal |", st)
        self.assertIn(f"| 👉 Now | #4 Create key `{k2}` — needs your portal check", st)
        for name, ident in ((k2, K2_ID), ("nea-staging-webhook", WH_ID), ("staging-cft-notification-service", ulid("GN"))):
            st = self.record(name, ident).stdout
        self.assertIn("| 👉 Now | #7 Create workflow `gobiz-to-nea-staging` — needs your portal check (not there yet?), "
                      "then your yes |", st)
        self.assertIn("**6 of 10 steps done**", st)
    def test_done_marks_only_person_steps_without_ids(self):
        self.plan(response(), extra=("--gobiz-ssh-pub", CallPlan.gobiz_key(self)))
        self.assertIn("is a CFT call", self.done(1).stderr)
        self.assertIn("is a CFT call", self.done(3).stderr)                     # a key create
        self.assertIn("is done when its IDs are recorded", self.done(5).stderr)
        self.assertIn("waits for rows #1, #2, #3, #4, #7", self.done(8).stderr)
        self.assertIn("--skip needs --note", self.done(10, "--skip").stderr)
        self.assertIn("plan has rows 1-10", self.done(11).stderr)
        self.assertFalse((self.run_dir / "progress.json").exists())
        r = self.done(10, "--skip", "--note", "agency already has the credentials")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("| ✅ Done | #10 Step 10: Pass the account details to the agency in a password-protected zip "
                      "(skipped) |", r.stdout)
        self.assertIn("| 10 | ⏭ skipped | — | Step 10 |", r.stdout)
        self.assertIn("— (agency already has the credentials) |", r.stdout)
        marks = json.loads((self.run_dir / "progress.json").read_text())["marks"]
        self.assertEqual(marks["step:Step 10"]["state"], "skipped")
        self.assertIn("⏭ **Step 10**", self.report())
        self.assertIn("## Progress", self.report())
        r = self.done(10, "--undo")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("| 10 | ⏳ waiting |", r.stdout)
        self.assertEqual(json.loads((self.run_dir / "progress.json").read_text())["marks"], {})

    def test_person_step_done_after_the_creates(self):
        self.plan(response(), extra=("--gobiz-ssh-pub", CallPlan.gobiz_key(self)))
        for name, ident in (("gobiz (nea)", APP_ID), ("nea", ulid("NEA")), ("gobiz-to-nea-staging", ulid("G2A"))):
            self.record(name, ident)
        st = self.status()
        self.assertIn("| 👉 Now | #3 Create key `gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea`", st)
        self.assertIn("waits for rows #3, #4", self.done(8).stderr)            # the test waits for the key creates too
        self.record("gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea", K1_ID)
        self.record("cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea", K2_ID)
        st = self.status()
        self.assertIn("#8 Step 8: Test the connection and a file transfer with the agency", st.split("⏳")[0])
        r = self.done(8)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("| 8 | ✅ done | — | Step 8 |", r.stdout)
        self.assertIn("✅ **Step 8**", self.report())


    def test_forms_give_portal_fields_and_values(self):
        self.plan(response(), extra=("--gobiz-ssh-pub", CallPlan.gobiz_key(self)))
        k1, k2 = "gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea", \
            "cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea"
        key_file = self.run_dir / "portal" / f"{k2}.asc"
        self.assertIn("BEGIN PGP PUBLIC KEY BLOCK", key_file.read_text())      # plan writes the agency's key
        self.record("gobiz (nea)", APP_ID)
        self.record("nea", ulid("NEA"))
        st = self.status()
        now = st.split("## How to do it (the steps to do now)")[1]
        self.assertIn(f"### #3 · 👉 now · Create key `{k1}`", now)
        self.assertIn("→ Keys → Project Selection: the staging project", now)
        for row in (f"| Find | `{k1}` |", f"| Key Name | `{k1}` |", "| Key Type | Sender |", "| Key Tags | `gobiz-to-nea` |",
                    "| Rotate By | set by CFT: 1 year after the create |", "| Rotation Reminder | 1 Month(s) |",
                    f"| Key Name | `{k2}` |", "| Key Type | Receiver |", "| Encryption Standard | PGP |",
                    f"| Public Key | the agency's key from the form (`portal/{k2}.asc`) |",
                    "| Webhook Name | `nea-staging-webhook` |",
                    "| Webhook URL | `https://agency.example.invalid/api/webhooks/cft` |", "| Zone | Intranet",
                    "| Find | `staging-cft-notification-service` |"):
            self.assertIn(row, now)
        self.assertIn("| Password | the webhook password from the form export", now)
        self.assertNotIn("### #7", now)                                       # waiting rows: in run-plan.md only
        self.assertNotIn(SECRET, st)
        st = self.record(k1, K1_ID).stdout                                    # a recorded key drops its forms
        self.assertNotIn(f"| Key Name | `{k1}` |", st)
        self.assertIn(f"| Key Name | `{k2}` |", st)
        md = (self.run_dir / "run-plan.md").read_text()
        for row in ("### #7 · ⏳ waiting · Create workflow `gobiz-to-nea-staging`", "| Find | `gobiz-to-nea-staging` |",
                    "| Sender Application | `gobiz (nea)` |", "| Receiver Application | `nea` |",
                    "| Workflow Vanity ID | `gobiz-to-nea-staging` |",
                    f"| Enable receiver encryption | ticked, PGP, key `{k2}`, Format Binary |",
                    "| Webhook `nea-staging-webhook` | File Encrypt Failure, File Ready For Download |",
                    f"`sftp -i ~/.ssh/nea.staging.private {APP_ID}@sftp-pw.cft.stack.gov.sg`",
                    f"| Client Id | `{ulid('NEA')}` |", "| Hostname | https://api.in.cft.stack.gov.sg |",
                    "`zip -e nea-https.staging.zip nea-https-credentials-details.staging.txt`",
                    "🤖 I can do this test for you (staging only), but it decrypts job credentials, so I need your "
                    "explicit permission first. Say: «yes, decrypt the NEA staging credentials for the Step 8 test»",
                    "`MOLB_INTERNET_CFT_NEA_PRIVATE_KEY`, `MOLB_INTERNET_CFT_NEA_PASSWORD`, "
                    "`MOLB_PGP_FILE_ENCRYPTION_NEA_PUBLIC_KEY_BASE64` from `molb-sftp-send-to-agency-job` staging "
                    "Terragrunt into 0600 files under `$TMPDIR`"):
            self.assertIn(row, md)
        self.assertNotIn(SECRET, md)
        self.assertNotIn(EMAIL, md)

    def test_report_lists_results_manual_steps_and_no_secret(self):
        self.plan(response(), extra=("--gobiz-ssh-pub", CallPlan.gobiz_key(self)))
        ids = {"schema": 1, "env": "staging", "items": {
            "app:gobiz (nea)": {"name": "gobiz (nea)", "kind": "app", "id": None, "status": 429,
                                "code": "QUOTA_EXCEEDED", "message": "quota"},
            "app:nea": {"name": "nea", "kind": "app", "id": None, "status": "unknown", "code": "runner_timeout"}}}
        (self.run_dir / "ids.json").write_text(json.dumps(ids))
        (self.run_dir / "calls.jsonl").write_text(json.dumps({"op": "create", "target": "gobiz (nea)", "status": 429}) + "\n")
        md = self.report()
        self.assertIn("| 1 | app | `gobiz (nea)` | ❌ 429 | QUOTA_EXCEEDED | — |", md)
        self.assertIn("| 2 | app | `nea` | ⚠️ unknown outcome | runner_timeout | — |", md)
        self.assertIn("| 3 | key | `gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea` | not run |", md)
        self.assertIn("| 5 | workflow | `gobiz-to-nea-staging` | not run |", md)
        self.assertIn("Create `gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea` (needs the developer's yes)", md)
        self.assertIn("`gobiz-to-nea-staging`: create or record `webhook:nea-staging-webhook`", md)
        self.assertIn("Check the portal for `nea`", md)
        self.assertIn("ask the CFT team", md)
        self.assertIn("not written yet", md)
        self.assertNotIn(SECRET, md)
        self.assertNotIn(EMAIL, md)

    def test_report_after_success_shows_ids_and_secret_location(self):
        self.plan(response(), extra=("--gobiz-ssh-pub", CallPlan.gobiz_key(self)))
        self.record("gobiz (nea)", APP_ID)
        (self.run_dir / "secrets.enc.json").write_text(json.dumps({"app:gobiz (nea)": {
            "key": "~/.cft-onboarding/run/key.pem", "scheme": "RSA-OAEP", "fields": {"sftpClientPassword": "Y2lwaGVy"}},
            "app:nea": {"key": "~/.cft-onboarding/run/key.pem", "scheme": "RSA-OAEP", "fields": {"clientSecret": "Y2lwaGVy"}}}))
        self.config()
        md = self.report()
        self.assertIn(f"| 1 | app | `gobiz (nea)` | ✅ recorded | — | {APP_ID} |", md)
        self.assertIn("sftpClientPassword — RSA-OAEP ciphertext", md)
        self.assertIn("GOBIZ_SSH_PASSWORD=\"$(python3", md)
        self.assertIn("'app:gobiz (nea)' sftpClientPassword | base64 -d | openssl pkeyutl -decrypt", md)
        self.assertIn("`job-config/terragrunt-staging.txt`", md)
        self.assertIn("AGENCY_CLIENTSECRET=\"$(python3", md)
        self.assertIn("'app:nea' clientSecret |", md)
        self.assertNotIn("Y2lwaGVy", md)


APP_ID = "01M891BQJZRNT65VNQ3QGTBC0X"
KEY_ID = "01KVQ7Q4EZBZHCT8M48C9REFDC"
STG_ENV = {"CFT_STG_TENANT_ID": "tenant", "CFT_STG_CLIENT_ID": "client", "CFT_STG_CLIENT_SECRET": SECRET}
PROD_ENV = {f"CFT_PROD_{v}": "x" for v in ("TENANT_ID", "CLIENT_ID", "CLIENT_SECRET", "SCOPE", "PROJECT_ID",
                                           "RUNNER_CLUSTER", "RUNNER_SERVICE", "RUNNER_CONTAINER")}


class CallGuards(Base):
    """cft_call.py in-process: the runner, token and key functions are mocked; nothing leaves the machine."""
    m = load("cft_call", CALL)

    def setUp(self):
        super().setUp()
        self.run_dir.mkdir()
        self.key_dir = self.dir / "keys"
        plan = {"schema": 1, "env": "staging", "steps": [
            {"name": "gobiz (nea)", "kind": "app", "op": "create-app", "needs": [],
             "body": {"appName": "gobiz (nea)", "appZone": "Internet", "appType": "SFTP Client"}},
            {"name": "nea", "kind": "app", "op": "create-app", "needs": [], "blocked": "",
             "body": {"appName": "nea", "appZone": "Intranet", "appType": "HTTPS Client", "httpsspa": False}},
            {"name": "gobiz-to-nea-staging", "kind": "workflow", "op": "create-workflow",
             "needs": ["key:k1"], "body": {"workflowName": "gobiz-to-nea-staging",
                                           "senderApp": {"appId": {"$ref": "app:gobiz (nea)"}},
                                           "policyConfig": {"senderDecrypt": {"keyId": {"$ref": "key:k1"}}}}},
            {"name": "blocked-app", "kind": "app", "op": "create-app", "needs": [], "blocked": "GoBiz SSH key not given",
             "body": {}}]}
        (self.run_dir / "run-plan.json").write_text(json.dumps(plan))
        self.remote = mock.Mock(return_value={"status": 200, "body": {"status": "ok"}, "enc": {}, "lost": []})
        self.patches = [mock.patch.object(self.m, "find_task", return_value="arn:aws:ecs:task/1"),
                        mock.patch.object(self.m, "mint_token", return_value="tok"),
                        mock.patch.object(self.m, "run_remote", self.remote),
                        mock.patch.object(self.m, "run_key", return_value=(self.dir / "k.pem", "PUB")),
                        mock.patch.object(self.m, "decrypt_probe", side_effect=lambda k, v: "probe"),
                        mock.patch.object(self.m.pysecrets, "token_hex", return_value="probe"),
                        mock.patch.dict(os.environ, {**STG_ENV, "CFT_ONBOARDING_KEY_DIR": str(self.key_dir)})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        super().tearDown()

    def call(self, *args, env="staging"):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.m.main(["--env", env, "--run", str(self.run_dir), *args])
        return code, out.getvalue(), err.getvalue()

    def ids(self) -> dict:
        return json.loads((self.run_dir / "ids.json").read_text())

    def set_ids(self, items: dict):
        (self.run_dir / "ids.json").write_text(json.dumps({"schema": 1, "env": "staging", "items": items}))

    def assert_refused(self, args, text, env="staging"):
        code, out, err = self.call(*args, env=env)
        self.assertEqual(code, 1, out + err)
        self.assertIn(text, err)
        self.remote.assert_not_called()
        self.m.mint_token.assert_not_called()
        return err

    def test_create_refused_without_write(self):
        self.assert_refused(["create", "nea"], "re-run with --write")

    def test_health_needs_no_token_and_uses_the_spec_prefix(self):
        code, _, err = self.call("health")
        self.assertEqual(code, 0, err)
        self.m.mint_token.assert_not_called()                        # spec: health is public (security: [])
        self.assertEqual(self.remote.call_args[0][2], self.m.NO_TOKEN)
        self.assertEqual(self.remote.call_args[0][3]["path"], "/admin/v1/health")
        with mock.patch.dict(os.environ, {"CFT_STG_API_PREFIX": "/admin"}):   # the path the 14-16 Dec calls used
            self.call("health")
        self.assertEqual(self.remote.call_args[0][3]["path"], "/admin/health")
        with mock.patch.dict(os.environ, {"CFT_STG_API_PREFIX": "admin/v1; rm"}):
            code, _, err = self.call("health")
        self.assertEqual(code, 1)
        self.assertIn("must look like /admin/v1", err)

    def test_reads_take_a_ulid_only_and_save_keys_and_webhooks(self):
        self.assert_refused(["read-workflow", "gobiz-to-nea-staging"], "the vanity ID is not accepted")
        self.assert_refused(["read-key", "not-a-ulid"], "26-character key ID")
        self.remote.return_value = {"status": 200, "enc": {}, "lost": [], "body": {
            "keyId": KEY_ID, "keyName": "k1", "keyType": "SENDER", "publicKey": "-----BEGIN PGP PUBLIC KEY BLOCK-----"}}
        code, out, err = self.call("read-key", KEY_ID.lower())          # lower case is turned into upper case
        self.assertEqual(code, 0, err)
        self.assertEqual(self.remote.call_args[0][3]["path"], f"/admin/v1/keys/{KEY_ID}")
        self.assertEqual(json.loads((self.run_dir / "existing" / f"key-{KEY_ID}.json").read_text())["kind"], "key")
        self.remote.return_value = {"status": 200, "enc": {}, "lost": [], "body": {
            "webhookId": WH_ID, "webhookName": "nea-staging-webhook", "zone": "Intranet", "webhookPassword": SECRET}}
        code, out, err = self.call("read-webhook", WH_ID)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.remote.call_args[0][3]["path"], f"/admin/v1/webhooks/{WH_ID}")
        saved = (self.run_dir / "existing" / f"webhook-{WH_ID}.json").read_text()
        self.assertIn("nea-staging-webhook", saved)
        self.assertNotIn(SECRET, out + err + saved)

    def add_step(self, step: dict):
        plan = json.loads((self.run_dir / "run-plan.json").read_text())
        plan["steps"].append(step)
        (self.run_dir / "run-plan.json").write_text(json.dumps(plan))

    def test_key_create_saves_the_public_key_and_says_what_a_person_adds(self):
        body = {"keyName": "k1", "keyType": "SENDER", "encryptionStandard": "PGP",
                "rotationReminder": {"value": 1, "unit": "MONTH"}, "keyTags": ["gobiz-to-nea"]}
        self.add_step({"name": "k1", "kind": "key", "op": "create-key", "needs": [], "after": [], "body": body})
        pub = pgp_signed_block()
        self.remote.return_value = {"status": 201, "enc": {}, "lost": [], "body": {
            "keyId": K1_ID, "keyName": "k1", "keyType": "SENDER", "keyStatus": "ACTIVE", "publicKey": pub,
            "rotateBy": "2027-12-22"}}
        code, out, err = self.call("--write", "create", "k1")
        self.assertEqual(code, 0, err)
        payload = self.remote.call_args[0][3]
        self.assertEqual((payload["method"], payload["path"]), ("POST", "/admin/v1/keys"))
        self.assertEqual(payload["body"], {"projectId": "01HKNY9FQR83XA52QTV0ZTKT3E", **body})
        self.assertNotIn("pub", payload)                               # no one-time secret in a key create
        self.assertEqual((self.run_dir / "keys" / "k1.asc").read_text(), pub + "\n")
        kid = load("cft_onboard", ONBOARD).pgp_key_id(pub)
        self.assertIn(f"CFT 201 OK — ID {K1_ID}", out)
        self.assertIn(f"pgpKeyId: {kid}", out)
        self.assertIn(f"add its PGP key ID {kid} as a second Key Tag", out)
        self.assertNotIn("BEGIN PGP", out)                             # the file, not the block, on screen
        item = self.ids()["items"]["key:k1"]
        self.assertEqual((item["id"], item["fields"]["publicKeyFile"]), (K1_ID, "keys/k1.asc"))
        self.assertNotIn("publicKey", item["fields"])

    def test_workflow_waits_for_the_creates_before_it(self):
        self.add_step({"name": "wf2", "kind": "workflow", "op": "create-workflow", "needs": [],
                       "after": ["app:gobiz (nea)", "key:k1"], "body": {"workflowName": "wf2"}})
        self.set_ids({"app:gobiz (nea)": {"id": APP_ID}})
        self.assert_refused(["--write", "create", "wf2"], "create or record these first: key:k1")
        self.add_step({"name": "hook", "kind": "webhook", "op": "create-webhook", "needs": [], "body": {}})
        self.assert_refused(["--write", "create", "hook"], "is a webhook: the Admin API create for it is not used")

    def test_cft_errors_say_what_to_do(self):
        for status, code, retry, text in ((422, "VALIDATION_FAILED", None, "checked the values and refused them"),
                                          (429, "QUOTA_EXCEEDED", None, "100 applications, 50 workflows"),
                                          (429, "RATE_LIMITED", "37", "50 calls per 2 minutes per source IP, all "
                                                                      "endpoints): wait 37 s")):
            self.set_ids({})
            self.remote.return_value = {"status": status, "enc": {}, "lost": [], "retry_after": retry,
                                        "body": {"code": code, "message": "m", "details": [
                                            {"field": "rotateBy", "issue": "must be in the future"}]}}
            rc, _, err = self.call("--write", "create", "nea")
            self.assertEqual(rc, 3, err)
            self.assertIn(text, err)
            self.assertIn("rotateBy: must be in the future", err)

    def test_app_create_without_its_one_time_secret_warns(self):
        self.remote.return_value = {"status": 201, "enc": {}, "lost": [], "rate_left": "41",
                                    "body": {"clientId": APP_ID, "appName": "nea"}}
        code, out, err = self.call("--write", "create", "nea")
        self.assertEqual(code, 0, err)
        self.assertIn("CFT returned no clientSecret for 'nea'", err)
        self.assertIn(f"CFT 201 OK — ID {APP_ID} (41 calls left in this 2-minute window)", out)

    def test_prod_refused_until_switched_on(self):
        self.assert_refused(["health"], "status is not 'active'", env="prod")
        with mock.patch.object(self.m, "skill_status", return_value="active"):
            self.assert_refused(["health"], "missing CFT_PROD_TENANT_ID", env="prod")
            with mock.patch.dict(os.environ, PROD_ENV):
                self.assert_refused(["health"], "runner is not ready", env="prod")
                with mock.patch.dict(os.environ, {"CFT_PROD_RUNNER_READY": "1"}):
                    self.assert_refused(["health"], '--confirm-prod "health"', env="prod")
                    self.assert_refused(["--confirm-prod", "health x", "health"], "--confirm-prod", env="prod")
                    code, _, err = self.call("--confirm-prod", "health", "health", env="prod")
                    self.assertEqual(code, 0, err)

    def test_skill_is_poc_so_prod_is_off(self):
        self.assertEqual(self.m.skill_status(), "poc")

    def test_duplicate_unknown_and_409_refused(self):
        self.set_ids({"app:nea": {"id": APP_ID, "status": 201}})
        self.assert_refused(["--write", "create", "nea"], f"exists, ID {APP_ID}")
        self.set_ids({"app:nea": {"id": None, "status": "unknown"}})
        self.assert_refused(["--write", "create", "nea"], "unknown outcome")
        self.set_ids({"app:nea": {"id": None, "status": "exists_in_cft"}})
        self.assert_refused(["--write", "create", "nea"], "already exists in CFT")

    def test_blocked_waiting_and_unknown_steps_refused(self):
        self.assert_refused(["--write", "create", "blocked-app"], "blocked: GoBiz SSH key not given")
        self.assert_refused(["--write", "create", "gobiz-to-nea-staging"], "create or record these first: key:k1")
        self.assert_refused(["--write", "create", "nope"], "no plan step named")
        self.assert_refused(["read-app", "not-an-id"], "26-character")

    def test_refusal_makes_no_network_or_process_call(self):
        with mock.patch.object(self.m.subprocess, "run", side_effect=AssertionError("subprocess")), \
                mock.patch.object(self.m.urllib.request, "urlopen", side_effect=AssertionError("network")):
            self.assert_refused(["create", "nea"], "--write")
            self.assert_refused(["--write", "create", "blocked-app"], "blocked")

    def test_read_app_lists_fields_and_hides_secrets(self):
        self.remote.return_value = {"status": 200, "enc": {}, "lost": [], "body": {
            "clientId": APP_ID, "appName": "hsa - intranet", "appType": "SFTP Client", "sftpClientPassword": SECRET}}
        code, out, err = self.call("read-app", APP_ID)
        self.assertEqual(code, 0, err)
        self.assertIn("appName: hsa - intranet", out)
        self.assertNotIn(SECRET, out + err)
        payload = self.remote.call_args[0][3]
        self.assertEqual((payload["method"], payload["path"]), ("GET", f"/admin/v1/applications/{APP_ID}"))
        saved = json.loads((self.run_dir / "existing" / f"app-{APP_ID}.json").read_text())
        self.assertEqual((saved["kind"], saved["id"], saved["fields"]["appType"]), ("app", APP_ID, "SFTP Client"))
        self.assertNotIn(SECRET, json.dumps(saved))

    def test_read_workflow_shows_nested_fields_and_hides_nested_secrets(self):
        self.remote.return_value = {"status": 200, "enc": {}, "lost": [], "body": {
            "workflowId": APP_ID, "workflowName": "gobiz-to-nea-staging",
            "policyConfig": {"receiverEncrypt": {"type": "PGP", "keyId": KEY_ID, "privateKey": SECRET}},
            "webhooks": [{"webhookId": KEY_ID, "eventSubs": ["File Not Clean"], "password": SECRET}]}}
        code, out, err = self.call("read-workflow", APP_ID)
        self.assertEqual(code, 0, err)
        self.assertIn(f'"keyId": "{KEY_ID}"', out)
        self.assertIn("for cft_onboard.py reconcile", out)
        saved = (self.run_dir / "existing" / f"workflow-{APP_ID}.json").read_text()
        self.assertIn(KEY_ID, saved)
        self.assertNotIn(SECRET, out + err + saved)

    def test_create_201_records_id_and_ciphertext_only(self):
        self.remote.return_value = {"status": 201, "probe": "x", "lost": [],
                                    "enc": {"clientSecret": base64.b64encode(b"ciphertext").decode()},
                                    "body": {"clientId": APP_ID, "projectId": "P", "appName": "nea"}}
        code, out, err = self.call("--write", "create", "nea")
        self.assertEqual(code, 0, err)
        self.assertIn(f"ID {APP_ID}", out)
        payload = self.remote.call_args[0][3]
        self.assertEqual(payload["body"]["projectId"], "01HKNY9FQR83XA52QTV0ZTKT3E")
        self.assertEqual(payload["secret_fields"], ["clientSecret", "sftpClientPassword"])
        item = self.ids()["items"]["app:nea"]
        self.assertEqual((item["id"], item["status"]), (APP_ID, 201))
        sec = self.run_dir / "secrets.enc.json"
        self.assertEqual(oct(sec.stat().st_mode & 0o777), "0o600")
        self.assertEqual(json.loads(sec.read_text())["app:nea"]["scheme"], "RSA-OAEP")
        self.assert_no_secret(out + err)
        code, _, err = self.call("--write", "create", "nea")
        self.assertIn("never created twice", err)

    def test_create_resolves_refs_from_ids(self):
        self.set_ids({"app:gobiz (nea)": {"id": APP_ID}, "key:k1": {"id": KEY_ID}})
        self.remote.return_value = {"status": 201, "enc": {}, "lost": [], "body": {"workflowId": "WF1"}}
        code, _, err = self.call("--write", "create", "gobiz-to-nea-staging")
        self.assertEqual(code, 0, err)
        body = self.remote.call_args[0][3]["body"]
        self.assertEqual(body["senderApp"], {"appId": APP_ID})
        self.assertEqual(body["policyConfig"]["senderDecrypt"]["keyId"], KEY_ID)
        self.assertNotIn("pub", self.remote.call_args[0][3])

    def test_create_429_recorded_with_code_and_retry_after(self):
        self.remote.return_value = {"status": 429, "probe": "x", "enc": {}, "lost": [], "retry_after": "60",
                                    "body": {"code": "QUOTA_EXCEEDED", "message": "Project application quota reached"}}
        code, _, err = self.call("--write", "create", "nea")
        self.assertEqual(code, 3)
        self.assertIn("CFT 429 QUOTA_EXCEEDED", err)
        item = self.ids()["items"]["app:nea"]
        self.assertEqual((item["status"], item["code"], item["retry_after"], item["id"]),
                         (429, "QUOTA_EXCEEDED", "60", None))
        self.assertIn('"code": "QUOTA_EXCEEDED"', (self.run_dir / "calls.jsonl").read_text())

    def test_create_validation_details_and_409(self):
        self.remote.return_value = {"status": 400, "probe": "x", "enc": {}, "lost": [], "body": {
            "code": "VALIDATION_ERROR", "message": "bad", "details": [{"field": "appName", "issue": "too long"}]}}
        code, _, err = self.call("--write", "create", "nea")
        self.assertEqual(code, 3)
        self.assertIn("- appName: too long", err)
        self.remote.return_value = {"status": 409, "probe": "x", "enc": {}, "lost": [],
                                    "body": {"code": "CONFLICT", "message": "exists"}}
        code, _, err = self.call("--write", "create", "nea")
        self.assertIn("record it", err)
        self.assertEqual(self.ids()["items"]["app:nea"]["status"], "exists_in_cft")

    def test_runner_timeout_on_create_is_unknown(self):
        self.remote.return_value = {"error": "runner_timeout"}
        code, _, err = self.call("--write", "create", "nea")
        self.assertEqual(code, 1)
        self.assertIn("outcome unknown", err)
        self.assertEqual(self.ids()["items"]["app:nea"]["status"], "unknown")

    def test_encrypt_failure_before_send_allows_retry(self):
        self.remote.return_value = {"error": "encrypt_failed"}
        code, _, err = self.call("--write", "create", "nea")
        self.assertIn("not sent to CFT", err)
        self.assertEqual(self.ids()["items"]["app:nea"]["status"], "error")
        self.remote.return_value = {"status": 201, "probe": "x", "enc": {}, "lost": [], "body": {"clientId": APP_ID}}
        self.assertEqual(self.call("--write", "create", "nea")[0], 0)

    def test_secret_lost_after_create_keeps_id(self):
        self.remote.return_value = {"status": 201, "probe": "x", "enc": {}, "lost": ["clientSecret"],
                                    "body": {"clientId": APP_ID}}
        code, _, err = self.call("--write", "create", "nea")
        self.assertEqual(code, 0)
        self.assertIn("reset it in the CFT portal", err)
        self.assertEqual(self.ids()["items"]["app:nea"]["secrets_discarded"], ["clientSecret"])

    def test_selftest_needs_no_token(self):
        self.remote.return_value = {"enc": {}, "lost": [], "probe": "x"}
        code, out, err = self.call("selftest")
        self.assertEqual(code, 0, err)
        self.assertIn("encryption round trip works", out)
        self.m.mint_token.assert_not_called()
        self.assertNotIn("path", self.remote.call_args[0][3])
        self.m.decrypt_probe.side_effect = lambda k, v: "other"
        self.assertEqual(self.call("selftest")[0], 1)

    def test_token_refusal_reported_without_call(self):
        self.m.mint_token.side_effect = self.m.Refused("missing settings: CFT_STG_CLIENT_SECRET")
        code, _, err = self.call("read-app", APP_ID)
        self.assertEqual(code, 1)
        self.assertIn("CFT_STG_CLIENT_SECRET", err)
        self.remote.assert_not_called()

    def assert_no_secret(self, text):
        self.assertNotIn(SECRET, text)
        for p in self.run_dir.rglob("*"):
            if p.is_file():
                self.assertNotIn(SECRET, p.read_text())


class CallTransport(unittest.TestCase):
    """Token request and runner command: the client secret never reaches a command line."""
    m = load("cft_call_t", CALL)

    def test_token_secret_only_in_post_body(self):
        seen = {}

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout):
            seen.update(url=req.full_url, data=req.data.decode(), method=req.get_method())
            return Resp(json.dumps({"access_token": "tok"}).encode())

        with mock.patch.dict(os.environ, STG_ENV), mock.patch.object(self.m.urllib.request, "urlopen", fake_urlopen):
            self.assertEqual(self.m.mint_token(self.m.env_cfg("staging")), "tok")
        self.assertEqual(seen["method"], "POST")
        self.assertNotIn(SECRET, seen["url"])
        self.assertIn("client_secret=" + SECRET, seen["data"])
        self.assertIn("scope=api%3A%2F%2F1d52a527", seen["data"])

    def test_missing_token_settings_named(self):
        with mock.patch.dict(os.environ, {"CFT_STG_TENANT_ID": "", "CFT_STG_CLIENT_ID": "", "CFT_STG_CLIENT_SECRET": ""}):
            with self.assertRaises(self.m.Refused) as e:
                self.m.mint_token(self.m.env_cfg("staging"))
        self.assertIn("CFT_STG_TENANT_ID, CFT_STG_CLIENT_ID, CFT_STG_CLIENT_SECRET", str(e.exception))

    def test_runner_command_has_no_client_secret_and_parses_marker(self):
        argv = {}

        def fake_run(cmd, **kw):
            argv["cmd"] = cmd
            return subprocess.CompletedProcess(cmd, 0, stdout='noise\r\nCFTRESULT:{"status": 200, "body": {}}\r\n'
                                                              "Exiting session\n", stderr="")

        with mock.patch.dict(os.environ, STG_ENV), mock.patch.object(self.m.subprocess, "run", fake_run):
            res = self.m.run_remote(self.m.env_cfg("staging"), "arn:task", "tok", {"method": "GET", "path": "/x"}, 5)
        self.assertEqual(res["status"], 200)
        self.assertNotIn(SECRET, " ".join(argv["cmd"]))
        self.assertEqual(argv["cmd"][:3], ["aws", "ecs", "execute-command"])

    def test_runner_without_marker_or_timeout(self):
        def no_marker(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 255, stdout="raw noise " + SECRET, stderr="")

        with mock.patch.object(self.m.subprocess, "run", no_marker):
            res = self.m.run_remote(self.m.env_cfg("staging"), "t", "tok", {}, 5)
        self.assertEqual(res["error"], "no_result_line")
        self.assertNotIn(SECRET, json.dumps(res))
        with mock.patch.object(self.m.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("aws", 5)):
            self.assertEqual(self.m.run_remote(self.m.env_cfg("staging"), "t", "tok", {}, 5), {"error": "runner_timeout"})


@unittest.skipUnless(shutil.which("openssl"), "openssl not installed")
class RemoteProgram(unittest.TestCase):
    """Runs the in-runner program locally against a fake CFT server, with a real run key."""
    m = load("cft_call_r", CALL)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def serve(self, status, body):
        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_port}"

    def run_program(self, base, pub):
        cfg = {"pub": pub, "probe": "p1", "method": "POST", "path": "/admin/applications", "body": {"a": 1},
               "secret_fields": ["clientSecret", "sftpClientPassword"], "base": base}
        env = clean_env(T="tok", P=base64.b64encode(zlib.compress(json.dumps(cfg).encode())).decode())
        r = subprocess.run([sys.executable, "-I", "-c", self.m.REMOTE], capture_output=True, text=True, env=env,
                           timeout=60)
        line = [x for x in r.stdout.splitlines() if x.startswith("CFTRESULT:")]
        self.assertEqual(len(line), 1, r.stdout + r.stderr)
        return r, json.loads(line[0][len("CFTRESULT:"):])

    def test_one_time_secret_encrypted_and_decryptable(self):
        with mock.patch.dict(os.environ, {"CFT_ONBOARDING_KEY_DIR": str(self.dir / "keys")}):
            key, pub = self.m.run_key(self.dir / "run-x")
        self.assertEqual(oct(key.stat().st_mode & 0o777), "0o600")
        self.assertEqual(oct(key.parent.stat().st_mode & 0o777), "0o700")
        base = self.serve(201, {"clientId": APP_ID, "clientSecret": SECRET})
        r, res = self.run_program(base, pub)
        self.assertNotIn(SECRET, r.stdout + r.stderr)
        self.assertEqual(res["status"], 201)
        self.assertNotIn("clientSecret", res["body"])
        self.assertEqual(self.m.decrypt_probe(key, res["enc"]["clientSecret"]), SECRET)
        self.assertEqual(self.m.decrypt_probe(key, res["probe"]), "p1")

    def test_bad_public_key_stops_before_send(self):
        base = self.serve(201, {"clientId": APP_ID, "clientSecret": SECRET})
        _, res = self.run_program(base, "not a key")
        self.assertEqual(res, {"error": "encrypt_failed"})


def ulid(tail: str) -> str:
    return "01K76" + "0" * (21 - len(tail)) + tail


GOBIZ_ID, NEA_ID, G2A_ID, A2G_ID = ulid("GB"), ulid("NEA"), ulid("G2A"), ulid("A2G")
K1_ID, K2_ID, WH_ID = ulid("K1"), ulid("K2"), ulid("WH")
ED_PUB = "ssh-ed25519 " + base64.b64encode(struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32)
                                          + b"e" * 32).decode()
ED_OTHER = "ssh-ed25519 " + base64.b64encode(struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32)
                                            + b"o" * 32).decode()


def v4_key_packet(created: int = 1765000000) -> bytes:
    """A complete RFC 4880 v4 public key packet body (RSA), so the key ID can be computed."""
    mpi = lambda b: struct.pack(">H", (len(b) - 1) * 8 + b[0].bit_length()) + b
    return b"\x04" + struct.pack(">I", created) + b"\x01" + mpi(b"\xc3" + b"\x11" * 255) + mpi(b"\x01\x00\x01")


def pgp_signed_block(life=None, created=None, other_issuer=False) -> str:
    """v4 key + user ID + one positive self-certification: hashed creation time (2) and key expiration time (9,
    seconds after the key's creation), unhashed issuer (16). other_issuer: someone else's certification."""
    created = created or 1765000000
    body = v4_key_packet(created)
    fpr = hashlib.sha1(b"\x99" + struct.pack(">H", len(body)) + body).digest()
    sub = lambda t, d: bytes([len(d) + 1, t]) + d
    hashed = sub(2, struct.pack(">I", created)) + (sub(9, struct.pack(">I", life)) if life else b"")
    unhashed = sub(16, b"\x22" * 8 if other_issuer else fpr[-8:])
    sig = (bytes([4, 0x13, 1, 8]) + struct.pack(">H", len(hashed)) + hashed + struct.pack(">H", len(unhashed))
           + unhashed + b"\xab\xcd" + struct.pack(">H", 8) + b"\x01")
    uid = b"GoBusiness Staging"
    data = (b"\x99" + struct.pack(">H", len(body)) + body + bytes([0xB4, len(uid)]) + uid
            + b"\x89" + struct.pack(">H", len(sig)) + sig)
    b64 = base64.b64encode(data).decode()
    return ("-----BEGIN PGP PUBLIC KEY BLOCK-----\n\n" + "\n".join(b64[i:i + 64] for i in range(0, len(b64), 64))
            + "\n=ab12\n-----END PGP PUBLIC KEY BLOCK-----")


def days_from_now(days: int) -> int:
    import time
    return int(time.time()) + days * 86400


def pgp_v4_block() -> str:
    body = v4_key_packet()
    b64 = base64.b64encode(b"\x99" + struct.pack(">H", len(body)) + body).decode()
    return ("-----BEGIN PGP PUBLIC KEY BLOCK-----\n\n" + "\n".join(b64[i:i + 64] for i in range(0, len(b64), 64))
            + "\n=ab12\n-----END PGP PUBLIC KEY BLOCK-----")


class Reconcile(Base):
    """The agency is already in CFT (NEA on staging over SFTP since Oct 2025); the form now asks for HTTPS."""

    def setUp(self):
        super().setUp()
        self.ssh = self.write(ED_OTHER + " new-pair\n", "gobiz.pub")

    def nea_existing(self, nea_type="SFTP Client", g2a_policy=None, g2a_hooks=1, a2g=True, slug="nea",
                     label="staging", extra_apps=None, extra_wfs=None):
        apps = {GOBIZ_ID: {"clientId": GOBIZ_ID, "appName": "gobiz(nea)", "appZone": "Internet",
                           "appType": "SFTP Client", "sftpClientSSH": ED_PUB + " gobiz"},
                NEA_ID: {"clientId": NEA_ID, "appName": slug, "appZone": "Intranet", "appType": nea_type}}
        pc = {"sensitive": "yes", "senderDecrypt": {"type": "PGP", "keyId": K1_ID},
              "receiverEncrypt": {"type": "PGP", "keyId": K2_ID, "format": "Binary"}} if g2a_policy is None else g2a_policy
        g2a = f"gobiz-to-{slug}-{label}"
        wfs = {G2A_ID: {"workflowId": G2A_ID, "workflowName": g2a, "vanityId": g2a,
                        "status": "Active", "senderApp": {"appId": GOBIZ_ID}, "receiverApp": {"appId": NEA_ID},
                        "policyConfig": pc, "webhooks": [{"webhookId": WH_ID, "eventSubs": ["File Not Clean"]}] * g2a_hooks}}
        if a2g:
            wfs[A2G_ID] = {"workflowId": A2G_ID, "workflowName": f"{slug}-to-gobiz-{label}", "status": "Active",
                           "senderApp": {"appId": NEA_ID}, "receiverApp": {"appId": GOBIZ_ID}, "webhooks": []}
        apps.update(extra_apps or {})
        wfs.update(extra_wfs or {})
        folder = self.run_dir / "existing"
        folder.mkdir(exist_ok=True)
        for kind, items in (("app", apps), ("workflow", wfs)):
            for i, f in items.items():   # the shape cft_call.py save_existing writes
                (folder / f"{kind}-{i}.json").write_text(json.dumps({"kind": kind, "id": i, "read_at": "t", "fields": f}))

    def reconcile(self, *args, ok=True):
        r = self.onboard("reconcile", str(self.run_dir), *args)
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def rec(self) -> dict:
        return json.loads((self.run_dir / "reconcile.json").read_text())

    def plan_json(self) -> dict:
        return json.loads((self.run_dir / "run-plan.json").read_text())

    def items(self) -> dict:
        return json.loads((self.run_dir / "ids.json").read_text())["items"]

    def switch(self, *answers, form=None):
        self.plan(form or response(), extra=("--gobiz-ssh-pub", str(self.ssh)))
        self.nea_existing()
        return self.reconcile(*[x for a in answers for x in ("--answer", a)])

    def test_needs_reads_first(self):
        self.plan(response())
        r = self.reconcile(ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("read each existing item first", r.stderr)

    def test_protocol_switch_detected_asks_with_side_effects_and_holds_creates(self):
        r = self.switch()
        rec = self.rec()
        self.assertEqual(rec["change_type"], "update")
        self.assertIn("protocol switch SFTP → HTTPS", rec["kinds"])
        self.assertIn("direction no longer requested: agency to GoBiz", rec["kinds"])
        self.assertEqual(rec["pending"], ["agency_app", "agency_to_gobiz_dropped"])
        q = {x["id"]: x for x in rec["questions"]}
        opts = {o["key"]: o for o in q["agency_app"]["options"]}
        self.assertEqual(list(opts), ["replace", "parallel", "keep"])
        self.assertFalse(any(o["recommended"] for o in opts.values()))    # the agency decides, not the tool
        self.assertIn("replace its SFTP channel, or keep both", q["agency_app"]["ask"])
        self.assertIn("type SFTP Client → HTTPS Client", opts["replace"]["label"])
        self.assertTrue(any("no update: a person makes this change in the portal" in e
                            for e in opts["replace"]["side_effects"]))
        self.assertTrue(any("SFTP connection stops" in e for e in opts["replace"]["side_effects"]))
        par = opts["parallel"]["side_effects"]
        self.assertIn("nea-https", opts["parallel"]["label"])
        self.assertTrue(any("100 application slots" in e for e in par))
        self.assertTrue(any("Named like a team of the agency: `nea-https`, workflows `gobiz-to-nea-https-stg`, "
                            "webhook `nea-https-staging-webhook`" in e for e in par))
        self.assertTrue(any("copies every NEA file into every folder under NEA" in e for e in par))
        self.assertTrue(all(o["side_effects"] for x in rec["questions"] for o in x["options"]))
        self.assertIn("open questions: agency_app, agency_to_gobiz_dropped", r.stdout)
        # GoBiz app matched despite the space (`gobiz(nea)` = `gobiz (nea)`), reused and recorded
        self.assertEqual(self.items()["app:gobiz (nea)"], {**self.items()["app:gobiz (nea)"], "id": GOBIZ_ID,
                                                            "source": "existing"})
        self.assertTrue(any("SSH key given to `check` is not the key" in w for w in rec["warnings"]))
        plan = self.plan_json()
        steps = {s["name"]: s for s in plan["steps"]}
        self.assertEqual(steps["gobiz (nea)"]["existing"], GOBIZ_ID)
        self.assertIn("answer the reconcile question", steps["nea"]["blocked"])
        self.assertNotIn("Step 2", [m["guide"] for m in plan["manual"]])
        md = (self.run_dir / "reconcile.md").read_text()
        for text in ("**Change type: update**", "| Option | What happens | Side effects |", "## Suggested next steps",
                     "1. Answer the open question(s)"):
            self.assertIn(text, md)
        self.assertIn("⛔ No create until these are answered", (self.run_dir / "run-plan.md").read_text())
        out = self.all_outputs(r)
        self.assertNotIn(SECRET, out)
        self.assertNotIn(EMAIL, out)

    def test_replace_edits_the_same_app_in_the_portal_and_reuses_the_workflows(self):
        self.switch("agency_app=replace")
        rec = self.rec()
        self.assertEqual(rec["pending"], ["agency_key", "agency_to_gobiz_dropped"])     # follow-up appeared
        self.assertEqual(rec["decisions"]["channel"], "replace")
        self.assertEqual(self.items()["app:nea"]["id"], NEA_ID)                       # same app: reused, not created
        self.reconcile("--answer", "agency_key=same", "--answer", "agency_to_gobiz_dropped=keep")
        rec = self.rec()
        self.assertEqual(rec["pending"], ["gobiz_to_agency"])
        q = next(x for x in rec["questions"] if x["id"] == "gobiz_to_agency")
        self.assertNotIn("old app", q["ask"])                    # the workflows keep pointing at the same app ID
        self.assertIn("it has 1 webhook(s); the plan has 2", q["ask"])
        edit = next(o for o in q["options"] if o["key"] == "edit")
        self.assertTrue(any("settings and the deployed job stay" in e for e in edit["side_effects"]))
        self.assertTrue(any("together with the application edit" in e for e in edit["side_effects"]))
        r = self.reconcile("--answer", "gobiz_to_agency=edit")
        self.assertIn("no open questions", r.stdout)
        rec = self.rec()
        self.assertEqual(rec["answers"], {"agency_app": "replace", "agency_key": "same",
                                          "agency_to_gobiz_dropped": "keep", "gobiz_to_agency": "edit"})
        items = self.items()
        self.assertEqual(items["workflow:gobiz-to-nea-staging"]["id"], G2A_ID)
        self.assertEqual(items["key:gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea"]["id"], K1_ID)
        self.assertEqual(items["key:cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea"]["id"], K2_ID)
        plan = self.plan_json()
        self.assertEqual([s["name"] for s in plan["steps"] if not s.get("existing")], [])   # nothing to create
        guides = [m["guide"] for m in plan["manual"]]
        self.assertIn("Step 4 (edit)", guides)
        self.assertIn("Step 7 (edit)", guides)
        self.assertNotIn("Step 7a", guides)                              # no new workflow -> no GoBiz webhook IDs
        app_edit = next(m for m in plan["manual"] if m["guide"] == "Step 4 (edit)")
        self.assertIn("edit application `nea`", app_edit["what"])
        self.assertIn("type SFTP Client → HTTPS Client", app_edit["what"])
        self.assertIn("new HTTPS Client account details", next(m for m in plan["manual"] if m["guide"] == "Step 10")["what"])
        order = [plan["steps"][o["call"] - 1]["name"] if "call" in o else plan["manual"][o["manual"]]["guide"]
                 for o in plan["order"]]
        self.assertLess(order.index("Step 4 (edit)"), order.index("Step 7 (edit)"))
        nxt = "\n".join(rec["next"])
        for text in ("Agree the switch date and time", "SFTP connection stops", "Portal (you, at that time): edit "
                     "application `nea`", "Portal: edit workflow", "Step 10: hand the new HTTPS Client credentials",
                     "Delete the unused GoBiz SSH key pair"):
            self.assertIn(text, nxt)
        self.assertNotIn("delete the old app", nxt)
        self.assertEqual(self.reconcile().returncode, 0)                 # answers kept on a plain re-run
        self.assertEqual(self.rec()["pending"], [])
        self.onboard("config", str(self.run_dir), "--out", str(self.run_dir / "job-config"))
        send = (self.run_dir / "job-config" / "send-to-agency-job.application-staging.yml.txt").read_text()
        self.assertIn("`gobiz-to-nea-staging` is an existing CFT workflow", send)
        rep = self.onboard("report", str(self.run_dir), "--out", str(self.run_dir / "run-report.md"))
        self.assertEqual(rep.returncode, 0, rep.stderr)
        report = (self.run_dir / "run-report.md").read_text()
        self.assertIn("## Existing setup in CFT", report)
        self.assertIn("- Channel: **replace** — portal edit of `nea`", report)
        self.assertIn("✅ in CFT already", report)
        self.assertIn("## Suggested next steps (reconcile)", report)

    def test_parallel_adds_a_second_channel_named_like_a_team(self):
        self.switch("agency_app=parallel")
        rec = self.rec()
        self.assertEqual(rec["decisions"]["channel"], "parallel")
        self.assertEqual(rec["pending"], ["agency_key"])          # the old channel's dropped direction is not asked
        self.assertNotIn("direction no longer requested: agency to GoBiz", rec["kinds"])
        self.reconcile("--answer", "agency_key=same")
        rec = self.rec()
        self.assertEqual(rec["pending"], [])
        names = rec["decisions"]["names"]
        self.assertEqual((names["agency_app"], names["gobiz_to_agency"], names["webhook_agency"]),
                         ("nea-https", "gobiz-to-nea-https-stg", "nea-https-staging-webhook"))
        verdicts = {r[0]: r[3] for r in rec["rows"]}
        self.assertEqual(verdicts["Agency app (old channel)"], "keep as is")
        self.assertEqual(verdicts["Workflow GoBiz to agency (old channel)"], "keep as is (old channel)")
        self.assertEqual(verdicts["Workflow agency to GoBiz (old channel)"], "keep as is (old channel)")
        items = self.items()
        self.assertNotIn("app:nea", items)                         # old app and workflows untouched, not reused
        self.assertNotIn("workflow:gobiz-to-nea-staging", items)
        self.assertEqual(items["key:gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea"]["id"], K1_ID)
        self.assertEqual(items["key:cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea"]["id"], K2_ID)
        plan = self.plan_json()
        calls = {s["name"]: s for s in plan["steps"] if not s.get("existing")}
        self.assertEqual(list(calls), ["nea-https", "gobiz-to-nea-https-stg"])
        self.assertEqual(calls["nea-https"]["body"]["appType"], "HTTPS Client")
        wf = calls["gobiz-to-nea-https-stg"]["body"]
        self.assertEqual((wf["senderApp"]["appId"], wf["receiverApp"]["appId"]),
                         ({"$ref": "app:gobiz (nea)"}, {"$ref": "app:nea-https"}))
        self.assertEqual(wf["metadata"]["receiver_agency"], "NEA")
        self.assertIn({"$ref": "webhook:nea-https-staging-webhook"}, [h["webhookId"] for h in wf["webhooks"]])
        guides = [m["guide"] for m in plan["manual"]]
        self.assertNotIn("Step 4 (edit)", guides)
        self.assertIn("second channel `nea-https`", next(m for m in plan["manual"] if m["guide"] == "Step 10")["what"])
        nxt = "\n".join(rec["next"])
        for text in ("Confirm with the agency that it keeps both channels", "Create the second-channel app `nea-https`",
                     "Create the new workflow `gobiz-to-nea-https-stg`",
                     "Step 9: add `gobiz-to-nea-https-stg` under NEA in the send job settings next to the old"):
            self.assertIn(text, nxt)
        self.onboard("config", str(self.run_dir), "--out", str(self.run_dir / "job-config"))
        send = (self.run_dir / "job-config" / "send-to-agency-job.application-staging.yml.txt").read_text()
        self.assertIn("Every folder under NEA gets every file", send)
        self.assertIn("Second channel: add `gobiz-to-nea-https-stg` next to the old channel's folder(s)", send)
        self.assertIn("          gobiz-to-nea-https-stg:", send)

    def test_parallel_with_a_team_appends_the_channel_and_needs_a_short_workflow_name(self):
        self.plan(response(), extra=("--gobiz-ssh-pub", str(self.ssh), "--team", "eais", "--env-label", "stg"))
        self.nea_existing(slug="nea-eais", label="stg")
        r = self.reconcile("--answer", "agency_app=parallel", ok=False)
        self.assertEqual(r.returncode, 2)                          # gobiz-to-nea-eais-https-stg is 27 characters
        self.assertIn("no workflow name for `nea-eais-https` fits 8-24 characters", r.stderr)
        self.reconcile("--answer", "agency_app=parallel", "--set", "gobiz_to_agency=gobiz-to-nea-eais-h-stg")
        names = self.rec()["decisions"]["names"]
        self.assertEqual((names["agency_app"], names["gobiz_to_agency"]), ("nea-eais-https", "gobiz-to-nea-eais-h-stg"))

    def test_second_channel_already_in_cft_is_reused_without_a_question(self):
        chan_id, wf_id = ulid("HTTPS"), ulid("G2AH")
        self.plan(response(), extra=("--gobiz-ssh-pub", str(self.ssh)))
        self.nea_existing(
            extra_apps={chan_id: {"clientId": chan_id, "appName": "nea-https", "appZone": "Intranet",
                                  "appType": "HTTPS Client"}},
            extra_wfs={wf_id: {"workflowId": wf_id, "workflowName": "gobiz-to-nea-https-stg", "status": "Active",
                               "senderApp": {"appId": GOBIZ_ID}, "receiverApp": {"appId": chan_id}}})
        self.reconcile("--answer", "agency_key=same")
        rec = self.rec()
        self.assertNotIn("agency_app", [q["id"] for q in rec["questions"]])
        self.assertEqual(rec["decisions"]["channel"], "parallel")
        self.assertIn("second channel already in CFT: `nea-https`", " ".join(rec["kinds"]))
        items = self.items()
        self.assertEqual((items["app:nea-https"]["id"], items["workflow:gobiz-to-nea-https-stg"]["id"]), (chan_id, wf_id))
        self.assertEqual([s["name"] for s in self.plan_json()["steps"] if not s.get("existing")], [])
        self.assertNotIn("Other", [r[0] for r in rec["rows"]])
        self.assertNotIn("Create the second-channel app", "\n".join(rec["next"]))

    def test_new_workflow_gets_a_short_name_and_a_job_folder_change(self):
        self.switch("agency_app=replace", "agency_key=same", "agency_to_gobiz_dropped=keep", "gobiz_to_agency=new")
        rec = self.rec()
        self.assertEqual(rec["decisions"]["names"]["gobiz_to_agency"], "gobiz-to-nea-https-stg")
        plan = self.plan_json()
        self.assertIn("gobiz-to-nea-https-stg", [s["name"] for s in plan["steps"] if not s.get("existing")])
        self.assertIn("Step 7a", [m["guide"] for m in plan["manual"]])
        self.assertIn("Step 9: change the send job folder to `gobiz-to-nea-https-stg`", "\n".join(rec["next"]))
        self.assertNotIn("workflow:gobiz-to-nea-staging", self.items())
        self.assertEqual(self.reconcile("--set", "gobiz_to_agency=short", ok=False).returncode, 2)   # < 8 characters
        self.reconcile("--set", "gobiz_to_agency=gobiz-to-nea-v2-stg")
        self.assertEqual(self.rec()["decisions"]["names"]["gobiz_to_agency"], "gobiz-to-nea-v2-stg")

    def test_keep_stops_the_run(self):
        self.switch("agency_app=keep")
        rec = self.rec()
        self.assertIn("confirm the protocol", rec["decisions"]["stopped"])
        self.assertTrue(all("reconcile stopped the run" in s["blocked"]
                            for s in self.plan_json()["steps"] if not s.get("existing")))
        self.assertTrue(rec["next"][-1].startswith("Stopped:"))

    def test_key_rotation_names_the_new_key_in_plain_text(self):
        self.switch("agency_app=replace", "agency_key=new", form=response(**{"Public key for PGP file encryption": pgp_v4_block()}))
        rec = self.rec()
        kid = json.loads((self.run_dir / "request.json").read_text())["agency_pgp_key_id"]
        new_key = "cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea-https"   # channel, not the key ID
        self.assertEqual(rec["decisions"]["names"]["key_gobiz_to_agency_encrypt"], new_key)
        self.assertIn("PGP key rotation", rec["kinds"])
        key_q = next(x for x in rec["questions"] if x["id"] == "agency_key")
        self.assertIn(kid, key_q["ask"])
        self.assertNotIn("key:cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea", self.items())
        two = next(s for s in self.plan_json()["steps"] if s["name"] == new_key)   # KEY 2 is a create now
        self.assertEqual((two["kind"], two["body"]["keyType"], two.get("existing")), ("key", "RECEIVER", None))
        self.assertIn(kid, two["body"]["keyTags"])
        opt = next(o for o in key_q["options"] if o["key"] == "new")
        self.assertTrue(any("The agent creates it through the Admin API" in e for e in opt["side_effects"]))
        self.assertNotIn(kid[-8:].lower(), json.dumps(rec["decisions"]["names"]))   # key ID only in the tags

    def test_already_onboarded_reuses_everything(self):
        form = response(**{"Do you require file encryption from GoBusiness to Agency?": "No"})
        self.plan(form)
        self.nea_existing(nea_type="HTTPS Client", g2a_policy={}, g2a_hooks=2, a2g=False)
        self.reconcile()
        rec = self.rec()
        self.assertEqual((rec["change_type"], rec["pending"], rec["kinds"]), ("already-onboarded", [], []))
        plan = self.plan_json()
        self.assertTrue(all(s.get("existing") for s in plan["steps"]))
        self.assertIn("Nothing new to hand over", next(m for m in plan["manual"] if m["guide"] == "Step 10")["what"])
        self.assertTrue(any("check the agency webhook points to" in c for c in rec["checks"]))

    def test_bad_answer_or_set_refused(self):
        self.switch()
        r = self.reconcile("--answer", "agency_app=maybe", ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("options are replace, parallel, keep", r.stderr)
        self.assertEqual(self.reconcile("--set", "nope=x", ok=False).returncode, 2)
        self.assertEqual(self.reconcile("--answer", "agency_app", ok=False).returncode, 2)

    def test_repo_check_reads_names_only(self):
        repo = self.dir / "monorepo"
        kms = "AQICsentinel-kms-ciphertext"
        jobs = {"send": ("molb-sftp-send-to-agency-job", "    agency:\n      NEA:\n        root:\n        upload-folders:\n"
                         "          gobiz-to-nea-staging:\n            encryption-key: ${X}\n        sftp-credentials:\n"
                         "          username: ${MOLB_INTERNET_CFT_NEA_USER_NAME}\n      IMDA:\n        root:\n"),
                "receive": ("molb-sftp-receive-from-agency-job", "      NEA:\n        agencyCode: NEA\n"
                            "        download-folders:\n          nea-to-gobiz-staging:\n            decryption-key: ${Y}\n")}
        for job, (name, yml) in jobs.items():
            base = repo / "jobs/gradle/springboot" / name
            (base / "src/main/resources").mkdir(parents=True)
            (base / "deploy_fargate/staging/staging").mkdir(parents=True)
            (base / "src/main/resources/application-staging.yml").write_text("integration:\n  cft:\n" + yml)
            pgp = ("MOLB_PGP_FILE_ENCRYPTION_NEA_PUBLIC_KEY_BASE64" if job == "send"
                   else "MOLB_SFTP_PGP_FILE_ENCRYPTION_NEA_RECEIVER_PRIVATE_KEY_BASE64")
            (base / "deploy_fargate/staging/staging/terragrunt.hcl").write_text(
                f'  MOLB_INTERNET_CFT_NEA_PASSWORD   = "{kms}"\n  MOLB_INTERNET_CFT_NEA_PRIVATE_KEY = "{kms}"\n'
                f'  {pgp} = "{kms}"\n  MOLB_INTERNET_CFT_NEA_USER_NAME = "{GOBIZ_ID}"\n')
        r = self.switch("agency_app=replace", "agency_key=same", "agency_to_gobiz_dropped=keep", "gobiz_to_agency=edit")
        r = self.reconcile("--repo", str(repo), "--repo-ref", "")
        rec = self.rec()
        send, receive = rec["repo"]["jobs"]["send"], rec["repo"]["jobs"]["receive"]
        self.assertEqual((send["agency_block"], send["folders"], send["username_is_gobiz_app"]),
                         (True, ["gobiz-to-nea-staging"], True))
        self.assertTrue(all(send["vars"].values()))
        self.assertEqual(receive["folders"], ["nea-to-gobiz-staging"])
        self.assertIn("Step 9: the send job already has `gobiz-to-nea-staging` in the repo (working tree): no change",
                      rec["next"])
        self.assertIn("## Job settings in the repo (working tree)", (self.run_dir / "reconcile.md").read_text())
        self.assertNotIn(kms, self.all_outputs(r))


SEND_YML = "molb-sftp-send-to-agency-job/src/main/resources/application-staging.yml"
RECV_YML = "molb-sftp-receive-from-agency-job/src/main/resources/application-staging.yml"
SEND_HCL = "molb-sftp-send-to-agency-job/deploy_fargate/staging/staging/terragrunt.hcl"
RECV_HCL = "molb-sftp-receive-from-agency-job/deploy_fargate/staging/staging/terragrunt.hcl"
NEA_SEND = ("integration:\n  cft:\n    agency:\n      CNB:\n        root:\n        upload-folders:\n"
            "          gobiz-to-cnb-staging: {}\n        sftp-credentials:\n          username: ${U}\n"
            "      NEA:\n        root:\n        upload-folders:\n          gobiz-to-nea-staging:\n"
            "            encryption-key: ${MOLB_PGP_FILE_ENCRYPTION_NEA_PUBLIC_KEY_BASE64}\n        sftp-credentials:\n"
            "          username: ${MOLB_INTERNET_CFT_NEA_USER_NAME}\n      IMDA:\n        root:\n\n"
            "sqs:\n  queue: ${Q}\n")


class ApplyJobSettings(Reconcile):
    """Step 9: the agent puts the job settings into a molb-monorepo worktree on a new branch (cft_onboard.py apply)."""

    def repo(self, files: dict, branch="ws3/chore/molblt-1-nea-https-cft-staging") -> Path:
        repo = self.dir / "monorepo"
        for rel, text in files.items():
            p = repo / "jobs/gradle/springboot" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        g = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                                      capture_output=True, text=True, check=True)
        g("init", "-q", "-b", "master")
        g("add", "-A")
        g("commit", "-qm", "base")
        g("update-ref", "refs/remotes/origin/master", "HEAD")
        if branch:
            g("switch", "-qc", branch)
        return repo

    def apply(self, repo, *extra):
        return self.onboard("apply", str(self.run_dir), "--repo", str(repo), *extra)

    def hcl(self, *names):
        return "".join(f'  {n} = "AQICsentinel"\n' for n in names) + f'  MOLB_INTERNET_CFT_NEA_USER_NAME = "{GOBIZ_ID}"\n'

    def test_second_channel_adds_only_the_folder_and_is_idempotent(self):
        self.switch("agency_app=parallel", "agency_key=same")
        repo = self.repo({SEND_YML: NEA_SEND, SEND_HCL: self.hcl("MOLB_INTERNET_CFT_NEA_PASSWORD",
                          "MOLB_INTERNET_CFT_NEA_PRIVATE_KEY", "MOLB_PGP_FILE_ENCRYPTION_NEA_PUBLIC_KEY_BASE64")})
        r = self.apply(repo, "--jira", "MOLBLT-1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("OK: ready to commit", r.stdout)
        want = NEA_SEND.replace("            encryption-key: ${MOLB_PGP_FILE_ENCRYPTION_NEA_PUBLIC_KEY_BASE64}\n",
                                "            encryption-key: ${MOLB_PGP_FILE_ENCRYPTION_NEA_PUBLIC_KEY_BASE64}\n"
                                "          gobiz-to-nea-https-stg:\n"
                                "            encryption-key: ${MOLB_PGP_FILE_ENCRYPTION_NEA_PUBLIC_KEY_BASE64}\n")
        self.assertEqual((repo / "jobs/gradle/springboot" / SEND_YML).read_text(), want)
        out = json.loads((self.run_dir / "job-config" / "apply.json").read_text())
        self.assertTrue(out["ready_to_commit"])
        self.assertEqual(out["jobs"]["send"]["terragrunt"]["missing"], [])
        self.assertNotIn("receive", out["jobs"])                  # no agency-to-GoBiz direction on the new channel
        msg = (self.run_dir / "job-config" / "commit-message.txt").read_text()
        self.assertTrue(msg.startswith("[MOLBLT-1] Add CFT staging job settings for NEA: gobiz-to-nea-https-stg"))
        desc = (self.run_dir / "job-config" / "mr-description.md").read_text()
        for text in ("next to `gobiz-to-nea-staging`", "No Terragrunt change", "keeps its existing channel"):
            self.assertIn(text, desc)
        r = self.apply(repo)                                       # again: same file, same description, same key
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((repo / "jobs/gradle/springboot" / SEND_YML).read_text(), want)
        self.assertIn("[MOLBLT-1]", (self.run_dir / "job-config" / "commit-message.txt").read_text())
        self.assertNotIn("AQICsentinel", self.all_outputs(r))

    def test_refused_on_master_or_with_other_changes(self):
        self.switch("agency_app=parallel", "agency_key=same")
        repo = self.repo({SEND_YML: NEA_SEND}, branch=None)
        r = self.apply(repo)
        self.assertEqual(r.returncode, 2)
        self.assertIn("fresh worktree on a new branch", r.stderr)
        subprocess.run(["git", "-C", str(repo), "switch", "-qc", "ws3/chore/x"], check=True)
        (repo / "notes.txt").write_text("wip")
        r = self.apply(repo)
        self.assertEqual(r.returncode, 2)
        self.assertIn("other changes (notes.txt)", r.stderr)
        self.assertEqual((repo / "jobs/gradle/springboot" / SEND_YML).read_text(), NEA_SEND)

    def test_new_agency_block_and_missing_terragrunt_is_not_ready(self):
        self.plan(response(**JobSettingsAndReport.both))
        self.onboard("record", str(self.run_dir), "--name", "gobiz (nea)", "--id", APP_ID)
        other = NEA_SEND.split("      NEA:")[0] + "\nsqs:\n  queue: ${Q}\n"
        recv = ("integration:\n  sftp:\n    cft:\n      agency:\n        CNB:\n          agencyCode: CNB\n"
                "          download-folders:\n            cnb-to-gobiz-staging: {}\n"
                "document-service:\n  url: ${D}\n")
        repo = self.repo({SEND_YML: other, RECV_YML: recv, SEND_HCL: "", RECV_HCL: ""})
        r = self.apply(repo)
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("not ready to commit: Terragrunt values missing", r.stderr)
        send = (repo / "jobs/gradle/springboot" / SEND_YML).read_text()
        self.assertIn("      NEA:\n        root:\n        upload-folders:\n          gobiz-to-nea-staging:\n"
                      "            encryption-key: ${MOLB_PGP_FILE_ENCRYPTION_NEA_PUBLIC_KEY_BASE64}\n", send)
        self.assertTrue(send.endswith("privateKey: ${MOLB_INTERNET_CFT_NEA_PRIVATE_KEY}\n\nsqs:\n  queue: ${Q}\n"))
        got = (repo / "jobs/gradle/springboot" / RECV_YML).read_text()
        self.assertIn("        NEA:\n          agencyCode: NEA\n          download-folders:\n            nea-to-gobiz-staging:", got)
        self.assertTrue(got.endswith("            passphrase:\ndocument-service:\n  url: ${D}\n"))
        out = json.loads((self.run_dir / "job-config" / "apply.json").read_text())
        self.assertFalse(out["ready_to_commit"])
        self.assertIn("MOLB_SFTP_PGP_FILE_ENCRYPTION_NEA_RECEIVER_PRIVATE_KEY_BASE64",
                      out["jobs"]["receive"]["terragrunt"]["missing"])
        (repo / "jobs/gradle/springboot" / SEND_HCL).write_text('  X = "<KMS ciphertext: molb-util …>"\n')
        r = self.apply(repo)
        self.assertEqual(r.returncode, 2)
        self.assertIn("placeholder was pasted", r.stderr)

    def test_mr_marks_step9_open_and_done_keeps_the_link(self):
        self.switch("agency_app=parallel", "agency_key=same")
        url = "https://sgts.gitlab-dedicated.com/g/molb-monorepo/-/merge_requests/1674"
        self.assertEqual(self.onboard("mr", str(self.run_dir), "--url", "https://x.example/1").returncode, 2)
        r = self.onboard("mr", str(self.run_dir), "--url", url, "--branch", "ws3/chore/b", "--commit", "abc123")
        self.assertEqual(r.returncode, 0, r.stderr)
        row = next(ln for ln in r.stdout.splitlines() if "| Step 9 |" in ln)
        self.assertIn("🔀 merge request open", row)
        self.assertIn(f"review, merge and deploy of {url}", row)
        n = row.split("|")[1].strip()
        r = self.onboard("done", str(self.run_dir), "--row", n, "--note", "deployed")
        self.assertEqual(r.returncode, 0, r.stderr)
        row = next(ln for ln in r.stdout.splitlines() if "| Step 9 |" in ln)
        self.assertIn(f"deployed; merge request {url}", row)
        mark = json.loads((self.run_dir / "progress.json").read_text())["marks"]["step:Step 9"]
        self.assertEqual((mark["state"], mark["branch"], mark["commit"]), ("done", "ws3/chore/b", "abc123"))

    def test_step9_form_says_the_agent_opens_the_merge_request(self):
        self.switch("agency_app=parallel", "agency_key=same")
        step9 = next(m for m in self.plan_json()["manual"] if m["guide"] == "Step 9")
        steps = "\n".join(step9["forms"][0]["steps"])
        for text in ("fresh worktree off the latest `origin/master`", "team prefix", "cft_onboard.py apply",
                     "skills/gitlab-branch-stage-push-mr", "cft_onboard.py mr", "never plain text"):
            self.assertIn(text, steps)

    def test_deploy_check_flags_an_unmerged_branch_image(self):
        repo, origin = self.dir / "mono", self.dir / "origin.git"
        g = lambda *a, cwd=repo: subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                                                capture_output=True, text=True, check=True).stdout.strip()
        subprocess.run(["git", "init", "-q", "--bare", "-b", "master", str(origin)], check=True)
        f = repo / "jobs/gradle/springboot" / SEND_YML
        f.parent.mkdir(parents=True)
        f.write_text(NEA_SEND)
        g("init", "-q", "-b", "master")
        g("add", "-A")
        g("commit", "-qm", "base")
        g("remote", "add", "origin", str(origin))
        g("switch", "-qc", "chore/MOLBLT-9/hsa-prism2-cft")
        f.write_text(NEA_SEND + "# prism2\n")
        g("commit", "-qam", "[MOLBLT-9] HSA PRISM2 folder")
        branch_sha = g("rev-parse", "HEAD")
        g("push", "-q", "origin", "master", "chore/MOLBLT-9/hsa-prism2-cft")
        g("fetch", "-q", "origin")
        g("switch", "-q", "master")
        check = lambda image: self.onboard("deploy-check", "--repo", str(repo), "--image", image)
        r = check(f"ecr/sftp-send-to-agency-job:ws3-chore-x-1-{g('rev-parse', 'HEAD')[:8]}")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("is on origin/master", r.stdout)
        r = check(f"ecr/sftp-send-to-agency-job:chore-MOLBLT-9-hsa-prism2-cft-122059-{branch_sha[:8]}")
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("[MOLBLT-9] HSA PRISM2 folder", r.stdout)
        r = check("ecr/sftp-send-to-agency-job:chore-MOLBLT-9-hsa-prism2-cft-122060-80ec53d7")   # merged-result, gone
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("merged-result build of branch `chore/MOLBLT-9/hsa-prism2-cft`", r.stdout)
        r = check("ecr/sftp-send-to-agency-job:nobody-1-deadbeef")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no branch on origin matches", r.stderr)
        self.assertEqual(check("ecr/x:latest").returncode, 2)

    def test_apply_job_refuses_inline_folders(self):
        m = load("cft_onboard", ONBOARD)
        text = "integration:\n  cft:\n    agency:\n      NEA:\n        upload-folders: {}\n"
        with self.assertRaises(ValueError):
            m.apply_job(text, "send", "NEA", "gobiz-to-nea-https-stg", True, m.job_vars("NEA"))


HANDOVER = SCRIPTS / "cft_handover.py"
HTTPS_APP_ID = "01MA10NAS1R2598YW0KQC4Z930"


@unittest.skipUnless(all(shutil.which(t) for t in ("zip", "expect", "openssl")), "needs zip, expect and openssl")
class Handover(Base):
    """Step 10: cft_handover.py builds the password-protected zip from secrets.enc.json and attaches it to Jira."""
    nea_existing, reconcile, switch = Reconcile.nea_existing, Reconcile.reconcile, Reconcile.switch

    def setUp(self):
        super().setUp()
        self.ssh = self.write(ED_OTHER + " new-pair\n", "gobiz.pub")
        self.switch("agency_app=parallel", "agency_key=same")
        self.assertEqual(self.onboard("record", str(self.run_dir), "--name", "nea-https", "--id", HTTPS_APP_ID)
                         .returncode, 0)
        self.keys = self.dir / "keys"
        self.keys.mkdir()
        key = self.keys / "key.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(key)],
                       capture_output=True, check=True)
        ct = subprocess.run(["openssl", "pkeyutl", "-encrypt", "-inkey", str(key), "-pkeyopt", "rsa_padding_mode:oaep"],
                            input=SECRET.encode(), capture_output=True, check=True).stdout
        (self.run_dir / "secrets.enc.json").write_text(json.dumps({"app:nea-https": {
            "key": str(key), "scheme": "RSA-OAEP", "fields": {"clientSecret": base64.b64encode(ct).decode()}}}))
        self.zip = self.run_dir / "handover" / "nea-https.staging.zip"

    def handover(self, *args, **env):
        return subprocess.run([sys.executable, "-B", str(HANDOVER), *args], capture_output=True, text=True,
                              env=clean_env(**env), timeout=60)

    def built(self):
        r = self.handover("build", str(self.run_dir))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r, (self.keys / "zip-password.nea-https.staging.txt").read_text().strip()

    def test_build_zips_the_secret_and_never_prints_it(self):
        r, pw = self.built()
        self.assertNotIn(SECRET, r.stdout + r.stderr)
        self.assertNotIn(pw, r.stdout + r.stderr)
        self.assertRegex(pw, r"^[A-Za-z0-9]{10}$")
        self.assertEqual(oct(self.zip.stat().st_mode & 0o777), "0o600")
        self.assertEqual(oct((self.keys / "zip-password.nea-https.staging.txt").stat().st_mode & 0o777), "0o600")
        self.assertEqual(sorted(p.name for p in self.zip.parent.iterdir()), ["handover.json", "nea-https.staging.zip"])
        h = (self.zip.parent / "handover.json").read_text()
        self.assertNotIn(SECRET, h)
        self.assertNotIn(pw, h)
        self.assertTrue(json.loads(h)["checks"]["wrong_password_refused"])
        with zipfile.ZipFile(self.zip) as z:
            self.assertEqual(z.namelist(), ["nea-https-credentials-details.staging.txt"])
            body = z.read(z.namelist()[0], pwd=pw.encode()).decode()
        self.assertIn(f"Client Id: {HTTPS_APP_ID}\n", body)
        self.assertIn(f"Client Secret: {SECRET}\n", body)
        self.assertIn("Hostname: https://api.in.cft.stack.gov.sg\n", body)
        self.assertIn("Download Folder (workflowID): gobiz-to-nea-https-stg\n", body)
        again = self.handover("build", str(self.run_dir))
        self.assertEqual(again.returncode, 2)
        self.assertIn("--force", again.stderr)

    def test_secret_made_by_a_person_is_refused(self):
        (self.run_dir / "secrets.enc.json").unlink()
        r = self.handover("build", str(self.run_dir))
        self.assertEqual(r.returncode, 2)
        self.assertIn("a person created it", r.stderr)
        self.assertFalse(self.zip.exists())

    def jira(self):
        """A fake Jira (attachments, comments: list, post, edit) -> (state, env for attach)."""
        state = {"att": [], "posts": 0, "comments": [], "puts": 0}

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if "/comment" in self.path:
                    self.reply({"comments": state["comments"], "total": len(state["comments"])})
                else:
                    self.reply({"fields": {"attachment": state["att"]}})

            def do_POST(self):
                data = self.rfile.read(int(self.headers["Content-Length"]))
                if self.path.endswith("/comment"):
                    state["comments"].append({"id": str(20001 + len(state["comments"])), "body": json.loads(data)["body"]})
                    return self.reply(state["comments"][-1])
                assert self.headers["X-Atlassian-Token"] == "no-check"
                name = re.search(rb'filename="([^"]+)"', data).group(1).decode()
                content = data.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
                state["posts"] += 1
                state["att"].append({"id": str(10001 + len(state["att"])), "filename": name, "size": len(content)})
                self.reply([state["att"][-1]])

            def do_PUT(self):
                cid = self.path.rsplit("/", 1)[1]
                cm = next(c for c in state["comments"] if c["id"] == cid)
                cm["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["body"]
                state["puts"] += 1
                self.reply(cm)

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return state, {"JIRA_BASE_URL": f"http://127.0.0.1:{srv.server_port}", "JIRA_EMAIL": EMAIL, "JIRA_TOKEN": SECRET}

    def test_attach_once_verifies_and_refuses_a_changed_zip(self):
        _r, pw = self.built()
        state, jira = self.jira()
        r = self.handover("attach", str(self.run_dir), "--issue", "MOLBLT-1", **jira)
        self.assertEqual(r.returncode, 2)                                  # Step 8 not verified: nothing sent
        self.assertIn("not fully verified before the hand-over", r.stderr)
        self.assertIn("g2a-cft-logs", r.stderr)
        self.assertEqual((state["posts"], state["comments"]), (0, []))
        r = self.handover("attach", str(self.run_dir), "--issue", "MOLBLT-1", "--accept-open", "test run", **jira)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("h5. Not verified before this hand-over", state["comments"][0]["body"])
        self.assertIn("_Reason: test run_", state["comments"][0]["body"])
        self.assertEqual(json.loads((self.zip.parent / "handover.json").read_text())["accepted_open"]["checks"],
                         ["g2a-upload", "g2a-cft-logs"])
        self.assertIn("attached on MOLBLT-1 (attachment 10001", r.stdout)
        self.assertEqual(state["att"][0]["size"], self.zip.stat().st_size)
        r2 = self.handover("attach", str(self.run_dir), "--issue", "MOLBLT-1", "--accept-open", "test run", **jira)
        self.assertIn("already attached", r2.stdout)
        self.assertEqual(state["posts"], 1)
        self.assertIn("comment posted on MOLBLT-1 (comment 20001", r.stdout)
        self.assertIn("comment already there", r2.stdout)
        self.assertEqual(len(state["comments"]), 1)
        body = state["comments"][0]["body"]
        self.assertIn("[^nea-https.staging.zip]", body)
        self.assertIn("zip password will be sent separately", body)
        self.assertIn("Client Id, Client Secret, Hostname", body)
        self.assertIn("testing-with-curl", body)
        self.assertNotIn(SECRET, body)
        self.assertNotIn(pw, body)
        self.assertNotIn(HTTPS_APP_ID, body)
        self.assertEqual(json.loads((self.zip.parent / "handover.json").read_text())["attached"]["id"], "10001")
        self.assertEqual(self.handover("build", str(self.run_dir), "--force").returncode, 2)   # attached: keep it
        self.assertEqual(self.handover("password", str(self.run_dir)).stdout.strip(), pw)
        self.zip.write_bytes(self.zip.read_bytes() + b"x")
        r3 = self.handover("attach", str(self.run_dir), "--issue", "MOLBLT-1", **jira)
        self.assertEqual(r3.returncode, 2)
        self.assertIn("changed since `build`", r3.stderr)
        self.assertEqual(self.handover("attach", str(self.run_dir), "--issue", "nope").returncode, 2)

    def evidence_log(self, items):
        ev = self.run_dir / "evidence"
        (ev / "raw").mkdir(parents=True, exist_ok=True)
        for it in items:
            for f in it["files"]:
                (ev / f).write_bytes(b"\x89PNG\r\n\x1a\n" + it["id"].encode())
        (ev / "raw" / "V7-sftp-upload.png").write_bytes(b"\x89PNG unblurred")
        (ev / "evidence.json").write_text(json.dumps({"schema": 1, "items": items}))

    def test_partly_verified_is_not_posted_and_verified_checks_show_their_screenshots(self):
        self.built()
        state, jira = self.jira()
        step8 = "Step 8: Test the connection and a file transfer with the agency"
        r = self.handover("attach", str(self.run_dir), "--issue", "MOLBLT-1", "--accept-open", "older run", **jira)
        self.assertEqual(r.returncode, 0, r.stderr)                         # an older comment, posted as accepted open
        up = {"id": "V7-sftp-upload", "row": 7, "step": step8, "kind": "terminal", "verdict": "partial",
              "files": ["V7-sftp-upload.cast", "V7-sftp-upload.txt", "V7-sftp-upload.png", "V7-sftp-upload.mp4"],
              "caption": "Uploaded 100%; portal Logs open"}
        self.evidence_log([up])
        prev = self.handover("preview", str(self.run_dir))
        self.assertEqual(prev.returncode, 0, prev.stderr)
        self.assertIn("Ready to post: NO", prev.stdout)
        self.assertIn("V7-sftp-upload` (partial) names no check yet", prev.stdout)   # the guide, not a post
        self.assertIn("Filter Workflows by", prev.stdout)
        r = self.handover("attach", str(self.run_dir), "--issue", "MOLBLT-1", "--update", **jira)
        self.assertEqual(r.returncode, 2)                                   # partly verified: nothing posted
        self.assertEqual((state["puts"], state["posts"]), (0, 1))
        self.evidence_log([up, {**up, "id": "V7-sftp-upload-v2", "verdict": "pass", "covers": ["g2a-upload"],
                                "files": ["V7-sftp-upload-v2.png"], "caption": "Uploaded 100% [listed]"},
                           {"id": "V7-portal-logs", "row": 7, "step": step8, "kind": "screenshot", "verdict": "pass",
                            "covers": ["g2a-cft-logs"], "files": ["V7-portal-logs.png"],
                            "caption": "FileClean, Decrypt Success, Encrypt Success"},
                           {"id": "V7-sftp-download", "row": 7, "step": step8, "verdict": "fail", "covers": [],
                            "files": ["V7-sftp-download.png"]},
                           {"id": "V2-read-app", "row": 2, "step": "Step 4.2", "verdict": "pass", "covers": [],
                            "files": ["V2-read-app.png"]}])
        self.assertIn("Ready to post: yes", self.handover("preview", str(self.run_dir)).stdout)
        r = self.handover("attach", str(self.run_dir), "--issue", "MOLBLT-1", **jira)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("already there with other text, left as it is", r.stdout)
        self.assertEqual(state["puts"], 0)
        self.assertEqual(sorted(a["filename"] for a in state["att"]),
                         ["V7-portal-logs.png", "V7-sftp-upload-v2.png", "nea-https.staging.zip"])
        r = self.handover("attach", str(self.run_dir), "--issue", "MOLBLT-1", "--update", **jira)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("updated in place", r.stdout)
        self.assertEqual((state["puts"], len(state["comments"]), state["posts"]), (1, 1, 3))   # zip + 2 screenshots
        body = state["comments"][0]["body"]
        self.assertIn("h5. Connection test (Step 8): verified by GoBiz before this hand-over", body)
        self.assertIn("# *Verified* — GoBiz uploads a test file", body)
        self.assertIn("!V7-sftp-upload-v2.png|width=720!\n_Uploaded 100% \\[listed\\]_", body)
        self.assertIn("# *Verified* — CFT received and processed it", body)
        self.assertIn("!V7-portal-logs.png|width=720!", body)
        self.assertIn("h5. Please confirm on this card", body)
        self.assertIn("downloads the test file from {{gobiz-to-nea-https-stg}} over HTTPS", body)
        for absent in ("artly", "Not verified", "V7-sftp-upload.png", "V7-sftp-download", "V2-read-app", ".mp4",
                       ".cast", "raw/"):
            self.assertNotIn(absent, body)
        h = json.loads((self.zip.parent / "handover.json").read_text())
        self.assertEqual(h["comment"]["evidence"], ["V7-sftp-upload-v2.png", "V7-portal-logs.png"])
        self.assertEqual(h["test"]["g2a-cft-logs"], "verified")
        bak = list(self.zip.parent.glob("comment-20001.*.bak.json"))
        self.assertEqual(len(bak), 1)
        self.assertIn("Not verified before this hand-over", json.loads(bak[0].read_text())["body"])
        r = self.handover("attach", str(self.run_dir), "--issue", "MOLBLT-1", "--update", **jira)
        self.assertIn("comment already there, not posted again", r.stdout)
        self.assertEqual(state["puts"], 1)
        (self.run_dir / "evidence" / "V7-portal-logs.png").write_bytes(b"\x89PNG other size")
        r = self.handover("attach", str(self.run_dir), "--issue", "MOLBLT-1", **jira)
        self.assertEqual(r.returncode, 2)
        self.assertIn("V7-portal-logs.png", r.stderr)
        self.assertEqual(state["posts"], 3)                                       # nothing uploaded on a clash

    def test_step10_form_offers_the_agent_with_permission(self):
        md = (self.run_dir / "run-plan.md").read_text()
        self.assertIn("cft_handover.py build", md)
        self.assertIn("explicit permission", md)


class KeyHelpers(unittest.TestCase):
    m = load("cft_onboard", ONBOARD)

    def test_ssh_forms(self):
        b64 = ssh_rsa_b64()
        self.assertEqual(self.m.normalize_ssh_key(f"'ssh-rsa {b64} someone"), (f"ssh-rsa {b64}", None))
        self.assertIsNone(self.m.normalize_ssh_key("ssh-rsa notbase64!!")[0])
        self.assertIsNone(self.m.normalize_ssh_key("-----BEGIN OPENSSH PRIVATE KEY-----\nabc")[0])
        wrong_type = base64.b64encode(struct.pack(">I", 11) + b"ssh-ed25519" + b"x" * 32).decode()
        self.assertIsNone(self.m.normalize_ssh_key(f"ssh-rsa {wrong_type}")[0])
        ed = base64.b64encode(struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32) + b"e" * 32).decode()
        self.assertIsNone(self.m.normalize_ssh_key(f"ssh-ed25519 {ed}")[0])  # agency key: guide 4.1 wants ssh-rsa
        self.assertEqual(self.m.normalize_ssh_key(f"ssh-ed25519 {ed} gobiz", self.m.GOBIZ_SSH),
                         (f"ssh-ed25519 {ed}", None))  # GoBiz key from molb-util Step 2

    def test_pgp_forms(self):
        self.assertIsNone(self.m.check_pgp_public_key(pgp_block())[1])
        self.assertIn("armored", self.m.check_pgp_public_key("mQENBGsa")[1])
        self.assertIn("public key packet", self.m.check_pgp_public_key(pgp_block(0xB4))[1])

    def test_pgp_key_id_is_rfc4880_v4_fingerprint_tail(self):
        body = v4_key_packet()
        want = hashlib.sha1(b"\x99" + struct.pack(">H", len(body)) + body).hexdigest()[-16:].upper()
        self.assertEqual(self.m.pgp_key_id(pgp_v4_block()), want)
        new_format = base64.b64encode(bytes([0xC6, 0xFF]) + struct.pack(">I", len(body)) + body).decode()
        self.assertEqual(self.m.pgp_key_id(f"-----BEGIN PGP PUBLIC KEY BLOCK-----\n\n{new_format}\n"
                                           "-----END PGP PUBLIC KEY BLOCK-----"), want)
        self.assertIsNone(self.m.pgp_key_id(pgp_block()))               # truncated packet: no ID, no crash

    def test_pgp_key_info_reads_the_self_signature_expiry(self):
        from datetime import datetime, timezone
        day = lambda ts: datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")
        info = self.m.pgp_key_info(pgp_signed_block(life=365 * 86400))
        self.assertEqual(info, {"key_id": self.m.pgp_key_id(pgp_signed_block()), "created": day(1765000000),
                                "expires": day(1765000000 + 365 * 86400)})
        self.assertIsNone(self.m.pgp_key_info(pgp_signed_block())["expires"])                     # no subpacket 9
        self.assertIsNone(self.m.pgp_key_info(pgp_signed_block(life=86400, other_issuer=True))["expires"])  # not self
        self.assertEqual(self.m.pgp_key_info(pgp_block()), {})

    def test_add_months_cuts_to_the_month_end(self):
        self.assertEqual(self.m.add_months("2028-02-29", 12), "2029-02-28")
        self.assertEqual(self.m.add_months("2026-01-31", 1), "2026-02-28")
        self.assertEqual(self.m.add_months("2026-12-22", 1), "2027-01-22")


EVIDENCE = SCRIPTS / "cft_evidence.py"
EV_COMMENT = ROOT / ".github" / "skills" / "qa-evidence-comment" / "scripts" / "evidence_comment.py"
KMS_CT = "AQICAHh" + "B" * 70
PEM = "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQ\n-----END OPENSSH PRIVATE KEY-----"


class Evidence(Base):
    """cft_evidence.py: verification log with critical data redacted before anything is written."""

    def setUp(self):
        super().setUp()
        self.plan(response(), extra=("--gobiz-ssh-pub", CallPlan.gobiz_key(self)))
        self.secret = self.dir / "pw"
        self.secret.write_text("hunter2-super-secret\n")
        self.ev = self.run_dir / "evidence"

    def evidence(self, *args, timeout=30):
        return subprocess.run([sys.executable, "-B", str(EVIDENCE), *args], capture_output=True, text=True,
                              env=clean_env(), timeout=timeout)

    def script(self, body: str) -> Path:
        p = self.dir / "check.sh"
        p.write_text(body)
        return p

    def capture(self, body: str, eid="V7-sftp-upload", *extra):
        return self.evidence("capture", str(self.run_dir), "--row", "8", "--id", eid, "--title", "SFTP upload",
                             "--secret-file", str(self.secret), *extra, "--", "bash", str(self.script(body)))

    def log(self) -> dict:
        return json.loads((self.ev / "evidence.json").read_text())

    def ev_text(self) -> str:
        return "".join(p.read_text(errors="replace") for p in self.ev.rglob("*") if p.is_file())

    def test_checks_say_what_fully_verified_means_and_covers_is_strict(self):
        self.assertEqual(self.capture("echo 'Uploading test.pdf.pgp 100%'\n").returncode, 0)
        r = self.evidence("render", str(self.run_dir), "--id", "V7-sftp-upload", "--verdict", "partial",
                          "--caption", "c", "--covers", "g2a-upload")
        self.assertEqual(r.returncode, 2)                                   # covers proves: pass or fail only
        self.assertIn("--covers needs --verdict pass", r.stderr)
        r = self.evidence("render", str(self.run_dir), "--id", "V7-sftp-upload", "--verdict", "pass",
                          "--caption", "c", "--covers", "nope")
        self.assertEqual(r.returncode, 1)
        self.assertIn("g2a-upload", r.stderr)                              # names the run's checks
        self.assertEqual(self.evidence("render", str(self.run_dir), "--id", "V7-sftp-upload", "--verdict", "partial",
                                       "--caption", "upload; Logs open").returncode, 0)
        (self.ev / "V7-sftp-upload.png").write_bytes(b"\x89PNG old")
        self.evidence("attach", str(self.run_dir), "--id", "V7-sftp-upload", "--file", str(self.ev / "V7-sftp-upload.png"))
        out = self.evidence("checks", str(self.run_dir)).stdout
        self.assertIn("| `g2a-upload` |", out)
        self.assertIn("👉 open — do it before the hand-over", out)
        self.assertIn("V7-sftp-upload` (partial) names no check yet", out)  # how to fix an old item
        self.assertIn("Filter Workflows by", out)                           # how to close the Logs check
        self.assertIn("⏳ after the hand-over (agency)", out)
        r = self.evidence("render", str(self.run_dir), "--from", "V7-sftp-upload", "--id", "V7-sftp-upload-v2",
                          "--verdict", "pass", "--caption", "upload listed", "--covers", "g2a-upload")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("<b>Proves</b> <code>g2a-upload</code>", (self.ev / "html" / "V7-sftp-upload-v2.html").read_text())
        old = next(i for i in self.log()["items"] if i["id"] == "V7-sftp-upload")
        self.assertEqual((old["verdict"], old["covers"]), ("partial", []))        # the old one stays as it was
        self.assertTrue((self.ev / "V7-sftp-upload-v2.cast").is_file())
        out = self.evidence("checks", str(self.run_dir)).stdout
        self.assertIn("| 👉 open — do it before the hand-over | — |", out)  # no screenshot of v2 yet
        (self.ev / "V7-sftp-upload-v2.png").write_bytes(b"\x89PNG new")
        self.evidence("attach", str(self.run_dir), "--id", "V7-sftp-upload-v2", "--file",
                      str(self.ev / "V7-sftp-upload-v2.png"))
        out = self.evidence("checks", str(self.run_dir)).stdout
        self.assertRegex(out, r"\| `g2a-upload` \|[^\n]*✅ verified \| `V7-sftp-upload-v2` \|")
        self.assertEqual(self.evidence("render", str(self.run_dir), "--from", "V7-sftp-upload", "--id",
                                       "V7-sftp-upload-v2", "--verdict", "pass", "--caption", "c").returncode, 2)

    def test_capture_redacts_before_writing_and_keeps_exit_code(self):
        r = self.capture(f"echo 'Connected as {APP_ID}@sftp-pw.cft.stack.gov.sg'\n"
                         "echo 'login hunter2-super-secret password=topsecret99 mail kent@example.gov.sg S1234567D'\n"
                         f"printf '%s\\n' '{PEM}'\necho '{KMS_CT}'\necho 'Authorization: Bearer abcdefghijkl.mnopqrstu'\n"
                         "printf 'up  0%%\\r'; sleep 0.4; printf 'up 100%%\\n'\n"
                         "echo '-rwxr--r-- 780 /gobiz-to-nea-https-stg/test-nea-https-staging.pdf.pgp'\nexit 3\n")
        self.assertEqual(r.returncode, 3, r.stderr)
        for raw in ("hunter2", "topsecret99", "kent@example", "S1234567D", "b3BlbnNz", KMS_CT, "abcdefghijkl"):
            self.assertNotIn(raw, r.stdout + self.ev_text(), raw)
        txt = (self.ev / "V7-sftp-upload.txt").read_text()
        for kept in (f"{APP_ID}@sftp-pw.cft.stack.gov.sg", "up 100%", "/gobiz-to-nea-https-stg/test-nea-https-staging.pdf.pgp"):
            self.assertIn(kept, txt)
        self.assertNotIn("up  0%", txt)                                   # \r overwrote the progress line
        it = self.log()["items"][0]
        self.assertEqual((it["row"], it["exit"], it["kind"], it["timed"]), (8, 3, "terminal", True))
        self.assertTrue(it["step"].startswith("Step 8: Test the connection"))
        for kind in ("secret-file", "secret", "email", "nric", "private-key", "key-block-line", "kms-ciphertext", "token"):
            self.assertIn(kind, it["redacted"])
        self.assertNotIn(str(self.secret), it["command"])                  # only the file's name, never its path
        cast = (self.ev / "V7-sftp-upload.cast").read_text().splitlines()
        self.assertEqual(json.loads(cast[0])["version"], 2)
        self.assertGreater(len(cast), 3)

    def test_capture_refuses_a_secret_split_across_output_chunks(self):
        r = self.capture("printf 'hunter2-su'; sleep 0.8; printf 'per-secret\\n'\n")
        self.assertEqual(r.returncode, 2)
        self.assertIn("nothing kept", r.stderr)
        self.assertFalse((self.ev / "V7-sftp-upload.cast").exists())
        self.assertFalse((self.ev / "evidence.json").exists())

    def test_ids_are_unique_and_rows_must_exist(self):
        self.assertEqual(self.capture("echo ok\n").returncode, 0)
        r = self.capture("echo again\n")
        self.assertEqual(r.returncode, 2)
        self.assertIn("never overwritten", r.stderr)
        r = self.evidence("capture", str(self.run_dir), "--row", "99", "--id", "V99-x", "--title", "x", "--", "true")
        self.assertIn("the plan has rows 1..10", r.stderr)
        r = self.evidence("capture", str(self.run_dir), "--row", "8", "--id", "bad id", "--title", "x", "--", "true")
        self.assertIn("letters, digits", r.stderr)

    def test_render_shows_blurred_chips_not_values_and_a_replay(self):
        self.assertEqual(self.capture("echo 'pw hunter2-super-secret'; sleep 0.4; echo 'Uploading test.pdf.pgp'\n").returncode, 0)
        r = self.evidence("render", str(self.run_dir), "--id", "V7-sftp-upload", "--verdict", "partial",
                          "--caption", "Upload listed; portal Logs open", "--highlight", "Uploading")
        self.assertEqual(r.returncode, 0, r.stderr)
        still = (self.ev / "html" / "V7-sftp-upload.html").read_text()
        replay = (self.ev / "html" / "V7-sftp-upload-replay.html").read_text()
        self.assertIn("PARTLY VERIFIED · SFTP upload", still)
        self.assertIn("<span class='rk'>secret-file</span>", still)
        self.assertIn("<div class='hl'>Uploading test.pdf.pgp</div>", still)
        self.assertIn("Plan row #8", still)
        self.assertIn("function start()", replay)
        self.assertIn("end of capture", replay)
        self.assertNotIn("hunter2", still + replay)
        self.assertEqual(self.log()["items"][0]["verdict"], "partial")

    def test_import_has_no_replay(self):
        src = self.dir / "earlier.txt"
        src.write_text("sftp> put test.pdf.pgp\nUploading test.pdf.pgp\nAQICA" + "x" * 50 + "\n")
        r = self.evidence("import", str(self.run_dir), "--row", "8", "--id", "V7-imported", "--title", "earlier",
                          "--from", str(src), "--at", "2026-12-17T07:51:00Z")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.evidence("render", str(self.run_dir), "--id", "V7-imported", "--verdict", "pass",
                                       "--caption", "listed").returncode, 0)
        self.assertFalse((self.ev / "html" / "V7-imported-replay.html").exists())
        self.assertNotIn("AQICAxxxx", self.ev_text())

    def test_blur_needs_boxes_and_builds_one_blur_per_box(self):
        img = self.dir / "portal.png"
        img.write_bytes(b"\x89PNG\r\n\x1a\n")
        r = self.evidence("blur", str(self.run_dir), "--row", "3", "--id", "V3-key2", "--title", "KEY 2", "--caption", "c",
                          "--verdict", "pass", "--src", str(img))
        self.assertEqual(r.returncode, 1)
        self.assertIn("--none WHY", r.stderr)
        m = load("cft_evidence", EVIDENCE)
        f = m.blur_filter([m.parse_box("10,20,100,30"), m.parse_box("0,0,40,40,1-2.5")], video=True)
        self.assertEqual(f.count("boxblur="), 2)
        self.assertIn("crop=100:30:10:20", f)
        self.assertIn("enable='between(t,1.0,2.5)'", f)
        self.assertTrue(f.endswith("[out]"))
        with self.assertRaises(SystemExit):
            m.parse_box("1,2,3")

    def test_jira_manifest_and_report_list_the_evidence(self):
        self.assertEqual(self.capture("echo 'Uploading test.pdf.pgp'\n").returncode, 0)
        self.assertEqual(self.evidence("render", str(self.run_dir), "--id", "V7-sftp-upload", "--verdict", "partial",
                                       "--caption", "Upload listed; portal Logs open").returncode, 0)
        r = self.evidence("jira", str(self.run_dir), "--issue", "MOLBLT-7977", "--out", str(self.ev / "jira-comment.json"))
        self.assertEqual(r.returncode, 2)                                  # no screenshot yet
        (self.ev / "V7-sftp-upload.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        self.assertEqual(self.evidence("attach", str(self.run_dir), "--id", "V7-sftp-upload",
                                       "--file", str(self.ev / "V7-sftp-upload.png")).returncode, 0)
        r = self.evidence("jira", str(self.run_dir), "--issue", "MOLBLT-7977", "--out", str(self.ev / "jira-comment.json"))
        self.assertEqual(r.returncode, 0, r.stderr)
        m = json.loads((self.ev / "jira-comment.json").read_text())
        case = m["acs"][0]["cases"][0]
        self.assertEqual((m["acs"][0]["id"], case["phase"], case["result"], m["verdict"]), ("Row 8", "CHECK", "PASS", "PASS"))
        self.assertIn("partly verified: row 8 (Upload listed; portal Logs open)", m["verdict_note"])
        self.assertEqual([e["file"] for e in case["evidence"]], ["V7-sftp-upload.png"])   # never .cast/.txt/.html
        mf = str(self.ev / "jira-comment.json")
        ec = [sys.executable, "-B", str(EV_COMMENT)]
        subprocess.run(ec + ["audit-init", "--manifest", mf, "--art", str(self.ev)], capture_output=True, text=True, check=True)
        audit = json.loads(Path(mf + ".audit.json").read_text())
        for row in audit:
            row.update(verdict="ok", shows="test")
        Path(mf + ".audit.json").write_text(json.dumps(audit))
        r = subprocess.run(ec + ["render", "--manifest", mf, "--art", str(self.ev)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Row 8 · Verification · SFTP upload", r.stdout)
        rep = JobSettingsAndReport.report(self)
        self.assertIn("## Evidence (verification log)", rep)
        self.assertIn("| #8 | `V7-sftp-upload` SFTP upload | Upload listed; portal Logs open | partly verified | "
                      "`V7-sftp-upload.png` |", rep)

    def test_report_without_evidence_says_how_to_record_it(self):
        self.assertIn("- none recorded yet: `cft_evidence.py capture", JobSettingsAndReport.report(self))


if __name__ == "__main__":
    unittest.main()
