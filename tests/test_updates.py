import ast
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import zipfile

import languages
import updates


def metadata(tag="v1.10.0"):
    return {"tag_name": tag, "assets": [{
        "name": updates.asset_name(), "state": "uploaded", "id": 123,
        "digest": "sha256:" + hashlib.sha256(b"payload").hexdigest(), "size": 7,
    }]}


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, HOME=tmp.name, USERPROFILE=tmp.name, LOCALAPPDATA=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_language(self):
        with patch.object(languages, "current", "en"):
            self.assertEqual(languages.language(), "en")
            self.assertEqual(languages.tr("Shared chats"), "Shared chats")
            languages.set_language("ru")
            self.assertEqual(languages.language(), "ru")
            self.assertEqual(languages.tr("Shared chats"), "Общие чаты")
            languages.set_language("en")
            self.assertEqual(languages.language(), "en")

    def test_catalog(self):
        from string import Formatter
        def formats(text):
            return [(k, fmt) for _, k, fmt, _ in Formatter().parse(text) if k is not None]
        for name in updates.GUI_FILES:
            if not name.endswith(".py"):
                continue
            tree = ast.parse((Path(__file__).resolve().parents[1] / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "tr":
                    key = node.args[0].value
                    self.assertIn(key, languages.RU)
                    self.assertEqual(formats(key), formats(languages.RU[key]))

    def check(self, data):
        with patch("updates.public_api", return_value=io.BytesIO(json.dumps(data).encode())):
            return updates.check()

    def test_new_stable_only(self):
        self.assertIsNone(self.check(metadata("v" + updates.VERSION)))
        self.assertIsNone(self.check(metadata("v1.0.0")))
        self.assertIsNone(self.check(dict(metadata(), prerelease=True)))
        self.assertIsNone(self.check(dict(metadata(), draft=True)))
        self.assertEqual(self.check(metadata()).version, "1.10.0")
        for value in ("v2.0.0-preview", "../v2.0.0", "latest"):
            with self.assertRaises(updates.UpdateError):
                self.check(metadata(value))
        bad = metadata()
        bad["assets"][0].pop("digest")
        with self.assertRaises(updates.UpdateError):
            self.check(bad)

    def test_private_fallback(self):
        error = urllib.error.HTTPError("https://api.github.com", 404, "private", None, None)
        with patch("updates.public_api", side_effect=error), patch(
                "updates.private_api", return_value=json.dumps(metadata()).encode()) as gh:
            self.assertTrue(updates.check().private)
            gh.assert_called_once_with(updates.API + "/latest")

    def test_verify_before_install(self):
        release = self.check(metadata())
        with patch("updates.public_api", return_value=io.BytesIO(b"payload")):
            updates.download(release, self.root / "ok")
        for bad in (b"tamper!", b"short", b"too many bytes"):
            with patch("updates.public_api", return_value=io.BytesIO(bad)):
                with self.assertRaises(updates.UpdateError):
                    updates.download(release, self.root / str(len(bad)))

    def test_archive(self):
        path = self.root / "test.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("../auth.json", "ignored")
            archive.writestr("safe", "ok")
        stage = self.root / "stage"
        stage.mkdir()
        updates.extract(path, stage, ["safe"])
        self.assertEqual((stage / "safe").read_text(), "ok")
        self.assertFalse((self.root / "auth.json").exists())
        with self.assertRaises(updates.UpdateError):
            updates.extract(path, stage, ["missing"])

    @unittest.skipIf(updates.WINDOWS, "Linux install")
    def test_linux_update_and_rollback(self):
        stage = self.root / "stage"
        stage.mkdir()
        for f in updates.GUI_FILES:
            (stage / f).write_bytes(b"# new")
        target = self.root / ".local/lib/codex-swap"
        target.mkdir(parents=True)
        for f in updates.CLI_FILES:
            (target / f).write_bytes(b"# old")
        auth = self.root / ".codex/auth.json"
        auth.parent.mkdir()
        auth.write_bytes(b"untouched")
        with patch.object(updates, "__file__", str(target / "updates.py")):
            replace = os.replace
            def fail_second(source, dest):
                if dest.name == updates.CLI_FILES[1]:
                    raise PermissionError()
                replace(source, dest)
            with patch("updates.os.replace", side_effect=fail_second):
                with self.assertRaises(PermissionError):
                    updates.linux_install(stage)
            self.assertEqual((target / "codex_swap.py").read_bytes(), b"# old")
            updates.linux_install(stage)
            self.assertEqual((target / "codex_swap.py").read_bytes(), b"# new")
            self.assertEqual(auth.read_bytes(), b"untouched")

    @unittest.skipUnless(updates.WINDOWS, "Windows install")
    def test_windows_replacement(self):
        folder = self.root / "two words"
        folder.mkdir()
        for bundle in (True, False):
            names = updates.WIN_FILES if bundle else ("Renamed.exe",)
            stage = folder / "update"
            stage.mkdir()
            for name in names:
                (folder / name).write_bytes(b"before")
                (stage / (name if bundle else updates.EXE)).write_bytes(b"after")
            process = updates.windows_install(stage, folder / names[0], bundle, False,
                                              stderr=subprocess.PIPE)
            _, error = process.communicate(timeout=35)
            self.assertEqual(process.returncode, 0, error)
            for name in names:
                self.assertEqual((folder / name).read_bytes(), b"after")

    @unittest.skipUnless(updates.WINDOWS, "Windows install")
    def test_windows_rollback_after_corruption(self):
        stage = self.root / "stage"
        stage.mkdir()
        for name in updates.WIN_FILES:
            (self.root / name).write_bytes(b"before")
            (stage / name).write_bytes(b"after")
        launch = subprocess.Popen
        def tamper(*args, **kwargs):
            (stage / updates.WIN_FILES[1]).write_bytes(b"corrupted")
            return launch(*args, **kwargs)
        with patch("updates.subprocess.Popen", side_effect=tamper):
            process = updates.windows_install(stage, self.root / updates.EXE, True, False,
                                              stderr=subprocess.PIPE)
        _, error = process.communicate(timeout=35)
        self.assertEqual(process.returncode, 1)
        self.assertIn(b"Digest", error)
        for name in updates.WIN_FILES:
            self.assertEqual((self.root / name).read_bytes(), b"before")
