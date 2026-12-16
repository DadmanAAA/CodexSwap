import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import codex_swap as swap


def auth(user, workspace="shared"):
    payload = base64.urlsafe_b64encode(json.dumps({"sub": user}).encode()).decode()
    return {"auth_mode": "chatgpt", "tokens": {
        "id_token": f"x.{payload}.y", "access_token": "dummy-access",
        "refresh_token": "dummy-refresh", "account_id": workspace}}


class SwapTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "live"
        self.home.mkdir()
        self.live = self.home / "auth.json"
        self.live.write_text(json.dumps(auth("A")))
        fake = self.root / "codex"
        fake.write_text("""#!/usr/bin/env python3
import os, sys
from pathlib import Path
home = Path(os.environ["CODEX_HOME"])
if sys.argv[1] == "login":
    assert Path.cwd() == home and home != Path.home() / "live"
    assert not (home / "auth.json").exists()
    (home / "auth.json").write_text(os.environ["FIXTURE"])
    if os.environ.get("CANCEL"):
        sys.exit(1)
    if os.environ.get("DEVICE"):
        assert "--device-auth" in sys.argv
else:
    assert sys.argv[1:] == ["--no-daemon", "resume", "--last"]
    assert home == Path.home() / "live"
    (home / "resumed").write_text(str(Path.cwd()))
""")
        fake.chmod(0o700)
        env = patch.dict(os.environ, HOME=str(self.root), CODEX_HOME=str(self.home),
                         PATH=f"{self.root}:/usr/bin:/bin")
        env.start()
        self.addCleanup(env.stop)
        self.cli("save", "main")

    def cli(self, *args, fail=False, user="B", **env):
        result = subprocess.run(
            [sys.executable, "-Es", swap.__file__, *args], input="д\n", text=True,
            cwd=self.root, capture_output=True,
            env=dict(os.environ, FIXTURE=json.dumps(auth(user)), **env))
        output = result.stdout + result.stderr
        self.assertNotIn("dummy-", output)
        self.assertNotIn("Traceback", output)
        self.assertEqual(result.returncode, int(fail), output)
        return output

    def test_six_profiles_rotation_and_resume(self):
        files = ["history.jsonl", "sessions/chat", "memories_1.sqlite",
                 "thread_history_1.sqlite", "session_index.jsonl", "skills/example"]
        for file in files:
            path = self.home / file
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"untouched")
        for user in "BCDEF":
            self.cli("add", user, user=user)
        self.assertEqual(self.cli("names").split(), ["main", *"BCDEF"])
        rotated = auth("A")
        rotated["tokens"]["refresh_token"] = "rotated"
        self.live.write_text(json.dumps(rotated))
        self.cli("6")
        self.assertEqual(json.loads(self.live.read_bytes()), auth("F"))
        self.cli("next", "-r")
        self.assertEqual((self.home / "resumed").read_text(), str(self.root))
        self.assertEqual(json.loads(self.live.read_bytes()), rotated)
        self.cli("back")
        self.assertEqual(swap.Switcher().active, "F")
        self.cli("use", "C")
        self.assertEqual(swap.Switcher().active, "C")
        for file in files:
            self.assertEqual((self.home / file).read_bytes(), b"untouched")
        s = swap.Switcher()
        for path in (self.live, s.db):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(s.vault.stat().st_mode & 0o777, 0o700)

    def test_cancel_duplicate_and_remove(self):
        before = self.live.read_bytes()
        self.cli("add", "B", fail=True, CANCEL="1")
        self.assertFalse(list(swap.Switcher().vault.glob("login-*")))
        self.cli("add", "B", "--device", DEVICE="1")
        self.cli("add", "other", fail=True)
        self.cli("add", "B", user="C", fail=True)
        self.cli("add", "../bad", fail=True)
        self.cli("remove", "main", fail=True)
        self.cli("remove", "B")
        self.assertEqual(self.cli("names").strip(), "main")
        self.assertEqual(before, self.live.read_bytes())

    def test_untracked_login_and_missing_auth(self):
        self.live.write_text(json.dumps(auth("C")))
        self.cli("main", fail=True)
        self.cli("save", "third")
        self.live.unlink()
        self.cli("third")
        self.assertEqual(json.loads(self.live.read_bytes()), auth("C"))

    def test_concurrent_changes(self):
        self.cli("add", "B")
        s = swap.Switcher()
        self.cli("add", "C", user="C")
        with self.assertRaises(swap.Error):
            s.switch("B")
        s = swap.Switcher()
        self.live.write_text(json.dumps(auth("D")))
        with self.assertRaises(swap.Error):
            s.switch("B")
        self.assertEqual(json.loads(self.live.read_bytes()), auth("D"))

    def test_batch(self):
        with patch.object(swap, "login", side_effect=[auth("B"), auth("C")]), \
                patch.object(sys, "argv", ["cxs", "add", "two", "three"]), \
                patch("builtins.print"):
            swap.main()
        self.assertEqual(self.cli("names").split(), ["main", "two", "three"])
        self.assertEqual(swap.Switcher().active, "main")
        self.cli("add", "four", "four", fail=True)

    def test_write_failure(self):
        self.cli("add", "B")
        before = self.live.read_bytes()
        replace = os.replace

        def interrupted(src, dst):
            if dst == self.live:
                raise OSError("interrupted")
            replace(src, dst)

        with patch("os.replace", interrupted), self.assertRaises(OSError):
            swap.Switcher().switch("B")
        self.assertEqual(self.live.read_bytes(), before)
        self.assertFalse(list(self.home.glob(".cxs-*")))
        self.cli("B")

    def test_invalid_store(self):
        s = swap.Switcher()
        before = self.live.read_bytes()
        s.db.write_bytes(b"{")
        self.cli("main", fail=True)
        self.assertEqual(before, self.live.read_bytes())
        (self.home / "config.toml").write_text('cli_auth_credentials_store = "auto"')
        self.assertIn("cli_auth_credentials_store", self.cli("list", fail=True))


if __name__ == "__main__":
    unittest.main()
