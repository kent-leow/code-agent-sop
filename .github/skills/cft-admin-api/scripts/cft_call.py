#!/usr/bin/env python3
"""One CFT Admin API call, sent from inside our network through the call runner (ECS Exec, proof of concept).

Usage: cft_call.py --env staging|prod --run DIR [--write] [--confirm-prod "<op> <target>"] [--timeout 60] OP [ARG]
  OP: selftest              runner reachable + in-container encryption round trip (no CFT call)
      health                GET <prefix>/health (no token: the spec marks it public)
      read-app ID           GET <prefix>/applications/{ID}   -> DIR/existing/app-<ID>.json (non-secret fields)
      read-key ID           GET <prefix>/keys/{ID}           -> DIR/existing/key-<ID>.json
      read-workflow ID      GET <prefix>/workflows/{ID}      -> DIR/existing/workflow-<ID>.json
      read-webhook ID       GET <prefix>/webhooks/{ID}       -> DIR/existing/webhook-<ID>.json
      create NAME           POST the plan step NAME from DIR/run-plan.json (needs --write): an application, a key
                            or a workflow. A key's public key (CFT makes it for Sender keys) -> DIR/keys/<NAME>.asc
  ID: the 26-character ULID (workflows: never the vanity ID); lower case is turned into upper case.
  <prefix>: /admin/v1 (CFT Admin API spec 1.0.0, references/cft-admin-apis.yaml); CFT_<ENV>_API_PREFIX overrides it.

Guards, all checked before any network call:
  - create needs --write; the step must not be blocked, every $ref must have a recorded ID (recorded by a person,
    or made by an earlier create of this run), and the name must not already be recorded in DIR/ids.json
    (no re-create, including after an unknown outcome)
  - production needs: SKILL.md `status: active`, CFT_PROD_* settings, CFT_PROD_RUNNER_READY=1 and
    --confirm-prod exactly "<op> <target>"
Secrets: the client secret is sent only in the token request body from this process (never on a command line).
One-time secrets in CFT responses (clientSecret, sftpClientPassword) are encrypted inside the runner with this
run's RSA public key (OAEP) and saved to DIR/secrets.enc.json; the private key stays in
~/.cft-onboarding/<run>/key.pem (0600). Plain values are never printed or written.
POC limit: the short-lived CFT token is part of the ECS Exec command, so the cloud audit log records it.
Exit: 0 ok · 1 refused / usage / runner error · 3 CFT answered with an error (recorded).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets as pysecrets
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

SKILL_MD = Path(__file__).resolve().parents[1] / "SKILL.md"
API_BASE = "https://admin-api.cft.stack.gov.sg"
API_PREFIX = "/admin/v1"         # spec 1.0.0; the 14-16 Dec 2026 staging calls answered on /admin (CFT_STG_API_PREFIX)
TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
REGION = "ap-southeast-1"
ENVS = {
    "staging": {"prefix": "CFT_STG", "profile": "staging", "project": "01HKNY9FQR83XA52QTV0ZTKT3E",
                "scope": "api://1d52a527-ce0f-4fc2-9bbe-b6647009a67a/.default",
                "cluster": "staging-ecs", "service": "staging-castle-mock", "container": "staging-castle-mock",
                "api_prefix": API_PREFIX},
    "prod": {"prefix": "CFT_PROD", "profile": "prod-elevated", "project": None, "scope": None,
             "cluster": None, "service": None, "container": None, "api_prefix": API_PREFIX},
}
ULID = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")
PREFIX = re.compile(r"^(/[a-z0-9]+)+$")
READS = {"read-app": ("app", "applications"), "read-key": ("key", "keys"),
         "read-workflow": ("workflow", "workflows"), "read-webhook": ("webhook", "webhooks")}
CREATES = {"app": "applications", "key": "keys", "workflow": "workflows"}   # webhooks: a person (SKILL.md)
ID_FIELD = {"app": "clientId", "key": "keyId", "workflow": "workflowId", "webhook": "webhookId"}
ONE_TIME_FIELDS = ("clientSecret", "sftpClientPassword")
NO_TOKEN = "none"
HIDE = re.compile(r"secret|password|passwd|token|privatekey", re.I)
MARK = "CFTRESULT:"
NOT_SENT = ("encrypt_failed",)  # runner errors raised before the CFT request leaves the container
EXIT_REFUSED, EXIT_CFT_ERROR = 1, 3
TOKEN_TIMEOUT = 20

# Runs inside the runner container (python3 + openssl there). Reads config from env P (base64 JSON), token from T.
REMOTE = r'''
import base64,json,os,subprocess,tempfile,urllib.request,urllib.error,zlib
c=json.loads(zlib.decompress(base64.b64decode(os.environ["P"])))
def enc(v):
    with tempfile.NamedTemporaryFile("w",suffix=".pem",delete=False) as f: f.write(c["pub"])
    try:
        r=subprocess.run(["openssl","pkeyutl","-encrypt","-pubin","-inkey",f.name,"-pkeyopt","rsa_padding_mode:oaep"],input=v.encode(),capture_output=True,timeout=20)
    finally: os.unlink(f.name)
    return base64.b64encode(r.stdout).decode() if r.returncode==0 and r.stdout else None
out={"enc":{},"lost":[]}
if c.get("pub"):
    out["probe"]=enc(c["probe"])
    if not out["probe"]: raise SystemExit(print("%s"+json.dumps({"error":"encrypt_failed"})))
if c.get("path"):
    data=json.dumps(c["body"]).encode() if c.get("body") is not None else None
    hd={"Accept":"application/json","Content-Type":"application/json"}
    if os.environ.get("T","none")!="none": hd["Authorization"]="Bearer "+os.environ["T"]
    q=urllib.request.Request(c["base"]+c["path"],data=data,method=c["method"],headers=hd)
    try:
        r=urllib.request.urlopen(q,timeout=25); st,raw,h=r.status,r.read(),r.headers
    except urllib.error.HTTPError as e: st,raw,h=e.code,e.read(),e.headers
    except Exception as e: raise SystemExit(print("%s"+json.dumps({"error":"request_failed","detail":type(e).__name__})))
    try: b=json.loads(raw or b"{}")
    except ValueError: b={"_raw_length":len(raw)}
    for k in c.get("secret_fields",[]):
        if isinstance(b,dict) and k in b:
            e=enc(str(b.pop(k)))
            if e: out["enc"][k]=e
            else: out["lost"].append(k)
    out.update(status=st,body=b,retry_after=h.get("Retry-After"),rate_left=h.get("X-RateLimit-Remaining"))
print("%s"+json.dumps(out))
''' % (MARK, MARK, MARK)
ENV_VARS = {"project": "PROJECT_ID", "scope": "SCOPE", "cluster": "RUNNER_CLUSTER", "service": "RUNNER_SERVICE",
            "container": "RUNNER_CONTAINER", "api_prefix": "API_PREFIX"}
PROD_VARS = ("TENANT_ID", "CLIENT_ID", "CLIENT_SECRET", "SCOPE", "PROJECT_ID",
             "RUNNER_CLUSTER", "RUNNER_SERVICE", "RUNNER_CONTAINER")


class Refused(Exception):
    pass


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def skill_status() -> str:
    m = re.search(r"^\s+status:\s*(\S+)", SKILL_MD.read_text(), re.M) if SKILL_MD.exists() else None
    return m.group(1) if m else "unknown"


def env_cfg(env: str) -> dict:
    base = dict(ENVS[env])
    for key, var in ENV_VARS.items():
        base[key] = os.environ.get(f"{base['prefix']}_{var}") or base[key]
    if not PREFIX.match(base["api_prefix"]):
        raise Refused(f"{base['prefix']}_API_PREFIX must look like /admin/v1 (lower-case path segments)")
    return base


def target_of(a) -> str:
    return a.arg or ""


def guard(a, plan, ids) -> dict:
    """Every refusal happens here, before any network call. Returns the plan step for create, else {}."""
    target = target_of(a)
    if a.op in READS and not ULID.match(target):
        raise Refused(f"{a.op} needs the 26-character {READS[a.op][0]} ID (ULID: 0-9, A-Z without I, L, O, U)"
                      + ("; the vanity ID is not accepted" if a.op == "read-workflow" else ""))
    if a.op == "create" and not target:
        raise Refused("create needs the plan step name")
    if a.env == "prod":
        missing = [f"CFT_PROD_{v}" for v in PROD_VARS if not os.environ.get(f"CFT_PROD_{v}")]
        if skill_status() != "active":
            raise Refused("production is off: cft-admin-api SKILL.md status is not 'active' (proof of concept)")
        if missing:
            raise Refused("production is off: missing " + ", ".join(missing))
        if os.environ.get("CFT_PROD_RUNNER_READY") != "1":
            raise Refused("production is off: the production call runner is not ready (CFT_PROD_RUNNER_READY)")
        expected = f"{a.op} {target}".strip()
        if a.confirm_prod != expected:
            raise Refused(f'production needs --confirm-prod "{expected}" after the user confirms twice')
    if a.op != "create":
        return {}
    if not a.write:
        raise Refused(f"create is a write: show the developer the plan step '{target}' and re-run with --write "
                      "only after their yes")
    if plan.get("env") != a.env:
        raise Refused(f"run plan is for {plan.get('env')}, not {a.env}")
    step = next((s for s in plan.get("steps", []) if s["name"] == target), None)
    if step is None:
        raise Refused(f"no plan step named '{target}' in run-plan.json")
    if step.get("blocked"):
        raise Refused(f"step '{target}' is blocked: {step['blocked']}")
    own = f"{step['kind']}:{step['name']}"
    prev = ids.get("items", {}).get(own)
    if prev and prev.get("id"):
        raise Refused(f"'{target}' exists, ID {prev['id']}; never created twice")
    if prev and prev.get("status") == "unknown":
        raise Refused(f"last create of '{target}' had an unknown outcome; check the portal, then record its ID")
    if prev and prev.get("status") == "exists_in_cft":
        raise Refused(f"'{target}' already exists in CFT (409); look up its ID in the portal and record it")
    if step["kind"] not in CREATES:
        raise Refused(f"'{target}' is a {step['kind']}: the Admin API create for it is not used here (SKILL.md)")
    refs = list(step.get("needs", [])) + list(step.get("after", []))
    missing = [r for r in refs if not ids.get("items", {}).get(r, {}).get("id")]
    if missing:
        raise Refused("create or record these first: " + ", ".join(missing))
    return step


def resolve(obj, ids):
    if isinstance(obj, dict):
        if set(obj) == {"$ref"}:
            return ids["items"][obj["$ref"]]["id"]
        return {k: resolve(v, ids) for k, v in obj.items()}
    if isinstance(obj, list):
        return [resolve(v, ids) for v in obj]
    return obj


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text())
    except ValueError as e:
        raise Refused(f"{path.name} is not valid JSON ({e})")


def write_private(path: Path, text: str):
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(path, 0o600)


# ---------------------------------------------------------------- network pieces (mocked in tests)

def mint_token(cfg) -> str:
    pre = cfg["prefix"]
    need = {k: os.environ.get(f"{pre}_{k}") for k in ("TENANT_ID", "CLIENT_ID", "CLIENT_SECRET")}
    absent = [f"{pre}_{k}" for k, v in need.items() if not v]
    if absent:
        raise Refused("missing settings: " + ", ".join(absent) + " (setup_env.sh, CFT group)")
    data = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": need["CLIENT_ID"],
                                   "client_secret": need["CLIENT_SECRET"], "scope": cfg["scope"]}).encode()
    req = urllib.request.Request(TOKEN_URL.format(tenant=urllib.parse.quote(need["TENANT_ID"])), data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TOKEN_TIMEOUT) as r:
            token = json.loads(r.read()).get("access_token", "")
    except urllib.error.HTTPError as e:
        try:
            code = json.loads(e.read()).get("error", "")
        except ValueError:
            code = ""
        raise Refused(f"token request refused: HTTP {e.code} {code}".strip())
    except (urllib.error.URLError, OSError) as e:
        raise Refused(f"token request failed: {getattr(e, 'reason', e)} (network blocked? run unsandboxed)")
    if not token:
        raise Refused("token response had no access_token")
    return token


def aws_env() -> dict:
    env = dict(os.environ)
    extra = [p for p in ("/opt/homebrew/bin", "/usr/local/bin") if Path(p).is_dir()]
    env["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
    for k in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE"):
        env.pop(k, None)
    return env


def find_task(cfg, timeout) -> str:
    r = subprocess.run(["aws", "ecs", "list-tasks", "--profile", cfg["profile"], "--region", REGION, "--cluster",
                        cfg["cluster"], "--service-name", cfg["service"], "--desired-status", "RUNNING",
                        "--query", "taskArns[0]", "--output", "text"],
                       capture_output=True, text=True, timeout=timeout, env=aws_env())
    arn = r.stdout.strip()
    if r.returncode or not arn.startswith("arn:"):
        hint = "SSO expired? aws sso login --profile staging" if "expired" in r.stderr.lower() or "token" in r.stderr.lower() else r.stderr.strip()[-200:]
        raise Refused(f"no running runner task in {cfg['cluster']}/{cfg['service']} ({hint})")
    return arn


def run_remote(cfg, task_arn, token, payload: dict, timeout) -> dict:
    p = base64.b64encode(zlib.compress(json.dumps({**payload, "base": API_BASE}).encode(), 9)).decode()
    prog = base64.b64encode(zlib.compress(REMOTE.encode(), 9)).decode()
    command = (f"sh -c 'T={token} P={p} Q={prog} python3 -c \"import os,base64,zlib;"
               f"exec(zlib.decompress(base64.b64decode(os.environ[chr(81)])))\"'")
    try:
        r = subprocess.run(["aws", "ecs", "execute-command", "--profile", cfg["profile"], "--region", REGION,
                            "--cluster", cfg["cluster"], "--task", task_arn, "--container", cfg["container"],
                            "--interactive", "--command", command],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, env=aws_env())
    except subprocess.TimeoutExpired:
        return {"error": "runner_timeout"}
    for line in (r.stdout or "").replace("\r", "").splitlines():
        if line.startswith(MARK):
            try:
                return json.loads(line[len(MARK):])
            except ValueError:
                break
    hint = "SessionManagerPlugin missing" if "SessionManagerPlugin" in (r.stderr or "") else f"exit {r.returncode}"
    return {"error": "no_result_line", "detail": hint}


def run_key(run_dir: Path):
    base = Path(os.environ.get("CFT_ONBOARDING_KEY_DIR", str(Path.home() / ".cft-onboarding")))
    kdir = base / run_dir.resolve().name
    kdir.mkdir(parents=True, exist_ok=True)
    os.chmod(base, 0o700)
    os.chmod(kdir, 0o700)
    key = kdir / "key.pem"
    openssl = shutil.which("openssl") or "openssl"
    if not key.exists():
        old = os.umask(0o077)
        try:
            subprocess.run([openssl, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072", "-out", str(key)],
                           check=True, capture_output=True, timeout=60)
        finally:
            os.umask(old)
    os.chmod(key, 0o600)
    pub = subprocess.run([openssl, "pkey", "-in", str(key), "-pubout"], check=True, capture_output=True, text=True,
                         timeout=30).stdout
    return key, pub


def decrypt_probe(key: Path, b64: str) -> str:
    r = subprocess.run([shutil.which("openssl") or "openssl", "pkeyutl", "-decrypt", "-inkey", str(key),
                        "-pkeyopt", "rsa_padding_mode:oaep"], input=base64.b64decode(b64), capture_output=True, timeout=30)
    return r.stdout.decode() if r.returncode == 0 else ""


# ---------------------------------------------------------------- output

def _strip_secrets(v):
    if isinstance(v, dict):
        return {k: _strip_secrets(x) for k, x in v.items() if not HIDE.search(k)}
    if isinstance(v, list):
        return [_strip_secrets(x) for x in v]
    return v


def safe_fields(body) -> dict:
    """Non-secret fields only, at every depth (workflow keys, webhooks, apps), for screen, ids.json, existing/."""
    return _strip_secrets(body) if isinstance(body, dict) else {}


def show(v) -> str:
    return v if isinstance(v, str) else json.dumps(v, separators=(", ", ": "))


def save_existing(run_dir: Path, op: str, arg: str, fields: dict) -> Path:
    """A read of something already in CFT, kept for `cft_onboard.py reconcile` (non-secret fields only)."""
    kind = READS[op][0]
    ident = fields.get(ID_FIELD[kind])
    ident = ident.upper() if isinstance(ident, str) and ULID.match(ident.upper()) else arg
    folder = run_dir / "existing"
    folder.mkdir(exist_ok=True)
    path = folder / f"{kind}-{ident}.json"
    path.write_text(json.dumps({"kind": kind, "id": ident, "read_at": now(), "fields": fields}, indent=2) + "\n")
    return path


def expected_secret(body: dict):
    """The one-time secret an application create should return (spec: only when the CFT engine issued it)."""
    if body.get("appType") == "HTTPS Client":
        return "clientSecret"
    if body.get("appType") == "SFTP Client" and "password" in str(body.get("sftpClientAuth", "")).lower():
        return "sftpClientPassword"
    return None


def save_public_key(run_dir: Path, name: str, fields: dict):
    """A key create returns the public key (CFT makes it for Sender keys): public, saved to DIR/keys/<name>.asc
    and replaced in the fields by the file name, so ids.json and the screen stay short. Returns (file, PGP key ID)."""
    pub = fields.pop("publicKey", None)
    if not isinstance(pub, str) or "BEGIN PGP PUBLIC KEY BLOCK" not in pub:
        return None, None
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import cft_onboard  # noqa: E402  (lazy: only key creates need the PGP parser)
    folder = run_dir / "keys"
    folder.mkdir(exist_ok=True)
    path = folder / f"{name}.asc"
    path.write_text(pub if pub.endswith("\n") else pub + "\n")
    kid = cft_onboard.pgp_key_id(pub)
    fields["publicKeyFile"] = str(path.relative_to(run_dir))
    if kid:
        fields["pgpKeyId"] = kid
    return path, kid


def cft_hint(status: int, code, retry_after) -> str:
    if status == 409:
        return " — exists in CFT: look up its ID in the portal and record it"
    if status == 422:
        return " — CFT checked the values and refused them (details below): fix the plan; not retried"
    if status == 429 and code == "QUOTA_EXCEEDED":
        return " — the project quota is full (100 applications, 50 workflows): ask CFT to raise it; not retried"
    if status == 429:
        wait = f"wait {retry_after} s" if retry_after else "wait 2 minutes"
        return f" — rate limited (50 calls per 2 minutes per source IP, all endpoints): {wait}; not retried"
    return ""


def log_call(run_dir: Path, entry: dict):
    with open(run_dir / "calls.jsonl", "a") as f:
        f.write(json.dumps(entry) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env", required=True, choices=sorted(ENVS))
    ap.add_argument("--run", required=True, help="run folder from cft_onboard.py (run-plan.json, ids.json)")
    ap.add_argument("--write", action="store_true", help="allow a create (only after the developer's yes)")
    ap.add_argument("--confirm-prod", help='production only: exactly "<op> <target>"')
    ap.add_argument("--timeout", type=int, default=90, help="seconds for the runner session")
    ap.add_argument("op", choices=["selftest", "health", *READS, "create"])
    ap.add_argument("arg", nargs="?")
    a = ap.parse_args(argv)
    if a.op in READS and a.arg:
        a.arg = a.arg.strip().upper()                     # spec: app, key, webhook IDs are case-insensitive

    run_dir = Path(a.run)
    try:
        if not run_dir.is_dir():
            raise Refused(f"run folder {run_dir} not found (run cft_onboard.py check/plan first)")
        plan = load_json(run_dir / "run-plan.json", {})
        ids = load_json(run_dir / "ids.json", {"schema": 1, "env": a.env, "items": {}})
        step = guard(a, plan, ids)
        cfg = env_cfg(a.env)
        payload, key = {}, None
        if a.op == "selftest" or (step and step["kind"] == "app"):
            key, pub = run_key(run_dir)
            payload.update(pub=pub, probe=pysecrets.token_hex(8))
        api = cfg["api_prefix"]
        if a.op == "health":
            payload.update(method="GET", path=f"{api}/health")
        elif a.op in READS:
            payload.update(method="GET", path=f"{api}/{READS[a.op][1]}/{a.arg}")
        elif a.op == "create":
            body = {"projectId": cfg["project"], **resolve(step["body"], ids)}
            payload.update(method="POST", path=f"{api}/{CREATES[step['kind']]}", body=body,
                           secret_fields=list(ONE_TIME_FIELDS))
        task = find_task(cfg, a.timeout)
        token = NO_TOKEN if a.op in ("selftest", "health") else mint_token(cfg)
        res = run_remote(cfg, task, token, payload, a.timeout)
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return EXIT_REFUSED
    except (subprocess.SubprocessError, OSError) as e:
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_REFUSED

    target = target_of(a)
    probe_ok = key is None or ("probe" in res and decrypt_probe(key, res["probe"]) == payload["probe"])
    entry = {"at": now(), "env": a.env, "op": a.op, "target": target}
    if "error" in res:
        unknown = a.op == "create" and res["error"] not in NOT_SENT
        entry.update(status="unknown" if unknown else "error", code=res["error"], message=res.get("detail", ""))
    else:
        body = res.get("body", {})
        status = res.get("status", "ok")  # selftest: no CFT call, so no HTTP status
        err = isinstance(body, dict) and "code" in body and isinstance(status, int) and status >= 400
        entry.update(status=status, code=body.get("code") if err else None,
                     message=body.get("message") if err else None, retry_after=res.get("retry_after"))
    log_call(run_dir, entry)

    if a.op == "selftest":
        ok = "error" not in res and probe_ok
        print("OK: runner reachable; in-container encryption round trip works" if ok
              else f"ERROR: selftest failed ({res.get('error', 'encryption_check_failed')})",
              file=sys.stdout if ok else sys.stderr)
        return 0 if ok else EXIT_REFUSED

    if "error" in res:
        if a.op == "create":
            record(run_dir, ids, step, entry, {}, {}, [])
        extra = {"unknown": " — outcome unknown: check the portal before any retry, then record the ID",
                 "error": " — not sent to CFT" if a.op == "create" else ""}[entry["status"]]
        print(f"ERROR: {res['error']} {res.get('detail', '')}".rstrip() + extra, file=sys.stderr)
        return EXIT_REFUSED

    body = res.get("body", {})
    fields = safe_fields(body)
    lost = res.get("lost", [])
    status = res["status"]
    kid = None
    if a.op == "create" and step["kind"] == "key" and status < 300:
        _, kid = save_public_key(run_dir, step["name"], fields)
    if a.op == "create":
        record(run_dir, ids, step, entry, fields, res.get("enc", {}), lost)
    if status >= 400:
        print(f"CFT {status} {entry['code']}: {entry['message']}{cft_hint(status, entry['code'], entry['retry_after'])}",
              file=sys.stderr)
        for d in (body.get("details") or []) if isinstance(body, dict) else []:
            print(f"  - {d.get('field')}: {d.get('issue')}", file=sys.stderr)
        return EXIT_CFT_ERROR
    print(f"CFT {status} OK" + (f" — ID {fields.get(ID_FIELD[step['kind']])}" if a.op == "create" else "")
          + (f" ({res['rate_left']} calls left in this 2-minute window)" if res.get("rate_left") is not None else ""))
    for k, v in fields.items():
        print(f"  {k}: {show(v)}")
    if a.op in READS:
        print(f"  saved: {save_existing(run_dir, a.op, a.arg, fields)} (for cft_onboard.py reconcile)")
    for k in res.get("enc", {}):
        print(f"  {k}: <encrypted to {run_dir / 'secrets.enc.json'}; never shown>")
    for k in lost:
        print(f"WARNING: {k} could not be encrypted in the runner and was discarded; reset it in the CFT portal",
              file=sys.stderr)
    want = expected_secret(step["body"]) if a.op == "create" and step["kind"] == "app" else None
    if want and want not in res.get("enc", {}) and want not in lost:
        print(f"WARNING: CFT returned no {want} for '{step['name']}' (the spec sends it only when the CFT engine "
              "issued one): check the application in the portal and reset the credential there if it is needed",
              file=sys.stderr)
    if kid and step["body"].get("keyType") == "SENDER":
        print(f"NEXT (person, portal): guide convention — open key '{step['name']}' (Keys) and add its PGP key ID "
              f"{kid} as a second Key Tag; the Admin API cannot change a key")
    if not probe_ok:
        print("WARNING: this machine could not decrypt the runner's test value; check the run key before relying on "
              "secrets.enc.json", file=sys.stderr)
    return 0


def record(run_dir: Path, ids: dict, step: dict, entry: dict, fields: dict, enc: dict, lost: list):
    own = f"{step['kind']}:{step['name']}"
    status = entry["status"]
    item = {"name": step["name"], "kind": step["kind"], "id": None, "status": status, "code": entry.get("code"),
            "message": entry.get("message"), "at": entry["at"]}
    if lost:
        item["secrets_discarded"] = lost
    if isinstance(status, int) and status < 300:
        item["id"] = fields.get(ID_FIELD[step["kind"]])
        item["fields"] = {k: v for k, v in fields.items() if k != "projectId"}
    elif status == 409:
        item["status"] = "exists_in_cft"
    if entry.get("retry_after"):
        item["retry_after"] = entry["retry_after"]
    ids.setdefault("items", {})[own] = item
    ids["env"] = entry["env"]
    (run_dir / "ids.json").write_text(json.dumps(ids, indent=2) + "\n")
    if enc:
        path = run_dir / "secrets.enc.json"
        store = json.loads(path.read_text()) if path.exists() else {}
        store[own] = {"key": f"~/.cft-onboarding/{run_dir.resolve().name}/key.pem", "scheme": "RSA-OAEP", "fields": enc}
        write_private(path, json.dumps(store, indent=2) + "\n")


if __name__ == "__main__":
    sys.exit(main())
