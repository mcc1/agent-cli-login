"""Unit tests for agent-cli-login: fake dirs, fake CLIs and a fake shell rc, never real accounts."""
import base64
import contextlib
import datetime as dt
import importlib.machinery
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
BIN = Path(__file__).resolve().parents[1] / "bin" / "agent-cli-login"
FIXED = dt.datetime(2026, 12, 14, 0, 0, tzinfo=dt.timezone.utc)


def ms(d):
    return int(d.timestamp() * 1000)


def jwt(claims):
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"h.{body}.s"


class AgentCliLoginTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state = self.root / "state"
        self.fakebin = self.root / "fake-cli"
        self.fakebin.write_text('#!/bin/sh\necho "$@" >> "$0.log"\nexit 0\n')
        self.fakebin.chmod(0o755)
        self.rc = self.root / "rc"
        self.rc.write_text("# my rc\n")
        self.env = mock.patch.dict(os.environ, {"AGENT_CLI_LOGIN_HOME": str(self.state)})
        self.env.start()
        loader = importlib.machinery.SourceFileLoader("agent_cli_login", str(BIN))
        spec = importlib.util.spec_from_loader("agent_cli_login", loader)
        self.m = importlib.util.module_from_spec(spec)
        loader.exec_module(self.m)
        self.m.NOW = FIXED

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                rc = self.m.main(list(argv))
            except SystemExit as exc:
                rc = exc.code
        return rc, out.getvalue()

    def add(self, name, kind, sub=None, *extra):
        d = self.root / (sub or name)
        rc, out = self.run_cli("add", name, "--kind", kind, "--dir", str(d),
                               "--rc", str(self.rc), *extra)
        self.assertEqual(rc, 0, out)
        accounts = json.loads((self.state / "accounts.json").read_text())
        accounts[name]["bin"] = str(self.fakebin)
        (self.state / "accounts.json").write_text(json.dumps(accounts))
        return d

    def claude_cred(self, d, days, plan="max", account="acc-1", refresh="r" * 10, ended=None):
        oauth = {"accessToken": "a", "refreshToken": refresh,
                 "refreshTokenExpiresAt": ms(FIXED + dt.timedelta(days=days)),
                 "subscriptionType": plan, "accountUuid": account, "organizationUuid": "org"}
        if ended:
            oauth["loginEnded"] = ended
        (d / ".credentials.json").write_text(json.dumps({"claudeAiOauth": oauth}))

    def codex_auth(self, d, email):
        claims = {"email": email, "https://api.openai.com/auth": {
            "chatgpt_plan_type": "pro", "chatgpt_account_id": "acct"}}
        (d / "auth.json").write_text(json.dumps({
            "auth_mode": "chatgpt", "last_refresh": "2026-12-09T08:54:20Z",
            "tokens": {"id_token": jwt(claims), "refresh_token": "rt", "access_token": "at"}}))

    # --- accounts and aliases ---

    def test_defaults_without_accounts_file(self):
        self.assertEqual(sorted(self.m.load_accounts()), ["claude", "codex"])
        self.assertEqual(self.m.alias_lines(self.m.load_accounts())[2:], [])

    def test_add_writes_alias_and_hooks_rc_once(self):
        d = self.add("work", "claude", None, "--command", "claude-work", "--label", "company")
        self.assertEqual(stat.S_IMODE(d.stat().st_mode), 0o700)
        aliases = (self.state / "aliases.sh").read_text()
        self.assertIn(f"alias claude-work='CLAUDE_CONFIG_DIR={d} claude'", aliases)
        self.add("me2", "codex")
        rc_text = self.rc.read_text()
        self.assertEqual(rc_text.count(self.m.RC_MARK), 1)
        self.assertTrue(rc_text.startswith("# my rc\n"))
        self.assertEqual(len(list((self.state / "backups" / "rc").glob("*"))), 1)
        out = subprocess.run(["bash", "-c", f". {self.state / 'aliases.sh'}; alias"],
                             capture_output=True, text=True).stdout
        self.assertIn("claude-work=", out)
        self.assertIn("me2=", out)

    def test_add_refuses_clashes(self):
        self.add("a", "codex", "dir-a", "--command", "cx")
        self.assertIn("already used", self.run_cli(
            "add", "b", "--kind", "codex", "--dir", str(self.root / "dir-b"),
            "--command", "cx", "--no-rc")[1])
        self.assertIn("already the dir", self.run_cli(
            "add", "c", "--kind", "codex", "--dir", str(self.root / "dir-a"), "--no-rc")[1])
        self.assertIn("exists", self.run_cli("add", "a", "--kind", "codex", "--no-rc")[1])
        self.assertIn("letters", self.run_cli(
            "add", "bad;name", "--kind", "codex", "--no-rc")[1])

    def test_alias_shadowing_plain_cli_is_noted(self):
        d = self.root / "personal"
        argv = ("add", "personal", "--kind", "codex", "--dir", str(d), "--command", "codex",
                "--no-rc")
        rc, out = self.run_cli(*argv)
        self.assertEqual(rc, 1)  # the default-dir codex account still owns `codex`
        self.assertIn("already used by account codex", out)
        rc, out = self.run_cli("add", "codex", "--kind", "codex", "--update",
                               "--command", "codex-team", "--no-rc")
        self.assertEqual(rc, 0, out)
        rc, out = self.run_cli(*argv)
        self.assertEqual(rc, 0, out)
        self.assertIn("hides the plain codex", out)
        aliases = (self.state / "aliases.sh").read_text()
        self.assertIn("alias codex-team='env -u CODEX_HOME codex'", aliases)
        self.assertIn(f"alias codex='CODEX_HOME={d} codex'", aliases)

    def test_remove_keeps_dir_and_drops_alias(self):
        d = self.add("tmpacct", "claude")
        rc, out = self.run_cli("remove", "tmpacct")
        self.assertEqual(rc, 0)
        self.assertTrue(d.is_dir())
        self.assertNotIn("tmpacct", (self.state / "aliases.sh").read_text())

    def test_account_env_default_and_custom(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/x", "CODEX_HOME": "/y",
                                          "CLAUDE_CODE_OAUTH_TOKEN": "leak"}):
            env = self.m.account_env({"kind": "claude"})
            self.assertNotIn("CLAUDE_CONFIG_DIR", env)
            self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", env)
            env = self.m.account_env({"kind": "codex", "dir": str(self.root / "z")})
            self.assertEqual(env["CODEX_HOME"], str(self.root / "z"))

    # --- status / check ---

    def test_status_days_left_and_no_secrets(self):
        d1 = self.add("c1", "claude")
        d2 = self.add("x1", "codex")
        self.claude_cred(d1, 26.5)
        self.codex_auth(d2, "someone@example.com")
        rc, out = self.run_cli("status", "c1", "x1")
        self.assertEqual(rc, 0)
        self.assertIn("26.5", out)
        self.assertNotIn("someone@example.com", out)
        self.assertNotIn("rrrrrrrrrr", out)

    def test_hard_end_passed_is_logged_out(self):
        d = self.add("t", "claude")
        self.claude_cred(d, -2.9, plan="team", refresh="", ended="time_limit")
        st = self.m.read_state("t", self.m.load_accounts()["t"])
        self.assertFalse(st["logged_in"])
        self.assertIn("time_limit", st["note"])

    def test_check_exit_codes(self):
        d = self.add("c1", "claude")
        self.claude_cred(d, 20)
        self.assertEqual(self.run_cli("check", "c1")[0], 0)
        self.claude_cred(d, 1)
        self.assertEqual(self.run_cli("check", "c1", "--warn-days", "3")[0], 2)
        self.claude_cred(d, -1)
        self.assertEqual(self.run_cli("check", "c1")[0], 1)

    def test_same_account_and_plan_warnings(self):
        d1 = self.add("p", "claude", None, "--expect-plan", "max")
        d2 = self.add("w", "claude", None, "--expect-plan", "team")
        self.claude_cred(d1, 20, account="same")
        self.claude_cred(d2, 20, plan="max", account="same")
        out = self.run_cli("status", "p", "w")[1]
        self.assertIn("same account", out)
        self.assertIn("expected 'team'", out)

    def test_codex_same_email_warns(self):
        self.codex_auth(self.add("x1", "codex"), "a@example.com")
        self.codex_auth(self.add("x2", "codex"), "a@example.com")
        self.assertIn("same account", self.run_cli("status", "x1", "x2")[1])

    # --- logout / restore / login guards ---

    def test_logout_backs_up_then_restore(self):
        d = self.add("c1", "claude")
        self.claude_cred(d, 20, account="before")
        self.assertEqual(self.run_cli("logout", "c1")[0], 0)
        backups = list((self.state / "backups" / "c1").glob("*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o600)
        self.assertIn("auth logout", Path(f"{self.fakebin}.log").read_text())
        self.claude_cred(d, 30, account="wrong")
        self.run_cli("restore", "c1")
        st = self.m.read_state("c1", self.m.load_accounts()["c1"])
        self.assertEqual(st["identity"], self.m.short_hash("before"))

    def test_codex_logout_uses_codex_command(self):
        d = self.add("x1", "codex")
        self.codex_auth(d, "a@example.com")
        self.run_cli("logout", "x1")
        self.assertIn("logout", Path(f"{self.fakebin}.log").read_text())
        self.assertTrue(list((self.state / "backups" / "x1").glob("*auth.json")))

    def test_login_and_token_refuse_without_tty(self):
        self.add("x1", "codex")
        self.add("c1", "claude")
        with mock.patch("sys.stdin", io.StringIO("")):
            for argv in (("login", "x1"), ("relogin", "c1"), ("token", "c1"),
                         ("token", "x1", "--access-token")):
                rc, out = self.run_cli(*argv)
                self.assertEqual(rc, 1, argv)
                self.assertIn("terminal", out)

    def test_token_option_checks(self):
        self.add("x1", "codex")
        self.add("c1", "claude")
        self.assertIn("--access-token or --api-key", self.run_cli("token", "x1")[1])
        self.assertIn("for codex accounts", self.run_cli("token", "c1", "--api-key")[1])


if __name__ == "__main__":
    unittest.main()
