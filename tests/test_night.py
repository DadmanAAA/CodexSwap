import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import codex_swap as swap
import shared_chats as chats
from tests.test_chats import fixture
from tests.test_swap import auth


def window(remaining, reset=None, scope=""):
    return {"remaining": remaining, "reset": reset, "scope": scope}


READY = {"windows": [window(50)]}


class NightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        env = patch.dict(os.environ, HOME=tmp.name, USERPROFILE=tmp.name,
                         LOCALAPPDATA=tmp.name, CODEX_HOME=str(home / "live"))
        env.start()
        self.addCleanup(env.stop)
        self.live = home / "live"
        self.live.mkdir()
        self.ids = fixture(self.live)
        self.auth = self.live / "auth.json"
        for name in ("work", "main"):
            self.auth.write_text(json.dumps(auth(name)))
            swap.Switcher().add(name, False, True)
        self.state = swap.Switcher()
        self.chat = chats.select(chats.history(self.live), self.ids[0])
        self.task = swap.NightRun(self.state, self.chat, "task")
        exe = patch.object(swap, "codex_path", return_value="codex")
        exe.start()
        self.addCleanup(exe.stop)
        fetch = patch("quota.fetch", return_value=READY)
        self.fetch = fetch.start()
        self.addCleanup(fetch.stop)

    def test_limit_then_reset(self):
        now = [1000]
        self.fetch.side_effect = [
            READY,
            {"windows": [window(0, 1010), window(0, 1090), window(0, 99999, "Review")]},
            READY,
        ]
        def wait(seconds):
            now[0] += seconds
            self.state.pin_chat(chats.select(chats.history(self.live), self.ids[1]))
            return False
        def run():
            self.assertEqual(self.task.chat.id, self.ids[0])
            self.assertEqual(swap.Switcher().active, "main")
            with self.assertRaises(swap.Error):
                swap.Switcher().switch("work")
            if self.task.attempts == 1:
                return "limit"
            self.assertGreaterEqual(now[0],1105)
            self.assertNotEqual(self.task.prompt, "task")
            return "done"
        with patch("time.time", side_effect=lambda: now[0]), patch.object(
                self.task.stop, "wait", side_effect=wait), patch.object(self.task, "turn", side_effect=run):
            self.task.run(lambda msg: None)
        self.assertEqual(self.task.attempts, 2)
        self.assertEqual(self.fetch.call_count, 3)
        self.assertEqual(self.auth.read_bytes(), self.state.raw)
        self.assertEqual(self.state.db.read_bytes(), self.state.snapshot)

    def test_no_retry_on_other_errors(self):
        for result in ("error", "limit"):
            with patch.object(self.task, "turn", return_value=result) as turn:
                with self.assertRaises(swap.Error):
                    self.task.run(lambda msg: None)
                turn.assert_called_once()

    def test_invalid_quota_and_late_reset(self):
        for report in [{"error": "offline"}, {"windows": [window(0)]},
                       {"windows": [window(0, time.time()+90000)]},
                       {"windows": [window(None)]}, {"blocked": True, **READY}]:
            self.fetch.return_value = report
            with patch.object(self.task, "turn") as turn:
                with self.assertRaises(swap.Error):
                    self.task.run(lambda msg: None)
                turn.assert_not_called()

    def test_cancel_during_wait(self):
        self.fetch.return_value = {"windows": [window(0, time.time()+60)]}
        def notify(msg):
            if self.fetch.called:
                self.task.stop.set()
        with patch.object(self.task, "turn") as turn:
            self.task.run(notify)
            turn.assert_not_called()

    def test_external_change_during_check(self):
        def changed(_):
            self.auth.write_text(json.dumps(auth("work")))
            return READY
        self.fetch.side_effect = changed
        with patch.object(self.task, "turn") as turn:
            with self.assertRaises(swap.Error):
                self.task.run(lambda msg: None)
            turn.assert_not_called()

    def test_events(self):
        def events(*items):
            stream = io.BytesIO(b"".join(json.dumps(x).encode()+b"\n" for x in items))
            return self.task.events(stream)
        start = {"type":"thread.started", "thread_id":self.chat.id}
        self.assertEqual(events(start, {"type":"turn.completed"}), "done")
        self.assertEqual(events(start, {"type":"turn.failed", "error":{"message":"You've hit your usage limit."}}), "limit")
        self.assertEqual(events(start, {"type":"item.completed", "text":"usage limit"}), "error")
        self.assertEqual(events(start, {"type":"error","message":"429 too many requests"}), "error")
        self.assertEqual(events({"type":"thread.started","thread_id":self.ids[1]}), "error")
        self.assertTrue(self.task.stop.is_set())

    def test_cli_child(self):
        root = self.live.parent / "test cli"
        root.mkdir()
        runner = root / ("codex.cmd" if swap.WINDOWS else "codex")
        script = root / "fake.py"
        script.write_text("""import json,sys,os
from pathlib import Path
Path('args').write_text(json.dumps(sys.argv[1:]))
Path('prompt').write_bytes(sys.stdin.buffer.read())
assert 'OPENAI_API_KEY' not in os.environ
print(json.dumps({'type':'thread.started','thread_id':sys.argv[-2]}))
print(json.dumps({'type':'turn.completed'}))
""",encoding="ascii")
        if swap.WINDOWS:
            runner.write_text('@echo off\npython "%~dp0fake.py" %*\n', encoding='ascii')
        else:
            runner.write_text('#!/bin/sh\nexec python3 "$(dirname "$0")/fake.py" "$@"\n')
            runner.chmod(0o700)
        self.task.prompt = "сложная задача & echo ignored"
        with patch.object(swap, "codex_path", return_value=str(runner)), patch.dict(
                os.environ, OPENAI_API_KEY="dummy"):
            self.task.run(lambda msg: None)
        self.assertEqual(json.loads((self.task.cwd / "args").read_text()),
                         ["--no-daemon","exec","--sandbox","read-only","--json","resume",self.ids[0],"-"])
        self.assertEqual((self.task.cwd / "prompt").read_text(encoding="utf-8"), self.task.prompt)

    def test_stop_running_process(self):
        import subprocess
        import sys
        import threading
        self.task.deadline = time.time() + 15
        self.task.exe = "dummy"
        popen = subprocess.Popen
        children = []
        def start(args, **kw):
            child = popen([sys.executable, "-c", "import time; time.sleep(20)"], **kw)
            children.append(child)
            return child
        with patch.object(subprocess, "Popen", side_effect=start):
            timer = threading.Timer(0.25, self.task.stop.set)
            timer.start()
            self.assertEqual(self.task.turn(), "stopped")
            timer.join()
        self.assertIsNotNone(children[0].poll())
