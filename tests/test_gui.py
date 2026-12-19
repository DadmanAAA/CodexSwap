import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import gui
from tests.test_swap import auth
import json


class DesktopTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = gui.application()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        env = patch.dict(os.environ, HOME=tmp.name, LOCALAPPDATA=tmp.name,
                         CODEX_HOME=str(home / "live"))
        env.start()
        self.addCleanup(env.stop)
        self.live = home / "live/auth.json"
        self.live.parent.mkdir()
        for name in ("work", "home", "main"):
            self.live.write_text(json.dumps(auth(name)))
            gui.Switcher().add(name, False, True)
        self.window = gui.Window(online=False)
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self.window.close)

    def test_shared_picker(self):
        from tests.test_chats import fixture
        ids = fixture(self.live.parent)
        w = self.window
        dialog = gui.ChatPicker(w, gui.chats.history(self.live.parent), "")
        dialog.find.setText("нет результатов")
        self.assertFalse(dialog.start.isEnabled())
        dialog.find.setText("другое")
        self.assertTrue(dialog.start.isEnabled())
        dialog.pin.click()
        self.assertEqual(dialog.choice[1].id, ids[1])
        w.state.pin_chat(dialog.choice[1])
        w.next.click()
        self.assertEqual(w.current_chat().id, ids[1])
        with patch("gui.terminal") as run, patch("codex_swap.codex_path", return_value="codex"):
            w.resume.click()
            run.assert_called_once_with(["codex", "--no-daemon", "resume", ids[1]],
                                        cwd=str(self.live.parent / "demo"))

    def test_night_dialog(self):
        from tests.test_chats import fixture
        from PySide6.QtTest import QTest
        fixture(self.live.parent)
        state = self.window.state
        chat = state.preferred_chat()
        dialog = gui.NightDialog(self.window, state, chat)
        dialog.show()
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.threads.currentData().id, chat.id)
        self.assertFalse(dialog.writes.isChecked())
        dialog.writes.setChecked(True)
        with patch("gui.desktop.running", return_value=False), patch.object(
                gui.NightRun, "run", autospec=True, return_value="finished") as run:
            dialog.start.click()
            self.assertIsNotNone(dialog.job)
            self.assertTrue(dialog.job.wait(3000))
            QTest.qWait(20)
            self.assertEqual(run.call_args.args[0].sandbox, "workspace-write")
            self.assertIsNone(dialog.job)
            self.assertIn("finished", dialog.log.toPlainText())
            self.assertTrue(dialog.start.isHidden())

    def test_store_mode(self):
        w = self.window
        with patch.object(w.settings, "setValue"):
            w.mode.setCurrentIndex(0)
            self.assertEqual(w.resume.text(), gui.tr("Open Codex"))
            self.assertFalse(w.browse.isVisible())
            with patch("desktop.switch_and_open") as switch, patch("gui.terminal") as run:
                state = w.state
                w.next.click()
                switch.assert_called_once_with(state, "next", None)
                run.assert_not_called()
            with patch("desktop.check"), patch("desktop.open_app") as launch:
                w.resume.click()
                launch.assert_called_once()
            w.mode.setCurrentIndex(1)

    def test_palette_and_shortcuts(self):
        from PySide6.QtTest import QTest
        menu = gui.Palette(self.window, [("Первый", 1), ("Второй", 2), ("Третий", 3)])
        menu.show()
        self.app.processEvents()
        menu.query.setText("ой")
        self.assertEqual(menu.list.currentRow(), 1)
        menu.query.clear()
        QTest.keyClick(menu.query, gui.Qt.Key_Down)
        self.assertEqual(menu.list.currentRow(), 1)
        menu.query.setText("ТРЕТ")
        QTest.keyClick(menu.query, gui.Qt.Key_Return)
        self.assertEqual(menu.selected, 3)
        w = self.window
        w.search.setText("o")
        w.search.returnPressed.emit()
        self.assertEqual(w.state.active, "main")
        w.search.setText("work")
        w.search.returnPressed.emit()
        self.assertEqual(w.state.active, "work")

    def test_compact_and_sort(self):
        from tests.test_quota import report
        w = self.window
        with patch.object(w.settings, "setValue"):
            w.reports = {"home": gui.quota.parse(report(40, 30)),
                         "work": gui.quota.parse(report(0, 98))}
            w.sort_quota.click()
            labels = w.scroll.widget().findChildren(gui.QLabel, "name")
            self.assertEqual(labels[0].text(), "home")
            w.compact.click()
            w.tick()
            self.assertFalse(w.scroll.widget().findChildren(gui.QProgressBar))
            self.assertIn("60%", w.clocks[0][0].text())
            w.compact.click()
            self.assertEqual(len(w.scroll.widget().findChildren(gui.QProgressBar)), 4)
            self.assertEqual(self.window.state.active, "main")

    def test_banner_quiescence(self):
        w = self.window
        w.banner.set_motion(True)
        self.assertFalse(w.banner.timer.isActive())
        w.banner.pulse()
        self.assertTrue(w.banner.timer.isActive())
        for _ in range(12):
            w.banner.step()
        self.assertFalse(w.banner.timer.isActive())
        w.banner.set_motion(False)
        w.banner.pulse()
        self.assertFalse(w.banner.timer.isActive())
        w.hide()
        self.assertFalse(w.timer.isActive())

    def test_update_offer(self):
        from PySide6.QtTest import QTest
        release = gui.updates.Release("2.0.0", "demo", 1, "a"*64, 42, False)
        w = self.window
        with patch("updates.check", return_value=release), patch("updates.install") as install:
            w.check_updates(True)
            self.assertTrue(w.updater.wait(3000))
            QTest.qWait(20)
            self.assertTrue(w.update_box.isVisible())
            install.assert_not_called()
            buttons = w.update_box.findChildren(gui.QPushButton)
            buttons[0].click()
            self.assertFalse(w.update_box.isVisible())
            install.assert_not_called()
            w.update_box.show()
            with patch.object(w, "request_exit") as finish:
                buttons[1].click()
                self.assertTrue(w.updater.wait(3000))
                QTest.qWait(20)
                install.assert_called_once_with(release, restart=True)
                finish.assert_called_once_with("updated")

    def test_usage_view(self):
        from tests.test_quota import report
        self.window.reports = {"home": gui.quota.parse(report()), "work": {"error": "offline"}}
        self.window.rows()
        self.window.tick()
        panel = self.window.scroll.widget()
        self.assertEqual([b.value() for b in panel.findChildren(gui.QProgressBar)], [800, 700])
        self.assertIn("offline", [t.text() for t in panel.findChildren(gui.QLabel)])

    def test_controls(self):
        w = self.window
        self.assertEqual(w.state.active, "main")
        if gui.WINDOWS:
            self.assertNotIn(b"dummy-refresh", w.state.db.read_bytes())
        w.next.click()
        self.assertEqual(gui.Switcher().active, "work")
        w.back.click()
        self.assertEqual(gui.Switcher().active, "main")
        w.search.setText("hom")
        choices = [item for item in w.scroll.widget().findChildren(gui.QPushButton)
                   if item.text() == gui.tr("Switch")]
        self.assertEqual(len(choices), 1)
        choices[0].click()
        self.assertEqual(gui.Switcher().active, "home")
        w.project = str(self.live.parent)
        with patch("gui.terminal") as run, patch("codex_swap.codex_path", return_value="codex"):
            w.resume.click()
            run.assert_called_once_with(["codex", "--no-daemon", "resume", "--last"], cwd=w.project)

    @unittest.skipUnless(gui.WINDOWS, "Windows CLI launcher")
    def test_windows_login_and_resume(self):
        root = self.live.parent.parent / "test cli"
        root.mkdir()
        (root / "codex.cmd").write_text(
            '@echo off\nif "%1"=="login" copy /y "%~dp0fake.json" "%CODEX_HOME%\\auth.json" >nul\n'
            'if "%1"=="--no-daemon" if "%2"=="resume" echo %3>resumed.txt\n', encoding="ascii")
        (root / "fake.json").write_text(json.dumps(auth("test")))
        with patch.dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"]):
            before = self.live.read_bytes()
            self.window.state.add("test", False, False, gui.partial(gui.terminal, wait=True))
            self.assertEqual(self.live.read_bytes(), before)
            self.assertIn("test", gui.Switcher().profiles)
            proc = gui.terminal(gui.resume_command(), cwd=root)
            self.assertEqual(proc.wait(timeout=10), 0)
            self.assertEqual((root / "resumed.txt").read_text().strip(), "--last")

    def test_external_login(self):
        self.live.write_text(json.dumps(auth("unknown")))
        self.window.next.click()
        self.assertTrue(self.window.save.isVisible())
        self.assertFalse(self.window.resume.isEnabled())
        self.assertEqual(json.loads(self.live.read_bytes()), auth("unknown"))
        self.assertTrue(self.window.note.isVisible())


if __name__ == "__main__":
    unittest.main()
