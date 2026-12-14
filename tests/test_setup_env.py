"""setup_env.sh — ~/.zshenv editing is lossless, shell-correct and never prints secrets (offline, temp files only)."""
import importlib.util
import os
import pty
import re
import select
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "setup_env.sh"
PG_QUERY = ROOT / ".github" / "skills" / "postgres-query" / "scripts" / "pg_query.py"
SECRET = "sentinel-secret-value-do-not-print"
BLOCK_BEGIN = "# >>> code-agent-sop integrations (managed by setup_env.sh) >>>"
BLOCK_END = "# <<< code-agent-sop integrations <<<"
BASH = "/bin/bash"  # macOS stock bash 3.2 — the oldest shell the script must support


def sh_value(path: Path, name: str) -> str:
    """What a real POSIX shell sees after sourcing the file (clean env; never reads the user's ~/.zshenv)."""
    return subprocess.run(["env", "-i", "/bin/sh", "-c", f'. "{path}"; printf %s "${name}"'],
                          capture_output=True, text=True, check=True).stdout


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / ".zshenv"

    def tearDown(self):
        self.tmp.cleanup()

    def run_sh(self, *args, stdin: str = ""):
        return subprocess.run([BASH, str(SCRIPT), "--file", str(self.path), *args], input=stdin,
                              capture_output=True, text=True)

    def set(self, name: str, value: str):
        r = self.run_sh("--set", name, stdin=value)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def status(self) -> str:
        r = self.run_sh("--status")
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout


class Syntax(unittest.TestCase):
    def test_bash_syntax(self):
        subprocess.run([BASH, "-n", str(SCRIPT)], check=True)
        self.assertTrue(os.access(SCRIPT, os.X_OK), "setup_env.sh must be executable")


class Writing(Base):
    def test_set_round_trips_through_shell(self):
        for value in ["s3cr'et$HOME`x`\"\\", "p@ss!*", "a'b'c"]:
            with self.subTest(value=value):
                r = self.set("JIRA_TOKEN", value)
                self.assertNotIn(value, r.stdout + r.stderr)
                self.assertEqual(sh_value(self.path, "JIRA_TOKEN"), value)

    def test_replaces_effective_definition_in_place_and_keeps_other_lines(self):
        self.path.write_text("# mine\nexport PATH=/x:$PATH\nexport FIGMA_TOKEN=old\nalias ll='ls -l'\n"
                             "export FIGMA_TOKEN=old2\n")
        self.set("FIGMA_TOKEN", "new")
        self.assertEqual(self.path.read_text().splitlines(),
                         ["# mine", "export PATH=/x:$PATH", "export FIGMA_TOKEN=old", "alias ll='ls -l'",
                          "export FIGMA_TOKEN='new'"])

    def test_new_vars_go_into_single_managed_block(self):
        self.path.write_text("export X=1\n")
        self.set("GITLAB_TOKEN", "1")
        self.set("FIGMA_TOKEN", "2")
        self.assertEqual(self.path.read_text().splitlines(),
                         ["export X=1", "", BLOCK_BEGIN, "export GITLAB_TOKEN='1'", "export FIGMA_TOKEN='2'", BLOCK_END])

    def test_creates_missing_file(self):
        self.set("SLACK_TOKEN", "t")
        self.assertEqual(sh_value(self.path, "SLACK_TOKEN"), "t")
        self.assertEqual(list(self.path.parent.glob(".zshenv.bak-*")), [])

    def test_unset_removes_every_definition(self):
        self.path.write_text("export FIGMA_TOKEN=1\nexport K=keep\nFIGMA_TOKEN=2\n")
        r = self.run_sh("--unset", "FIGMA_TOKEN")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.path.read_text(), "export K=keep\n")

    def test_permissions_and_backup(self):
        self.path.write_text("export X=1\n")
        os.chmod(self.path, 0o644)
        self.set("GITLAB_TOKEN", "1")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        backups = list(self.path.parent.glob(".zshenv.bak-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), "export X=1\n")
        self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o600)

    def test_writes_through_symlink(self):
        real = Path(self.tmp.name) / "dotfiles-zshenv"
        real.write_text("export X=1\n")
        self.path.symlink_to(real)
        self.set("GITLAB_TOKEN", "1")
        self.assertTrue(self.path.is_symlink())
        self.assertIn("export GITLAB_TOKEN='1'", real.read_text())

    def test_compound_lines_are_never_rewritten(self):
        original = ['export JIRA_TOKEN="old"; export KEEP=1', "export FIGMA_TOKEN=a GITHUB_TOKEN=b"]
        self.path.write_text("\n".join(original) + "\n")
        self.set("JIRA_TOKEN", "new")
        self.set("GITHUB_TOKEN", "n2")
        self.assertEqual(self.run_sh("--unset", "FIGMA_TOKEN").returncode, 0)
        lines = self.path.read_text().splitlines()
        for line in original:
            self.assertIn(line, lines, "a line holding other statements was modified")
        for name, want in {"KEEP": "1", "JIRA_TOKEN": "new", "GITHUB_TOKEN": "n2", "FIGMA_TOKEN": ""}.items():
            with self.subTest(var=name):
                self.assertEqual(sh_value(self.path, name), want)
        out = self.status()
        self.assertRegex(out, r"[✓+] GitHub\s+1/1")
        self.assertRegex(out, r"[○-] Figma\s+0/1")

    def test_set_after_unset_wins(self):
        self.path.write_text("export FIGMA_TOKEN=a GITHUB_TOKEN=b\n")
        self.run_sh("--unset", "FIGMA_TOKEN")
        self.set("FIGMA_TOKEN", "back")
        self.assertEqual(sh_value(self.path, "FIGMA_TOKEN"), "back")
        self.assertEqual(sh_value(self.path, "GITHUB_TOKEN"), "b")

    def test_symlink_loop_refused(self):
        a, b = Path(self.tmp.name) / "a", Path(self.tmp.name) / "b"
        a.symlink_to(b)
        b.symlink_to(a)
        r = subprocess.run([BASH, str(SCRIPT), "--file", str(a), "--status"], capture_output=True, text=True,
                           timeout=10)
        self.assertEqual(r.returncode, 1)
        self.assertIn("symbolic links", r.stderr)

    def test_default_used_for_empty_port(self):
        self.set("DB_LICENCE_DEV_PORT", "")
        self.assertEqual(sh_value(self.path, "DB_LICENCE_DEV_PORT"), "5432")


class Validation(Base):
    def refused(self, name, value):
        r = self.run_sh("--set", name, stdin=value)
        self.assertEqual(r.returncode, 1, f"{name}={value!r} should be refused")
        self.assertFalse(self.path.exists(), "nothing may be written on invalid input")

    def test_rules(self):
        self.refused("JIRA_BASE_URL", "acme.atlassian.net")
        self.refused("JIRA_EMAIL", "nope")
        self.refused("DB_LICENCE_DEV_PORT", "70000")
        self.refused("JIRA_TOKEN", "has space")
        self.refused("JIRA_TOKEN", "")
        self.refused("NOT_A_KNOWN_VAR", "x")

    def test_url_normalised(self):
        self.set("JIRA_BASE_URL", " https://acme.atlassian.net/ ")
        self.assertEqual(sh_value(self.path, "JIRA_BASE_URL"), "https://acme.atlassian.net")


class Status(Base):
    def test_parses_without_executing(self):
        marker = Path(self.tmp.name) / "executed"
        self.path.write_text(f'touch "{marker}"\nexport JIRA_EMAIL="a@b.co"\nexport JIRA_BASE_URL=\'https://x.y\'\n'
                             "export JIRA_TOKEN=t # c\nexport FIGMA_TOKEN=gone\nunset FIGMA_TOKEN\n"
                             "# export GITLAB_TOKEN=commented\nexport GITHUB_TOKEN=\"\"\n")
        out = self.status()
        self.assertFalse(marker.exists(), "--status must never source the file")
        self.assertRegex(out, r"✓ Jira / Confluence\s+3/3|\+ Jira / Confluence\s+3/3")
        for title in ("Figma", "GitLab", "GitHub"):
            self.assertRegex(out, rf"[○-] {title}\s+0/1")

    def test_detects_command_substitution_and_warns_on_source(self):
        self.path.write_text("export GITLAB_TOKEN=$(security find-generic-password -w -s gl)\nsource ~/.secrets\n"
                             "[[ -n $X ]] && export SLACK_TOKEN=s\n")
        out = self.status()
        self.assertRegex(out, r"[✓+] GitLab\s+1/1")
        self.assertRegex(out, r"[○-] Slack\s+0/1", "conditional assignments must not count as set")
        self.assertIn("sources other files", out)

    def test_status_never_contains_secret(self):
        self.path.write_text(f"export JIRA_TOKEN={SECRET}\nexport DB_LICENCE_DEV_PASSWORD={SECRET}\n")
        out = self.status()
        self.assertNotIn(SECRET, out)
        self.assertIn("JIRA_TOKEN", out)

    def test_cft_set_hides_secret_and_ids_are_optional(self):
        self.set("CFT_STG_TENANT_ID", "tenant")
        self.set("CFT_STG_CLIENT_ID", "client")
        r = self.set("CFT_STG_CLIENT_SECRET", f"{SECRET}~.x")
        self.assertNotIn(SECRET, r.stdout + r.stderr)
        self.assertEqual(sh_value(self.path, "CFT_STG_CLIENT_SECRET"), f"{SECRET}~.x")
        out = self.status()
        self.assertNotIn(SECRET, out)
        self.assertRegex(out, r"CFT Admin API \(staging\)\s+3/3")  # test IDs optional: required set is complete
        self.assertIn("CFT_STG_WORKFLOW_ID (optional)", out)
        self.assertIn("CFT_STG_APPLICATION_ID (optional)", out)

    def test_interactive_refuses_without_tty(self):
        r = subprocess.run([BASH, str(SCRIPT), "--file", str(self.path)], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertFalse(self.path.exists())


class PostgresCatalog(unittest.TestCase):
    def test_matches_pg_query(self):
        spec = importlib.util.spec_from_file_location("pg_query", PG_QUERY)
        pg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pg)
        src = SCRIPT.read_text()
        dbs = re.search(r"^PG_DBS=\((.*)\)$", src, re.M).group(1).split()
        names = re.search(r"^PG_NAMES=\((.*)\)$", src, re.M).group(1).split()
        envs = re.search(r"^PG_ENVS=\((.*)\)$", src, re.M).group(1).split()
        self.assertEqual(dbs, list(pg.DBS))
        self.assertEqual(names, [a[0] for a in pg.DBS.values()])
        self.assertEqual(envs, list(dict.fromkeys(pg.ENVS.values())))
        fields = re.findall(r'add_var "\$gid" "\$\{p\}_([A-Z]+)" (\w+) (\d)', src)
        self.assertEqual([f for f, _, _ in fields], list(pg.FIELDS))
        self.assertEqual({f for f, _, req in fields if req == "1"}, set(pg.REQUIRED))
        self.assertEqual(dict((f, k) for f, k, _ in fields)["PASSWORD"], "secret")


class InteractiveMenu(Base):
    """Drives the real menu through a pseudo-terminal (both CSI and SS3 arrow encodings)."""

    def drive(self, keys):
        pid, fd = pty.fork()
        if pid == 0:
            os.environ.update(TERM="xterm-256color", LANG="en_US.UTF-8")
            os.execv(BASH, [BASH, str(SCRIPT), "--file", str(self.path)])
        out = b""

        def read(t):
            nonlocal out
            end = time.time() + t
            while time.time() < end:
                if select.select([fd], [], [], 0.05)[0]:
                    try:
                        out += os.read(fd, 65536)
                    except OSError:
                        return

        read(0.5)
        for k, wait in keys:
            os.write(fd, k.encode())
            read(wait)
        os.waitpid(pid, 0)
        os.close(fd)
        return out.decode(errors="replace")

    def test_walkthrough(self):
        self.path.write_text('export JIRA_EMAIL="me@x.com"\nexport FIGMA_TOKEN=old\n')
        k = lambda s, w=0.3: (s, w)  # noqa: E731
        out = self.drive([
            k("\r"), k("https://acme.atlassian.net/\r"), k(f"{SECRET}\r"),  # Jira opens → prompts the missing
            k("\x1b", 1.3),                                                   # back to main menu
            k("\x1b[B"), k("\x1bOB"), k("\x1b[B"), k("\r"),                   # Figma (already set) → list
            k("d"), k("y"),                                                   # unset FIGMA_TOKEN
            k("q", 1.0),
        ])
        self.assertNotIn(SECRET, out)
        self.assertIn("Saved", out)
        self.assertEqual(sh_value(self.path, "JIRA_BASE_URL"), "https://acme.atlassian.net")
        self.assertEqual(sh_value(self.path, "JIRA_TOKEN"), SECRET)
        self.assertEqual(sh_value(self.path, "FIGMA_TOKEN"), "")


if __name__ == "__main__":
    unittest.main()
