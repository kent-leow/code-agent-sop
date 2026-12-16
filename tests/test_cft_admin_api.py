"""cft-admin-api skill: form check, call plan, call guards, job settings, report — all offline (no network)."""
import base64
import contextlib
import csv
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
    def gobiz_key(self) -> str:
        p = self.dir / "gobiz.pub"
        p.write_text(f"ssh-rsa {ssh_rsa_b64(b'g')} engineer@laptop\n")
        return str(p)

    def test_both_directions_follow_the_guide(self):
        plan, _ = self.plan(response(**{"Do you require file transfer from Agency to GoBusiness?": "Yes",
                                        "Do you require file encryption from Agency to GoBusiness?": "Yes"}),
                            extra=("--gobiz-ssh-pub", self.gobiz_key()))
        steps = {s["name"]: s for s in plan["steps"]}
        self.assertEqual(list(steps), ["gobiz (nea)", "nea", "gobiz-to-nea-staging", "nea-to-gobiz-staging"])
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
        self.assertNotIn("app:nea", steps["nea-to-gobiz-staging"]["needs"])
        self.assertIn("key:nea-uses-this-public-key-to-encrypt-files-via-cft-to-gobiz", steps["nea-to-gobiz-staging"]["needs"])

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
        self.assertEqual(guides, ["Step 5a", "Step 6", "Step 7a", "Step 8", "Step 9", "Step 10"])
        md = (self.run_dir / "run-plan.md").read_text()
        self.assertIn("| 6 | 👤 check portal → 🤖 create | Step 7 + 7a | Create workflow `gobiz-to-nea-staging`", md)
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
        self.assertEqual(guides, ["Step 2", "Step 3", "Step 4.2", "Step 5a", "Step 5b", "Step 6",
                                  "Step 7a", "Step 7 + 7a", "Step 7 + 7a", "Step 8", "Step 9", "Step 10"])
        self.assertEqual(len(plan["order"]), len(plan["steps"]) + len(plan["manual"]))
        recorded_at = {r: i for i, o in enumerate(plan["order"]) if "manual" in o
                       for r in plan["manual"][o["manual"]].get("record", [])}
        for i, o in enumerate(plan["order"]):
            if "call" in o:
                self.assertEqual(o["who"], "agent")
                for r in steps[o["call"]]["needs"]:
                    self.assertLess(recorded_at[r], i, f"{r} must be recorded before {steps[o['call']]['name']}")
        step9 = next(o for o in plan["order"] if "manual" in o and plan["manual"][o["manual"]]["guide"] == "Step 9")
        self.assertEqual(step9["who"], "agent+person")
        md = (self.run_dir / "run-plan.md").read_text()
        self.assertIn("cannot list applications or workflows", md)
        self.assertIn("| 1 | 👤 you | Step 2 |", md)
        self.assertIn("| 2 | 👤 check portal → 🤖 create | Step 3 | Create app `gobiz (nea)`", md)
        self.assertIn("| 4 | 👤 you → 🤖 records the ID | Step 5a |", md)

    def test_env_label_shortens_workflows_only(self):
        both = response(**{"Do you require file transfer from Agency to GoBusiness?": "Yes",
                           "Do you require file encryption from Agency to GoBusiness?": "No"})
        plan, _ = self.plan(both, extra=("--team", "eaisx", "--env-label", "stg", "--gobiz-ssh-pub", self.gobiz_key()))
        steps = {s["name"]: s for s in plan["steps"]}
        self.assertEqual(list(steps), ["gobiz (nea)", "nea-eaisx", "gobiz-to-nea-eaisx-stg", "nea-eaisx-to-gobiz-stg"])
        hooks = {h["webhookId"]["$ref"] for s in plan["steps"] for h in s["body"].get("webhooks", [])}
        self.assertEqual(hooks, {"webhook:staging-cft-notification-service", "webhook:staging-cft-webhook-consumer",
                                 "webhook:nea-eaisx-staging-webhook"})
        step6 = next(m for m in plan["manual"] if m["guide"] == "Step 6")
        self.assertEqual(step6["record"], ["webhook:nea-eaisx-staging-webhook"])

    def test_key_steps_carry_guide_tags_and_names(self):
        plan, _ = self.plan(response(**{"Do you require file transfer from Agency to GoBusiness?": "Yes",
                                        "Do you require file encryption from Agency to GoBusiness?": "Yes"}),
                            extra=("--team", "eaisx", "--env-label", "stg", "--gobiz-ssh-pub", self.gobiz_key()))
        manual = {m["guide"]: m for m in plan["manual"]}
        a, b = manual["Step 5a"], manual["Step 5b"]
        self.assertEqual(a["values"], ["gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea",
                                       "cft-uses-this-key-to-encrypt-files-from-gobiz-via-cft-to-nea-eaisx"])
        self.assertIn("KEY 1 `gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea` (Sender, PGP, expiry 1 year, "
                      "tags `gobiz-to-nea`", a["what"])
        self.assertIn("tags `gobiz-to-nea-eaisx` + the agency key's PGP key ID", a["what"])
        self.assertEqual(b["values"], ["nea-uses-this-public-key-to-encrypt-files-via-cft-to-gobiz",
                                       "cft-uses-this-key-to-encrypt-files-from-nea-via-cft-to-gobiz"])
        self.assertIn("name `GoBusiness Staging for file transfers from nea via cft`", b["what"])
        self.assertEqual(b["what"].count("tags `nea-to-gobiz`"), 2)
        for m in (a, b):
            self.assertIn("already exists from another team", m["what"])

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
        self.assertIn("| 3 | workflow | `gobiz-to-nea-staging` | not run |", md)
        self.assertIn('--name "gobiz-uses-this-public-key-to-encrypt-files-via-cft-to-nea"', md)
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
        self.assert_refused(["--write", "create", "gobiz-to-nea-staging"], "record these IDs first: key:k1")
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
        self.assertEqual((payload["method"], payload["path"]), ("GET", f"/admin/applications/{APP_ID}"))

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
        code, _, err = self.call("health")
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


if __name__ == "__main__":
    unittest.main()
