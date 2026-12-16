import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from codex_swap import Error, Switcher, WINDOWS
import desktop
from tests.test_swap import auth


class StoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        env = patch.dict(os.environ, HOME=tmp.name, USERPROFILE=tmp.name,
                         LOCALAPPDATA=tmp.name, CODEX_HOME=str(home / ".codex"))
        env.start()
        self.addCleanup(env.stop)
        self.live = home / ".codex/auth.json"
        self.live.parent.mkdir()
        for name in ("work", "main"):
            self.live.write_text(json.dumps(auth(name)))
            Switcher().add(name, False, True)
        self.chat = self.live.parent / "history.jsonl"
        self.chat.write_text("unchanged")
        for key in ("installed", "running", "open_app"):
            stub = patch.object(desktop, key, return_value=key == "installed")
            setattr(self, key, stub.start())
            self.addCleanup(stub.stop)

    def test_change_and_open(self):
        desktop.switch_and_open(Switcher(), "next")
        self.open_app.assert_called_once()
        self.assertEqual(Switcher().active, "work")
        self.assertEqual(self.chat.read_text(), "unchanged")

    def test_native_login_and_cancel(self):
        data = auth("main")
        data["tokens"]["refresh_token"] = "new"
        self.live.write_text(json.dumps(data))
        desktop.begin_login(Switcher())
        self.open_app.assert_called_once()
        self.assertFalse(self.live.exists())
        self.assertEqual(Switcher().profiles["main"], data)
        desktop.switch_and_open(Switcher(), "main")
        self.assertEqual(Switcher().current, data)

    def test_add_and_save(self):
        desktop.begin_login(Switcher())
        self.live.write_text(json.dumps(auth("new")))
        s = Switcher()
        self.assertIsNone(s.active)
        s.add("third", False, True)
        self.assertEqual(Switcher().active, "third")
        self.assertEqual(self.chat.read_text(), "unchanged")

    def test_failed_activation(self):
        before = self.live.read_bytes()
        self.open_app.side_effect = Error("launch failed")
        with self.assertRaises(Error):
            desktop.begin_login(Switcher())
        self.assertEqual(before, self.live.read_bytes())

    def test_unsaved_or_running(self):
        self.running.return_value = True
        with self.assertRaises(Error):
            desktop.switch_and_open(Switcher(), "work")
        self.assertEqual(Switcher().active, "main")
        self.running.return_value = False
        self.live.write_text(json.dumps(auth("unknown")))
        with self.assertRaises(Error):
            desktop.begin_login(Switcher())
        self.open_app.assert_not_called()
        self.assertEqual(Switcher().current, auth("unknown"))

    def test_concurrent_change(self):
        s = Switcher()
        self.live.write_text(json.dumps(auth("other")))
        with self.assertRaises(Error):
            desktop.begin_login(s)
        self.open_app.assert_not_called()
        self.assertEqual(Switcher().current, auth("other"))

    def test_unavailable(self):
        self.installed.return_value = False
        with self.assertRaises(Error):
            desktop.begin_login(Switcher())
        self.assertEqual(Switcher().active, "main")


@unittest.skipUnless(WINDOWS, "Windows package API")
class PackageTests(unittest.TestCase):
    def test_native_probes(self):
        self.assertIsInstance(desktop.installed(), bool)
        self.assertIsInstance(desktop.running(), bool)

    def test_activation_target(self):
        with patch("os.startfile") as start:
            desktop.open_app()
            start.assert_called_once_with(r"shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App")
