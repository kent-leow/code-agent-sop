#!/usr/bin/env python3
"""Post-deploy sanity check for MOLB / GoBusiness ECS apps (read-only).

  python3 sanity.py --env prod --apps molb-licence-service,molb-agency-portal-web [--expect <image tag/sha>]
                    [--deploy-at 2026-12-08T09:50:00Z] [--baseline 3h] [--json]

Per app, from the latest ECS deployment (T0 = PRIMARY createdAt, T1 = settled/updatedAt):
  ecs      desired/running/pending, rolloutState, failedTasks, task definition + image
  crash    STOPPED tasks that started after T0 (crash-loop) — ECS keeps them ~1h
  targets  ALB target health of every target group on the service
  5xx      ALB HTTPCode_Target_5XX_Count + RequestCount: [T0-baseline, T0) vs [T1, now]
  tasks    distinct log streams before T0 vs desired (silent capacity drop)
  startup  Spring Boot "Started … in … seconds" lines since T0 (apps with log_level only)
  errors   log_level ERROR per hour: before vs after

Reuses aws-access/scripts/aws_ro.sh and opensearch-logs/scripts/os_query.py (needs VPN + SSO).
Exit: 0 ran (verdicts in output) · 1 error. Never writes anything.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parents[2]
AWS_RO = SKILLS_DIR / "aws-access" / "scripts" / "aws_ro.sh"
OS_QUERY = SKILLS_DIR / "opensearch-logs" / "scripts" / "os_query.py"
SGT = timezone(timedelta(hours=8))

# env -> (aws-access env, resource prefix used by ECS services, clusters and OpenSearch indices)
ENVS = {"prod": ("prod", "prod"), "production": ("prod", "prod"),
        "stg": ("staging", "staging"), "staging": ("staging", "staging"),
        "qa": ("staging", "qa"), "dev": ("staging", "dev")}
# repo/app name (minus "molb-") -> ECS/OpenSearch short name, where they differ
ALIASES = {"agency-portal-backend": "ap-backend", "agency-portal-web": "ap-web"}
STARTUP_Q = 'message:"Started" AND message:"seconds" AND message:"process running"'
ERROR_RATE_FACTOR, ERROR_RATE_MIN = 2.0, 5.0   # WARN when after/h > 2x before/h and >= 5/h
SHORT_WINDOW_MIN = 10                          # after-window shorter than this -> low confidence note
LEVEL_FIELDS = ("log_level", "level")          # os_query --level only filters log_level -> use --q per field


def die(msg: str):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def aws(env: str, *args: str) -> dict:
    r = subprocess.run(["bash", str(AWS_RO), "--env", env, "--", *args, "--output", "json"],
                       capture_output=True, text=True, timeout=180)
    if r.returncode == 3:
        die("AWS SSO expired — run `aws sso login --profile staging` (user approves in browser), then retry")
    if r.returncode != 0:
        raise RuntimeError((r.stderr.strip().splitlines() or [f"aws exit {r.returncode}"])[-1])
    return json.loads(r.stdout or "{}")


def os_q(env: str, *args: str) -> dict:
    r = subprocess.run([sys.executable, str(OS_QUERY), args[0], "--env", env, *args[1:]],
                       capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        raise RuntimeError((r.stderr.strip().splitlines() or [f"os_query exit {r.returncode}"])[-1])
    return json.loads(r.stdout or "{}")


def to_dt(v) -> datetime | None:
    if not v:
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, timezone.utc)
    return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(timezone.utc)


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sgt(t: datetime | None) -> str:
    return t.astimezone(SGT).strftime("%m-%d %H:%M") if t else "-"


def parse_dur(s: str) -> timedelta:
    m = re.fullmatch(r"(\d+)([mhd])", s.strip())
    if not m:
        die(f"bad duration '{s}' (use 30m, 3h, 1d)")
    unit = {"m": "minutes", "h": "hours", "d": "days"}[m[2]]
    return timedelta(**{unit: int(m[1])})


def resolve_apps(names: list[str], prefix: str, services: list[str]) -> list[tuple[str, str]]:
    """-> [(input name, short name)] where f'{prefix}-{short}' is an ECS service."""
    out = []
    for raw in names:
        short = re.sub(r"^molb-", "", raw.strip())
        short = ALIASES.get(short, short)
        short = re.sub(rf"^{prefix}-", "", short)
        if f"{prefix}-{short}" not in services:
            near = difflib.get_close_matches(f"{prefix}-{short}", services, n=3, cutoff=0.5)
            die(f"no ECS service '{prefix}-{short}' for '{raw}'. Close: {', '.join(near) or 'none'}")
        out.append((raw, short))
    return out


def count(env: str, app: str, since: datetime, until: datetime, q: str | None = None,
          level: str | None = None) -> int:
    args = ["count", "--app", app, "--from", iso(since), "--to", iso(until)]
    if q:
        args += ["--q", q]
    if level:
        args += ["--level", level]
    return int(os_q(env, *args).get("count", 0))


def streams(env: str, prefix: str, app: str, t0: datetime, now: datetime) -> tuple[int, int]:
    """-> (task log streams active in the 30 min before T0, streams whose first line is after T0)."""
    body = {"size": 0, "query": {"range": {"@timestamp": {"gte": iso(t0 - timedelta(minutes=30)), "lte": iso(now)}}},
            "aggs": {"s": {"terms": {"field": "@log_stream.keyword", "size": 200},
                           "aggs": {"first": {"min": {"field": "@timestamp"}}}}}}
    r = os_q(env, "raw", "--path", f"/{prefix}-{app}*/_search", "--body", json.dumps(body))
    firsts = [to_dt(b["first"]["value"] / 1000) for b in r.get("aggregations", {}).get("s", {}).get("buckets", [])]
    return sum(f < t0 for f in firsts), sum(f >= t0 for f in firsts)


def level_field(env: str, app: str, since: datetime, until: datetime) -> str | None:
    """Apps log the level as `log_level` or `level` (licence-service); raw nginx apps have neither."""
    for f in LEVEL_FIELDS:
        if count(env, app, since, until, q=f"_exists_:{f}") > 0:
            return f
    return None


def alb_sum(aws_env: str, metric: str, tg: str, lb: str, since: datetime, until: datetime) -> float:
    if until - since < timedelta(minutes=1):
        return 0.0
    r = aws(aws_env, "cloudwatch", "get-metric-statistics", "--namespace", "AWS/ApplicationELB",
            "--metric-name", metric, "--dimensions", f"Name=TargetGroup,Value={tg}",
            f"Name=LoadBalancer,Value={lb}", "--start-time", iso(since), "--end-time", iso(until),
            "--period", "60", "--statistics", "Sum")
    return sum(p.get("Sum", 0) for p in r.get("Datapoints", []))


def check_app(a, aws_env: str, prefix: str, cluster: str, short: str, svc: dict, now: datetime) -> dict:
    res = {"app": short, "service": svc["serviceName"], "checks": [], "verdict": "PASS"}
    rank = {"PASS": 0, "PENDING": 1, "WARN": 2, "FAIL": 3}

    def add(name: str, status: str, detail: str):
        res["checks"].append({"check": name, "status": status, "detail": detail})
        if rank[status] > rank[res["verdict"]]:
            res["verdict"] = status

    deps = svc.get("deployments", [])
    primary = next((d for d in deps if d.get("status") == "PRIMARY"), deps[0] if deps else {})
    t0 = to_dt(a.deploy_at) if a.deploy_at else to_dt(primary.get("createdAt"))
    rollout = primary.get("rolloutState", "?")
    t1 = to_dt(primary.get("updatedAt")) if rollout == "COMPLETED" else now
    t1 = max(t1 or t0, t0)
    res.update(deployed_at=sgt(t0), settled_at=sgt(t1) if rollout == "COMPLETED" else "-",
               task_def=primary.get("taskDefinition", "").rsplit("/", 1)[-1])

    # ecs
    d, r, p = svc.get("desiredCount", 0), svc.get("runningCount", 0), svc.get("pendingCount", 0)
    failed = primary.get("failedTasks", 0)
    detail = f"desired {d} · running {r} · pending {p} · rollout {rollout} · deployments {len(deps)} · failedTasks {failed}"
    if rollout == "FAILED" or r == 0:
        add("ecs", "FAIL", detail)
    elif rollout == "IN_PROGRESS" or len(deps) > 1 or p:
        add("ecs", "PENDING", detail)
    elif r < d or failed:
        add("ecs", "WARN" if r >= 1 else "FAIL", detail)
    else:
        add("ecs", "PASS", detail)

    # image
    td = aws(aws_env, "ecs", "describe-task-definition", "--task-definition", primary.get("taskDefinition", ""))
    images = [c.get("image", "") for c in td.get("taskDefinition", {}).get("containerDefinitions", [])]
    res["images"] = images
    if a.expect:
        ok = any(a.expect in i for i in images)
        add("image", "PASS" if ok else "FAIL", f"expect '{a.expect}' in {', '.join(images)}")
    else:
        add("image", "PASS", ", ".join(i.rsplit("/", 1)[-1] for i in images))

    # crash-loop: stopped tasks that started after T0
    arns = aws(aws_env, "ecs", "list-tasks", "--cluster", cluster, "--service-name", svc["serviceName"],
               "--desired-status", "STOPPED").get("taskArns", [])
    crashed = []
    for i in range(0, len(arns), 100):
        for t in aws(aws_env, "ecs", "describe-tasks", "--cluster", cluster,
                     "--tasks", *arns[i:i + 100]).get("tasks", []):
            st = to_dt(t.get("startedAt") or t.get("createdAt"))
            if st and st >= t0:
                crashed.append(f"{t['taskArn'].rsplit('/', 1)[-1][:8]}: {t.get('stopCode', '')} {t.get('stoppedReason', '')[:80]}")
    add("crash", "FAIL" if crashed else "PASS",
        "; ".join(crashed) if crashed else f"0 new tasks stopped ({len(arns)} stopped tasks retained, all pre-deploy)")

    # targets + ALB 5xx
    tgs = [lb["targetGroupArn"] for lb in svc.get("loadBalancers", []) if lb.get("targetGroupArn")]
    if not tgs:
        add("targets", "PASS", "no load balancer (worker/job) — skipped")
    base_from = t0 - a.baseline
    for tg_arn in tgs:
        th = aws(aws_env, "elbv2", "describe-target-health", "--target-group-arn", tg_arn)
        states = [x["TargetHealth"]["State"] for x in th.get("TargetHealthDescriptions", [])]
        healthy = states.count("healthy")
        status = "PASS" if healthy and healthy == len(states) and healthy >= d else (
            "FAIL" if not healthy else "WARN")
        add("targets", status, f"{healthy}/{len(states)} healthy ({', '.join(sorted(set(states))) or 'none'})")
        tg_desc = aws(aws_env, "elbv2", "describe-target-groups", "--target-group-arns", tg_arn)
        lb_arns = tg_desc.get("TargetGroups", [{}])[0].get("LoadBalancerArns", [])
        if not lb_arns:
            continue
        tg_dim = tg_arn.split(":", 5)[-1]
        lb_dim = lb_arns[0].split(":loadbalancer/", 1)[-1]
        b5 = alb_sum(aws_env, "HTTPCode_Target_5XX_Count", tg_dim, lb_dim, base_from, t0)
        a5 = alb_sum(aws_env, "HTTPCode_Target_5XX_Count", tg_dim, lb_dim, t1, now)
        breq = alb_sum(aws_env, "RequestCount", tg_dim, lb_dim, base_from, t0)
        areq = alb_sum(aws_env, "RequestCount", tg_dim, lb_dim, t1, now)
        brate, arate = (b5 / breq if breq else 0), (a5 / areq if areq else 0)
        status = "WARN" if a5 and arate > max(2 * brate, 0.01) else "PASS"
        add("5xx", status, f"before {int(b5)}/{int(breq)} req ({brate:.2%}) · after {int(a5)}/{int(areq)} req ({arate:.2%})")

    # logs
    after_min = (now - t1).total_seconds() / 60
    try:
        old_n, new_n = streams(a.env, prefix, short, t0, now)
        status = "WARN" if old_n > d else "PASS"
        add("tasks", status, f"{old_n} tasks logging before deploy → {new_n} new tasks logging · desired {d}"
            f"{' (capacity dropped — check autoscaling / desired count)' if status == 'WARN' else ''}")
        lf = level_field(a.env, short, t0, now)
        if lf:
            started = count(a.env, short, t0, now, q=STARTUP_Q)
            add("startup", "PASS" if started >= r and r else "WARN",
                f"{started} 'Started … seconds' lines since deploy vs {r} running")
            be = count(a.env, short, base_from, t0, q=f"{lf}:ERROR")
            ae = count(a.env, short, t1, now, q=f"{lf}:ERROR")
            bh = be / (a.baseline.total_seconds() / 3600)
            ah = ae / max(after_min / 60, 1 / 60)
            worse = ah > ERROR_RATE_FACTOR * bh and ah >= ERROR_RATE_MIN
            add("errors", "WARN" if worse else "PASS",
                f"before {be} ({bh:.1f}/h) · after {ae} ({ah:.1f}/h)")
        else:
            add("startup", "PASS", "raw logs (no log_level) — covered by targets/5xx")
    except RuntimeError as e:
        add("logs", "WARN", f"OpenSearch unavailable: {e}")
    if after_min < SHORT_WINDOW_MIN and rollout == "COMPLETED":
        res["note"] = f"after-window only {after_min:.0f} min — re-run later for confidence"
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env", default="prod", help="prod | stg | qa | dev (default prod)")
    ap.add_argument("--apps", required=True, help="comma-separated, e.g. molb-licence-service,ap-web")
    ap.add_argument("--expect", help="substring every app's image must contain (tag / commit sha)")
    ap.add_argument("--deploy-at", help="override T0 (ISO UTC); default = latest ECS deployment createdAt")
    ap.add_argument("--baseline", default="3h", help="window before T0 for error/5xx baseline (default 3h)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.env.lower() not in ENVS:
        die(f"unknown env '{a.env}' (prod | stg | qa | dev)")
    aws_env, prefix = ENVS[a.env.lower()]
    a.env = {"production": "prod", "staging": "stg"}.get(a.env.lower(), a.env.lower())
    a.baseline = parse_dur(a.baseline)
    for s in (AWS_RO, OS_QUERY):
        if not s.exists():
            die(f"missing dependency {s} (aws-access / opensearch-logs skill)")

    cluster = f"{prefix}-ecs"
    try:
        services = [s.rsplit("/", 1)[-1] for s in
                    aws(aws_env, "ecs", "list-services", "--cluster", cluster).get("serviceArns", [])]
    except RuntimeError as e:
        die(f"cannot list ECS services in {cluster}: {e}")
    apps = resolve_apps([x for x in a.apps.split(",") if x.strip()], prefix, services)
    now = datetime.now(timezone.utc)
    descs = {}
    names = [f"{prefix}-{s}" for _, s in apps]
    for i in range(0, len(names), 10):
        for s in aws(aws_env, "ecs", "describe-services", "--cluster", cluster,
                     "--services", *names[i:i + 10]).get("services", []):
            descs[s["serviceName"]] = s

    results = []
    for raw, short in apps:
        try:
            results.append(check_app(a, aws_env, prefix, cluster, short, descs[f"{prefix}-{short}"], now))
        except RuntimeError as e:
            results.append({"app": short, "service": f"{prefix}-{short}", "verdict": "FAIL",
                            "checks": [{"check": "run", "status": "FAIL", "detail": f"check error: {e}"}]})

    overall = max((r["verdict"] for r in results), key=["PASS", "PENDING", "WARN", "FAIL"].index)
    if a.json:
        print(json.dumps({"env": a.env, "checked_at_sgt": sgt(now), "overall": overall, "apps": results}, indent=2))
        return
    print(f"# Sanity check · {a.env} · {now.astimezone(SGT):%Y-%m-%d %H:%M} SGT · overall **{overall}**\n")
    print("| App | Verdict | Task def | Deployed (SGT) | Settled (SGT) |\n|---|---|---|---|---|")
    for r in results:
        print(f"| {r['service']} | {r['verdict']} | {r.get('task_def', '-')} | {r.get('deployed_at', '-')} | {r.get('settled_at', '-')} |")
    for r in results:
        print(f"\n## {r['service']} — {r['verdict']}\n\n| Check | Status | Detail |\n|---|---|---|")
        for c in r["checks"]:
            print(f"| {c['check']} | {c['status']} | {c['detail']} |")
        if r.get("note"):
            print(f"\nNote: {r['note']}")


if __name__ == "__main__":
    main()
