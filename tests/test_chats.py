import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import uuid

import codex_swap as swap
import shared_chats as chats
import desktop


def fixture(home):
    home = Path(home)
    project = home / "demo"
    project.mkdir()
    with sqlite3.connect(home / "state_5.sqlite") as db:
        db.execute("""CREATE TABLE threads(id TEXT, cwd TEXT, title TEXT, name TEXT,
                   archived INTEGER, updated_at INTEGER, recency_at_ms INTEGER, source TEXT,
                   creator_account_id TEXT, thread_source TEXT)""")
        ids = [str(uuid.uuid4()) for _ in range(6)]
        db.executemany("INSERT INTO threads VALUES (?,?,?,?,?,?,?,?,?,?)", [
            (ids[0], str(project), "first", None, 0, 1000, 2000, "cli", "A", "user"),
            (ids[1], str(project), "second", "Другое имя", 0, 1, 3000, "vscode", "B", "user"),
            (ids[2], str(home), "other project", None, 0, 4, None, "cli", "B", None),
            (ids[3], str(home), "archived", None, 1, 9, None, "cli", "B", "user"),
            (ids[4], str(home), "", None, 0, 8, None, "cli", "A", None),
            (ids[5], str(home), "subagent", None, 0, 9, None, "cli", "B", "subagent"),
            ("--invalid", str(home), "bad id", None, 0, 7, None, "cli", "A", None),
        ])
    db.close()
    return ids


class SharedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.ids = fixture(self.home)

    def test_list_and_resolve(self):
        path = self.home / "state_5.sqlite"
        before = path.read_bytes()
        items = chats.history(self.home)
        self.assertEqual([c.id for c in items], self.ids[:3][::-1])
        self.assertEqual(chats.select(items, "2").title, "Другое имя")
        self.assertEqual(chats.select(items, self.ids[0]).title, "first")
        self.assertEqual(chats.latest(self.home, self.home / "demo"), items[1])
        self.assertIsNone(chats.latest(self.home, self.home / "missing"))
        with self.assertRaises(chats.HistoryError):
            chats.select(items, "999")
        self.assertEqual(before, path.read_bytes())

    def test_shared_pin_overrides_project_until_removed(self):
        s = swap.Switcher.__new__(swap.Switcher)
        s.vault = self.home
        s.path = self.home / "auth.json"
        s.pin_chat(chats.history(self.home)[-1])
        self.assertEqual(s.preferred_chat(self.home).id, self.ids[0])
        s.pin_chat(None)
        self.assertEqual(s.preferred_chat(self.home).id, self.ids[2])

    def test_exec_resumed_chat_stays_visible(self):
        with sqlite3.connect(self.home / "state_5.sqlite") as db:
            db.execute("UPDATE threads SET source = 'exec'")
        db.close()
        self.assertEqual([c.id for c in chats.history(self.home)], self.ids[:3][::-1])

    def test_exact_launch(self):
        chat = chats.latest(self.home)
        with patch("os.startfile", create=True) as launch:
            desktop.open_app(chat)
            launch.assert_called_once_with("codex://threads/" + chat.id)
        with patch("codex_swap.codex_path", return_value="codex"):
            self.assertEqual(swap.resume_command(chat),
                             ["codex", "--no-daemon", "resume", chat.id])

    def test_before_switch(self):
        with patch("codex_swap.Switcher") as cls, patch("codex_swap.resume_chat") as resume, \
                patch("sys.argv", ["cds", "main2", "-r"]), \
                patch.object(Path, "cwd", return_value=self.home / "demo"):
            state = cls.return_value
            state.path = self.home / "auth.json"
            state.preferred_chat.side_effect = lambda path: chats.latest(self.home, path)
            state.switch.side_effect = lambda _: (self.home / "state_5.sqlite").unlink()
            swap.main()
            state.switch.assert_called_once_with("main2")
            self.assertEqual(resume.call_args.args[0].id, self.ids[1])

    def test_selection_before_invalid_switch(self):
        with patch("codex_swap.Switcher") as cls, \
                patch("sys.argv", ["cds", "main2", "--chat", "999"]):
            cls.return_value.path = self.home / "auth.json"
            with self.assertRaises(chats.HistoryError):
                swap.main()
            cls.return_value.switch.assert_not_called()
