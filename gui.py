"""CodexSwap desktop client."""
from functools import partial
from languages import tr
from html import escape
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import languages
import updates
import quota
import desktop
import shared_chats as chats

from PySide6.QtCore import Qt, QSettings, QThread, Signal, QTimer
from PySide6.QtGui import QFont, QShortcut, QKeySequence, QIcon
from PySide6.QtWidgets import (
    QApplication, QDialog, QPlainTextEdit, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QWidget, QScrollArea, QFileDialog, QMenu, QMessageBox, QCheckBox, QFrame, QProgressBar, QComboBox, QTreeWidget, QTreeWidgetItem, QHeaderView,
)
from codex_swap import Error, NightRun, Switcher, WINDOWS, resume_command, check_name

from console_ui import Banner, Palette, Segments, style


def label(text, style="muted"):
    item = QLabel()
    item.setTextFormat(Qt.PlainText)
    item.setText(text)
    item.setObjectName(style)
    return item


def button(text, fn, style=""):
    item = QPushButton(text)
    item.setObjectName(style)
    item.setCursor(Qt.PointingHandCursor)
    item.clicked.connect(lambda: fn())
    return item


def line(parent, spacing=10):
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    parent.addLayout(layout)
    return layout


def terminal(cmd, *, cwd, env=None, wait=False):
    options = dict(cwd=cwd, env=env)
    if WINDOWS:
        options["creationflags"] = subprocess.CREATE_NEW_CONSOLE
    else:
        for app, flags in (("konsole", ["--nofork", "-e"]), ("kitty", []),
                           ("alacritty", ["-e"]), ("gnome-terminal", ["--wait", "--"]),
                           ("xterm", ["-e"])):
            if shutil.which(app):
                cmd = [app, *flags, *cmd]
                break
        else:
            raise Error(tr("Install Konsole, Kitty, Alacritty, GNOME Terminal or xterm."))
    if wait:
        return subprocess.run(cmd, **options)
    return subprocess.Popen(cmd, **options)


class Login(QThread):
    done = Signal(str)

    def __init__(self, state, name, device):
        super().__init__()
        self.state, self.name, self.device = state, name, device

    def run(self):
        try:
            self.state.add(self.name, self.device, False, partial(terminal, wait=True))
        except Error as exc:
            self.done.emit(str(exc))
        except Exception:
            self.done.emit(tr("Sign-in failed. Check Codex CLI and folder permissions."))
        else:
            self.done.emit("")


class Quotas(QThread):
    def __init__(self, state):
        super().__init__()
        self.profiles = state.credentials()
        self.reports = {}

    def run(self):
        self.reports = quota.snapshots(self.profiles)


def meter(parent, window):
    row = line(parent, 12)
    text = label((window["scope"] + " " + window["period"]).strip())
    text.setToolTip(text.text())
    text.setText(text.fontMetrics().elidedText(text.text(), Qt.ElideRight, 88))
    text.setFixedWidth(88)
    row.addWidget(text)
    left = window["remaining"]
    bar = Segments(left)
    bar.setAccessibleName(text.toolTip())
    row.addWidget(bar, 1)
    amount = label("—" if left is None else f"{left:g}%", "amount")
    amount.setFixedWidth(58)
    amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    amount.setStyleSheet("color:" + bar.ink.name())
    row.addWidget(amount)
    reset = label(quota.reset_text(window["reset"]))
    reset.setMinimumWidth(222)
    row.addWidget(reset)
    return reset, window["reset"]


class ChatPicker(QDialog):
    def __init__(self, parent, items, pinned):
        super().__init__(parent)
        self.setWindowTitle(tr("Shared chats"))
        self.resize(820, 560)
        self.choice = None
        self.setMinimumSize(660, 400)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 20, 20, 20)
        box.setSpacing(12)
        top = line(box)
        top.addWidget(label(tr("Shared chats"), "title"))
        self.total = label("")
        top.addWidget(self.total)
        top.addStretch()
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Chat title or project folder"))
        self.find.setClearButtonEnabled(True)
        self.find.setMinimumWidth(275)
        top.addWidget(self.find)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels([tr("Chat"), tr("Project"), tr("Last activity")])
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.setColumnWidth(1, 145)
        self.tree.setColumnWidth(2, 200)
        box.addWidget(self.tree, 1)
        for c in items:
            title = ("★  " if c.id == pinned else "") + c.title
            row = QTreeWidgetItem([title, Path(c.project).name, c.date])
            row.setData(0, Qt.UserRole, c)
            row.setToolTip(1, c.project)
            self.tree.addTopLevelItem(row)
            if c.id == pinned:
                self.tree.setCurrentItem(row)
        hint = label(tr("Pinned chats stay selected when you switch profiles. Resuming a chat may send its context through the new account."))
        hint.setWordWrap(True)
        box.addWidget(hint)
        actions = line(box)
        self.auto = button(tr("Unpin"), partial(self.finish, "auto"))
        self.auto.setEnabled(bool(pinned))
        actions.addWidget(self.auto)
        actions.addStretch()
        self.pin = button(tr("Pin"), partial(self.finish, "pin"))
        actions.addWidget(self.pin)
        self.start = button(tr("Open"), partial(self.finish, "open"), "primary")
        actions.addWidget(self.start)
        for b in (self.auto, self.pin, self.start):
            b.setAutoDefault(False)
        self.tree.itemDoubleClicked.connect(lambda *_: self.finish("open"))
        self.find.textChanged.connect(self.filter)
        self.find.returnPressed.connect(lambda: self.finish("open"))
        self.filter("")
        self.find.setFocus()

    def filter(self, text):
        visible = []
        for i in range(self.tree.topLevelItemCount()):
            row = self.tree.topLevelItem(i)
            c = row.data(0, Qt.UserRole)
            hide = text.casefold() not in (c.title + " " + c.project).casefold()
            row.setHidden(hide)
            if not hide:
                visible.append(row)
        if self.tree.currentItem() not in visible:
            self.tree.setCurrentItem(visible[0] if visible else None)
        self.total.setText(str(len(visible)) if visible else tr("No matches"))
        self.start.setEnabled(bool(visible))
        self.pin.setEnabled(bool(visible))

    def finish(self, action):
        row = self.tree.currentItem()
        if action != "auto" and (not row or row.isHidden()):
            return
        self.choice = action, row.data(0, Qt.UserRole) if action != "auto" else None
        self.accept()


class NightJob(QThread):
    progress = Signal(str)

    def __init__(self, task):
        super().__init__()
        self.task = task
        self.result = ""

    def run(self):
        try:
            self.result = self.task.run(self.progress.emit)
        except (Error, chats.HistoryError) as exc:
            self.result = str(exc)
        except Exception:
            self.result = tr("Codex stopped. Check the chat and CLI setup.")


class NightDialog(QDialog):
    def __init__(self, parent, state, selected):
        super().__init__(parent)
        self.setWindowTitle(tr("Night mode"))
        self.setWindowFlag(Qt.WindowMinimizeButtonHint, True)
        self.resize(614, 472)
        self.state = state
        self.job = None
        self.summary = ""
        box = QVBoxLayout(self)
        box.setContentsMargins(23, 22, 23, 20)
        box.setSpacing(12)
        top = line(box)
        top.addWidget(label(tr("Night mode"), "title"))
        top.addStretch()
        top.addWidget(label(state.active, "live"))
        top.addWidget(label(" /  Codex CLI", "status"))
        hint = label(tr("Close other Codex sessions. Keep this computer awake. One account, up to 12 hours."))
        hint.setWordWrap(True)
        box.addWidget(hint)
        self.threads = QComboBox()
        self.threads.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.threads.setAccessibleName(tr("Shared chats"))
        for chat in chats.history(state.path.parent):
            self.threads.addItem(chat.title, chat)
            if selected and chat.id == selected.id:
                self.threads.setCurrentIndex(self.threads.count() - 1)
        if not selected or not self.threads.currentData() or self.threads.currentData().id != selected.id:
            self.threads.setCurrentIndex(-1)
        self.threads.setPlaceholderText(tr("Choose a shared chat to continue"))
        box.addWidget(self.threads)
        self.folder = label("", "path")
        box.addWidget(self.folder)
        self.task = QPlainTextEdit()
        self.task.setPlaceholderText(tr("Describe the task or leave blank to continue the unfinished task in this chat."))
        self.task.setAccessibleName(tr("Task"))
        box.addWidget(self.task, 1)
        self.writes = QCheckBox(tr("Allow edits in the project folder"))
        box.addWidget(self.writes)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(40)
        self.log.setPlaceholderText(tr("Activity and reset times will appear here."))
        box.addWidget(self.log, 1)
        actions = line(box)
        self.elapsed = label("00:00:00", "status")
        actions.addWidget(self.elapsed)
        actions.addStretch()
        self.cancel = button(tr("Close"), self.reject, "quiet")
        self.start = button(tr("Start night mode"), self.begin, "primary")
        for b in (self.cancel, self.start):
            b.setAutoDefault(False)
            actions.addWidget(b)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.threads.currentIndexChanged.connect(self.choose)
        self.choose()

    def choose(self):
        chat = self.threads.currentData()
        self.start.setEnabled(bool(chat))
        info = chat.date + "  ·  " + chats.clean(chat.project) if chat else tr("Choose a shared chat to continue")
        self.folder.setText(self.folder.fontMetrics().elidedText(info, Qt.ElideMiddle, 535))
        self.folder.setToolTip(info)

    def tick(self):
        self.elapsed.setText(time.strftime("%H:%M:%S", time.gmtime(time.monotonic() - self.since)))

    def record(self, message):
        self.log.appendPlainText(time.strftime("%H:%M:%S  ") + message)

    def begin(self):
        if self.job:
            return
        try:
            if WINDOWS and desktop.running():
                raise Error(tr("Finish running tasks and quit Codex Desktop, including the tray icon. Then try again."))
            task = NightRun(self.state, self.threads.currentData(), self.task.toPlainText(), self.writes.isChecked())
        except (Error, chats.HistoryError, OSError) as exc:
            self.record(str(exc))
            return
        self.job = NightJob(task)
        self.job.progress.connect(self.record)
        self.job.finished.connect(self.finish)
        self.since = time.monotonic()
        self.timer.start(1000)
        self.threads.setEnabled(False)
        self.task.setReadOnly(True)
        self.writes.setEnabled(False)
        self.start.hide()
        self.cancel.setText(tr("Stop"))
        self.record(tr("Night mode") + "  ·  " + task.sandbox)
        self.job.start()

    def finish(self):
        self.timer.stop()
        self.tick()
        job, self.job = self.job, None
        self.summary = job.result
        self.record(self.summary)
        self.cancel.setText(tr("Close"))
        self.cancel.setEnabled(True)
        job.deleteLater()

    def reject(self):
        if self.job:
            self.job.task.stop.set()
            self.cancel.setEnabled(False)
            self.cancel.setText(tr("Stopping…"))
            return
        super().reject()


class UpdateJob(QThread):
    def __init__(self, release=None, manual=False):
        super().__init__()
        self.installing = release is not None
        self.release = release
        self.manual = manual
        self.error = ""

    def run(self):
        try:
            if self.installing:
                updates.install(self.release, restart=True)
            else:
                self.release = updates.check()
        except updates.UpdateError as error:
            self.error = str(error)
        except Exception:
            self.error = tr("Update failed. Close all copies and try again.")


def confirm(parent, title, text):
    box = QMessageBox(QMessageBox.Question, title, text, parent=parent)
    box.setTextFormat(Qt.PlainText)
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    box.button(QMessageBox.Yes).setText(tr("Yes"))
    box.button(QMessageBox.No).setText(tr("No"))
    box.setDefaultButton(QMessageBox.No)
    return box.exec()


class Window(QWidget):
    def __init__(self, *, online=True):
        super().__init__()
        self.online = online
        self.exiting = None
        self.release = None
        self.updater = None
        self.next_check = time.monotonic() + 6 * 3600
        self.setObjectName("root")
        self.setWindowTitle("CodexSwap")
        self.resize(930, 820)
        self.setMinimumSize(720 if WINDOWS else 680, 530)
        self.settings = QSettings("CodexSwap", "Desktop")
        self.mode = QComboBox()
        self.mode.addItems(["Codex Desktop", "Codex CLI"])
        self.mode.setMinimumWidth(150)
        preferred = self.settings.value("launchMode", "desktop" if desktop.installed() else "cli")
        self.mode.setCurrentIndex(0 if WINDOWS and preferred == "desktop" else 1)
        self.waiting = False
        self.project = self.settings.value("project", str(Path.cwd()))
        self.reader = None
        self.reports = {}
        self.clocks = []
        self.pending = False
        self.worker = None
        self.state = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(13)
        head = line(layout, 8)
        mark = QLabel()
        mark.setFixedSize(32, 32)
        mark.setPixmap(self.windowIcon().pixmap(32, 32))
        mark.setAccessibleName("CodexSwap")
        head.addWidget(mark)
        wordmark = label("CODEX", "brand")
        wordmark.setTextFormat(Qt.RichText)
        wordmark.setText('CODEX<span style="color:#898882">.SWAP</span>')
        head.addWidget(wordmark)
        head.addStretch()
        if WINDOWS:
            head.addWidget(self.mode)
        self.options = button(languages.current.upper() + " ▾", self.preferences, "quiet")
        self.options.setToolTip(tr("Language and updates"))
        head.addWidget(self.options)
        self.commands = button(">_ Ctrl K", self.palette, "key")
        self.commands.setToolTip(tr("Commands and quick profile switch  ·  Ctrl+K"))
        self.commands.setAccessibleName(tr("Commands"))
        head.addWidget(self.commands)
        self.reload = button(tr("Refresh"), self.refresh, "quiet")
        head.addWidget(self.reload)
        self.add = button(tr("+  Add"), self.add_profile, "primary")
        head.addWidget(self.add)

        self.update_box = QFrame()
        self.update_box.setObjectName("selected")
        offer = QHBoxLayout(self.update_box)
        self.update_label = label("", "live")
        offer.addWidget(self.update_label, 1)
        offer.addWidget(button(tr("Later"), self.update_box.hide, "quiet"))
        offer.addWidget(button(tr("Update and restart"), self.accept_update, "primary"))
        self.update_box.hide()
        layout.addWidget(self.update_box)
        self.banner = Banner(self.settings.value("motion", True, type=bool))
        box = QHBoxLayout(self.banner)
        box.setContentsMargins(23, 16, 20, 17)
        left = QVBoxLayout()
        left.setSpacing(3)
        self.status = label("", "status")
        self.active = label("", "activeName")
        left.addWidget(self.status)
        left.addWidget(self.active)
        left.addSpacing(7)
        controls = line(left, 8)
        self.back = button(tr("←  Back"), partial(self.switch, "back"))
        self.next = button(tr("Next  →"), partial(self.switch, "next"), "primary")
        self.save = button(tr("Save login"), partial(self.prompt, True), "primary")
        for item in (self.save, self.back, self.next):
            controls.addWidget(item)
        controls.addStretch()
        box.addLayout(left)
        box.addStretch()
        layout.addWidget(self.banner)

        tools = line(layout)
        self.count = label("", "title")
        tools.addWidget(self.count)
        self.updated = label("", "updated")
        tools.addWidget(self.updated)
        tools.addStretch()
        self.compact = button("≡", self.compact_mode, "key")
        self.compact.setCheckable(True)
        self.compact.setChecked(self.settings.value("compact", False, type=bool))
        self.compact.setAccessibleName(tr("Compact list"))
        self.compact.setToolTip(tr("Compact list  ·  Ctrl+L"))
        tools.addWidget(self.compact)
        self.sort_quota = button(tr("Quota ↓"), self.sort_profiles, "key")
        self.sort_quota.setCheckable(True)
        self.sort_quota.setToolTip(tr("Show profiles with the most quota left first"))
        tools.addWidget(self.sort_quota)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search    Ctrl+F"))
        self.search.setToolTip(tr("Press Enter to switch if only one profile matches"))
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(164)
        self.search.textChanged.connect(self.rows)
        self.search.returnPressed.connect(self.switch_match)
        tools.addWidget(self.search)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll, 1)
        shared = line(layout)
        self.conversations = button(tr("Shared chats"), self.pick_chat)
        shared.addWidget(self.conversations)
        self.chat_info = label("")
        shared.addWidget(self.chat_info, 1)
        self.night = button(tr("Night mode"), self.open_night, "key")
        self.night.setToolTip(tr("Resume this chat after quota resets  ·  Codex CLI"))
        shared.addWidget(self.night)
        self.note = label("", "notice")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedHeight(1)
        layout.addWidget(divider)
        bottom = line(layout)
        info = QVBoxLayout()
        self.caption = label(tr("Project folder"))
        info.addWidget(self.caption)
        self.path = label("", "path")
        info.addWidget(self.path)
        bottom.addLayout(info, 1)
        self.browse = button(tr("Choose…"), self.choose)
        bottom.addWidget(self.browse)
        self.resume = button(tr("Resume chat"), self.launch, "primary")
        bottom.addWidget(self.resume)
        self.update_path()
        for key, fn in (("Ctrl+F", self.search.setFocus), ("F5", self.refresh),
                        ("Ctrl+K", self.palette), ("Ctrl+J", self.conversations.click),
                        ("Ctrl+L", self.compact.click), ("Ctrl+N", self.add.click)):
            QShortcut(QKeySequence(key), self, activated=fn)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.setInterval(30000)
        self.login_timer = QTimer(self)
        self.login_timer.timeout.connect(self.detect_login)
        self.mode.currentIndexChanged.connect(self.change_mode)
        self.refresh()
        if self.online:
            QTimer.singleShot(800, self, self.check_updates)

    def preferences(self):
        menu = QMenu(self)
        menu.addSection("CodexSwap  " + updates.VERSION)
        for code, name in (("en", "English"), ("ru", "Русский")):
            item = menu.addAction(name)
            item.setCheckable(True)
            item.setChecked(languages.current == code)
            item.triggered.connect(lambda checked=False, lang=code: self.change_language(lang))
        menu.addSeparator()
        auto = menu.addAction(tr("Check automatically"))
        auto.setCheckable(True)
        auto.setChecked(self.settings.value("checkUpdates", True, type=bool))
        auto.triggered.connect(self.toggle_updates)
        check = menu.addAction(tr("Check for updates"))
        check.triggered.connect(lambda: self.check_updates(True))
        menu.exec(self.options.mapToGlobal(self.options.rect().bottomLeft()))
        menu.deleteLater()

    def change_language(self, code):
        if code == languages.current:
            return
        try:
            languages.set_language(code)
        except OSError:
            self.notice(tr("Could not save your preference."))
            return
        self.request_exit("language")

    def notice(self, text):
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def toggle_updates(self, enabled):
        self.settings.setValue("checkUpdates", enabled)
        if enabled:
            self.check_updates(True)

    def check_updates(self, manual=False):
        if self.exiting or (not manual and (not self.online or not self.settings.value(
                "checkUpdates", True, type=bool))):
            return
        if self.updater:
            if manual:
                self.updater.manual = True
                self.notice(tr("Checking GitHub Releases…"))
            return
        self.next_check = time.monotonic() + 6 * 3600
        if manual:
            self.notice(tr("Checking GitHub Releases…"))
        self.updater = UpdateJob(manual=manual)
        self.updater.finished.connect(self.update_finished)
        self.updater.start()

    def accept_update(self):
        if self.updater or not self.release or self.waiting:
            if self.waiting:
                self.notice(tr("Finish signing in before updating."))
            return
        self.setEnabled(False)
        self.update_box.hide()
        self.notice(tr("Downloading and verifying the update…"))
        self.updater = UpdateJob(release=self.release, manual=True)
        self.updater.finished.connect(self.update_finished)
        self.updater.start()

    def update_finished(self):
        job, self.updater = self.updater, None
        job.deleteLater()
        if self.exiting:
            self.finish_exit()
            return
        if job.installing:
            self.setEnabled(True)
            if job.error:
                self.notice(job.error)
                self.update_box.show()
            else:
                self.request_exit("updated")
            return
        if job.error:
            if job.manual:
                self.notice(job.error)
            return
        self.release = job.release
        if job.manual:
            self.notice("" if job.release else tr("You have the latest version."))
        if job.release:
            self.update_label.setText(tr("CodexSwap {} is available").format(job.release.version))
            self.update_box.show()
        else:
            self.update_box.hide()

    def request_exit(self, reason):
        self.exiting = reason
        self.pending = False
        self.login_timer.stop()
        self.hide()
        self.finish_exit()

    def finish_exit(self):
        if self.reader or self.updater:
            return
        if self.exiting == "language" or (self.exiting == "updated" and not WINDOWS):
            env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
            cmd = [sys.executable] if getattr(sys, "frozen", False) else [
                sys.executable, "-Es", str(Path(__file__).resolve())]
            subprocess.Popen(cmd, env=env)
        QApplication.instance().quit()

    def switch_match(self):
        if not self.search.text().strip() or not self.state:
            return
        matches = [name for name in self.state.profiles
                   if self.search.text().casefold() in name.casefold()]
        if (len(matches) == 1 and matches[0] != self.state.active
                and (self.state.active or not self.state.current)):
            self.switch(matches[0])

    def sort_profiles(self):
        self.rows()
        self.scroll.verticalScrollBar().setValue(0)

    def compact_mode(self):
        self.settings.setValue("compact", self.compact.isChecked())
        self.rows()

    def toggle_motion(self):
        self.banner.set_motion(not self.banner.motion)
        self.settings.setValue("motion", self.banner.motion)
        self.banner.pulse()

    def palette(self):
        actions = [
            (tr("Shared chats   /   Ctrl+J"), self.conversations.click),
            (tr("Night mode"), self.night.click),
            (tr("Find profile   /   Ctrl+F"), self.search.setFocus),
            (tr("Refresh limits   /   F5"), self.reload.click),
            (self.resume.text(), self.resume.click),
            (tr("Add profile   /   Ctrl+N"), self.add.click),
            (tr("Original order") if self.sort_quota.isChecked() else tr("Sort by remaining quota"),
             self.sort_quota.click),
            (tr("Full list   /   Ctrl+L") if self.compact.isChecked() else
             tr("Compact list   /   Ctrl+L"), self.compact.click),
            (tr("Disable animation") if self.banner.motion else tr("Enable animation"),
             self.toggle_motion),
        ]
        actions.append((tr("Language and updates"), self.preferences))
        actions.append((tr("Check for updates"), partial(self.check_updates, True)))
        if self.state and (self.state.active or not self.state.current):
            actions += [(tr("Switch to  →  ") + name, partial(self.switch, name))
                        for name in self.state.profiles if name != self.state.active]
        menu = Palette(self, actions)
        if menu.exec() and menu.selected:
            menu.selected()
        menu.deleteLater()

    def desktop_mode(self):
        return self.mode.currentIndex() == 0

    def change_mode(self):
        self.settings.setValue("launchMode", "desktop" if self.desktop_mode() else "cli")
        self.waiting = False
        self.login_timer.stop()
        self.refresh()

    def add_profile(self):
        if not self.desktop_mode():
            self.prompt()
            return
        if self.state.current and not self.state.active:
            self.prompt(True)
            return
        if self.state.current and confirm(
            self, tr("Add account"),
            tr("Close Codex Desktop. Save your current login in encrypted storage and clear the active file for a new sign-in? Sign in when the app opens. To cancel, switch back to your saved profile."),
        ) != QMessageBox.Yes:
            return
        try:
            desktop.begin_login(self.state)
        except (Error, OSError, chats.HistoryError) as exc:
            self.refresh(str(exc))
            return
        self.waiting = True
        self.login_timer.start(1500)
        self.refresh(tr("Sign in to Codex Desktop, then return here to save the new login."))

    def detect_login(self):
        if self.state and self.state.path.is_file():
            try:
                fresh = Switcher()
            except (Error, OSError, ValueError, TypeError, KeyError):
                return
            if fresh.current:
                self.refresh()

    def tick(self):
        if time.monotonic() >= self.next_check:
            self.check_updates()
        for text, epoch in self.clocks:
            if self.compact.isChecked() and text.objectName() == "compactValue":
                text.setToolTip(quota.reset_text(epoch))
            else:
                text.setText(quota.reset_text(epoch))

    def load_usage(self):
        if self.reader:
            self.pending = True
            return
        if not self.online or not self.state or not self.state.profiles:
            self.updated.clear()
            return
        self.reader = Quotas(self.state)
        self.reload.setEnabled(False)
        self.updated.setText(tr("Loading…"))
        self.reader.finished.connect(self.apply_usage)
        self.reader.start()

    def apply_usage(self):
        worker, self.reader = self.reader, None
        self.reload.setEnabled(True)
        if self.exiting:
            worker.deleteLater()
            self.finish_exit()
            return
        if self.pending:
            self.pending = False
            self.load_usage()
        else:
            self.reports = worker.reports
            self.updated.setText(tr("Quota at ") + time.strftime("%H:%M"))
            self.rows()
        worker.deleteLater()

    def update_path(self):
        self.path.setText(self.path.fontMetrics().elidedText(self.project, Qt.ElideMiddle, 295))
        self.path.setToolTip(self.project)

    def choose(self):
        path = QFileDialog.getExistingDirectory(self, tr("Choose project"), self.project)
        if path:
            self.project = path
            self.settings.setValue("project", path)
            self.update_path()
            self.update_chat()

    def current_chat(self):
        return self.state.preferred_chat(None if self.desktop_mode() else self.project)

    def update_chat(self):
        self.conversations.setEnabled(bool(self.state))
        self.night.setEnabled(bool(self.state and self.state.active and not self.waiting))
        if not self.state:
            self.chat_info.clear()
            return
        try:
            selected = self.current_chat()
            text = tr("Pinned  ·  ") if self.state.pinned_id() else tr("Latest  ·  ")
            text = text + selected.title if selected else tr("Choose a shared chat to continue")
        except (chats.HistoryError, OSError) as exc:
            text = str(exc)
        self.chat_info.setText(self.chat_info.fontMetrics().elidedText(text, Qt.ElideRight, 435))
        self.chat_info.setToolTip(text)

    def open_night(self):
        if not self.state or not self.state.active or self.waiting:
            self.notice(tr("Save your current login or add an account"))
            return
        try:
            if not chats.history(self.state.path.parent):
                raise Error(tr("No local chats found."))
            dialog = NightDialog(self, self.state, self.current_chat())
            dialog.exec()
            if dialog.summary:
                self.refresh(dialog.summary)
            dialog.deleteLater()
        except (Error, chats.HistoryError, OSError) as exc:
            self.notice(str(exc))

    def pick_chat(self):
        try:
            items = chats.history(self.state.path.parent)
        except (chats.HistoryError, OSError) as exc:
            self.refresh(str(exc))
            return
        try:
            pinned = self.state.pinned_id()
        except chats.HistoryError:
            pinned = "invalid"
        dialog = ChatPicker(self, items, pinned)
        if dialog.exec() and dialog.choice:
            action, selected = dialog.choice
            if action == "open":
                self.launch(selected)
            else:
                try:
                    self.state.pin_chat(selected)
                    self.update_chat()
                except OSError as exc:
                    self.refresh(str(exc))
        dialog.deleteLater()

    def launch(self, selected=None):
        try:
            selected = selected or self.current_chat()
        except (OSError, chats.HistoryError) as exc:
            self.refresh(str(exc))
            return
        if self.desktop_mode():
            try:
                desktop.check(self.state, closed=False)
                if Switcher().active != self.state.active:
                    raise Error(tr("Login changed. Check the selected profile."))
                desktop.open_app(selected)
            except (Error, OSError, chats.HistoryError) as exc:
                self.refresh(str(exc))
            return
        try:
            folder = str(selected.folder()) if selected else self.project
            if not Path(folder).is_dir():
                raise Error(tr("Choose an existing project folder."))
            if Switcher().active != self.state.active:
                raise Error(tr("Account changed. Check the selected profile."))
            terminal(resume_command(selected), cwd=folder)
        except (Error, OSError, chats.HistoryError) as exc:
            self.refresh(str(exc))

    def refresh(self, message=""):
        try:
            self.state = Switcher()
        except Error as exc:
            self.state, message = None, str(exc)
        except Exception:
            self.state, message = None, tr("Check config.toml, auth.json and profile permissions.")
        s = self.state
        unknown = bool(s and s.current and not s.active)
        active = s.active if s else None
        is_app = self.desktop_mode()
        if self.waiting and s and s.current:
            self.waiting = False
            self.login_timer.stop()
            message = tr("Login detected. Click Save login.") if unknown else tr("This login is already saved.")
        self.status.setText(tr("//  SELECTED PROFILE") if active else "//  " + self.mode.currentText().upper())
        name = active or (tr("Unsaved login") if unknown else tr("No active profile"))
        self.active.setObjectName("activeName" if active else "title")
        self.active.style().unpolish(self.active)
        self.active.style().polish(self.active)
        self.active.setTextFormat(Qt.RichText)
        short = self.active.fontMetrics().elidedText(name, Qt.ElideRight, 232)
        self.active.setText(escape(short) + '<span style="color:#87867f">_</span>')
        self.active.setToolTip(name)
        self.save.setVisible(unknown)
        self.back.setVisible(not unknown)
        self.next.setVisible(not unknown)
        self.next.setEnabled(bool(s and len(s.profiles) > int(bool(active))))
        self.back.setEnabled(bool(s and s.previous in s.profiles and s.previous != active))
        self.add.setEnabled(bool(s) and not (is_app and (unknown or self.waiting)))
        self.resume.setEnabled(bool(s) if is_app else bool(active))
        self.resume.setText(tr("Open Codex") if is_app else tr("Resume chat"))
        self.browse.setVisible(not is_app)
        self.caption.setText(tr("Windows app") if is_app else tr("Project folder"))
        if is_app:
            self.path.setText(tr("Close Codex before switching"))
            self.path.setToolTip(tr("Codex will open automatically after the switch."))
        else:
            self.update_path()
        self.update_chat()
        self.note.setText(message)
        self.note.setVisible(bool(message))
        self.count.setText(tr("Profiles   /   {:02}").format(len(s.profiles) if s else 0))
        self.reports = {}
        self.rows()
        self.load_usage()

    def rows(self):
        self.clocks = []
        position = self.scroll.verticalScrollBar().value()
        top = quota.best(self.reports) if len(self.reports) > 1 else None
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(8)
        s = self.state
        profiles = list(enumerate(s.profiles if s else []))
        if self.sort_quota.isChecked():
            profiles.sort(key=lambda pair: quota.headroom(self.reports.get(pair[1], {})), reverse=True)
        compact = self.compact.isChecked()
        for i, name in profiles:
            if self.search.text().casefold() not in name.casefold():
                continue
            row = QFrame()
            row.setObjectName("selected" if name == s.active else "row")
            block = QVBoxLayout(row)
            block.setContentsMargins(16, 9, 16, 12)
            block.setSpacing(6)
            box = line(block)
            box.setSpacing(10)
            index = label(f"{i+1:02}", "index")
            index.setAlignment(Qt.AlignCenter)
            index.setFixedSize(32, 27)
            box.addWidget(index)
            title = label(name, "name")
            title.setText(title.fontMetrics().elidedText(name, Qt.ElideRight, 150))
            title.setToolTip(name)
            box.addWidget(title)
            report = self.reports.get(name, {})
            summary = quota.summary(report)
            if summary and not compact:
                details = label(report.get("plan") or summary)
                details.setToolTip(summary)
                box.addWidget(details)
            if report.get("blocked"):
                box.addWidget(label(tr("Limit reached"), "notice"))
            elif report.get("resets") and not compact:
                box.addWidget(label(tr("Resets  ") + str(report["resets"])))
            box.addStretch()
            if compact and report.get("windows"):
                for window in report["windows"]:
                    if window["scope"]:
                        continue
                    left = window["remaining"]
                    number = "—" if left is None else f"{left:g}%"
                    value = label(window["period"] + " " + number, "amount")
                    if left is not None and left < 20:
                        value.setStyleSheet("color:#e3b783")
                    value.setObjectName("compactValue")
                    value.setToolTip(quota.reset_text(window["reset"]))
                    self.clocks.append((value, window["reset"]))
                    box.addWidget(value)
            if name == top and not compact:
                best = label(tr("↑  Most left"), "tag")
                best.setToolTip(tr("Most remaining quota across primary limits"))
                box.addWidget(best)
            if name == s.active:
                box.addWidget(label(tr("●  Selected   "), "live"))
            else:
                switch = button(tr("Switch"), partial(self.switch, name))
                switch.setEnabled(not s.current or bool(s.active))
                box.addWidget(switch)
                more = button("•••", partial(self.menu, name), "quiet")
                more.setToolTip(tr("Sign in again or remove"))
                box.addWidget(more)
            if "error" in report:
                block.addWidget(label(report["error"], "notice"))
            if not compact or not any(not w["scope"] for w in report.get("windows", [])):
                for window in report.get("windows", []):
                    self.clocks.append(meter(block, window))
            layout.addWidget(row)
        if not layout.count():
            text = tr("No matching profiles") if self.search.text() else tr("Save your current login or add an account")
            empty = label(text)
            empty.setAlignment(Qt.AlignCenter)
            layout.addWidget(empty, 1)
        else:
            layout.addStretch()
        self.scroll.setWidget(panel)
        self.scroll.verticalScrollBar().setValue(position)

    def menu(self, name):
        from PySide6.QtGui import QCursor
        menu = QMenu(self)
        renew = menu.addAction(tr("Sign in again")) if not self.desktop_mode() else None
        remove = menu.addAction(tr("Remove profile"))
        selected = menu.exec(QCursor.pos())
        if renew and selected == renew:
            self.prompt(False, name)
        elif selected == remove and confirm(
            self, tr("Remove profile"), tr("Remove the saved login for “{}” from this device?").format(name)
        ) == QMessageBox.Yes:
            self.perform(lambda: self.state.remove(name, confirmed=True))
        menu.deleteLater()

    def perform(self, fn):
        try:
            fn()
        except (Error, OSError, chats.HistoryError) as exc:
            self.refresh(str(exc))
        else:
            self.search.clear()
            self.refresh()

    def switch(self, name):
        if self.desktop_mode():
            self.perform(lambda: desktop.switch_and_open(self.state, name, self.current_chat()))
        else:
            self.perform(lambda: self.state.switch(name))
        self.banner.pulse()

    def prompt(self, save=False, existing=""):
        dialog = QDialog(self)
        dialog.setWindowTitle("CodexSwap")
        dialog.setMinimumWidth(390)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(14)
        title = tr("Save current login") if save else (tr("Sign in again") if existing else tr("Add profile"))
        layout.addWidget(label(title, "title"))
        default = "main" if "main" not in self.state.profiles else ""
        field = QLineEdit(existing or (default if save else ""))
        field.setReadOnly(bool(existing))
        field.setPlaceholderText(tr("Profile name, e.g. work"))
        layout.addWidget(field)
        device = QCheckBox(tr("Use a device code"))
        if not save:
            layout.addWidget(device)
            layout.addWidget(label(tr("Sign-in opens in a separate terminal.")))
        buttons = line(layout)
        buttons.addStretch()
        cancel = button(tr("Cancel"), dialog.reject)
        cancel.setAutoDefault(False)
        buttons.addWidget(cancel)
        ok = button(tr("Save") if save else tr("Sign in"), dialog.accept, "primary")
        ok.setDefault(True)
        buttons.addWidget(ok)
        if not dialog.exec():
            return
        name = field.text().strip()
        try:
            check_name(name)
            if not existing and name in self.state.profiles:
                raise Error(tr("Name already taken. Choose another."))
        except Error as exc:
            self.refresh(str(exc))
            return
        if save:
            self.perform(lambda: self.state.add(name, False, True))
        else:
            self.setEnabled(False)
            self.note.setText(tr("Finish signing in in the terminal. Press Ctrl+C there to cancel."))
            self.note.show()
            self.worker = Login(self.state, name, device.isChecked())
            self.worker.done.connect(self.finish)
            self.worker.start()

    def finish(self, message):
        self.worker.wait()
        self.setEnabled(True)
        self.search.clear()
        self.refresh(message)
        self.raise_()

    def showEvent(self, event):
        super().showEvent(event)
        self.tick()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event):
        if (self.worker and self.worker.isRunning()) or (self.updater and self.updater.installing):
            event.ignore()
        elif self.reader or self.updater:
            self.request_exit("close")
            event.ignore()
        else:
            event.accept()


def application():
    app = QApplication([])
    app.setApplicationName("CodexSwap")
    app.setDesktopFileName("codex-swap")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("codex-swap.png"))))
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI" if WINDOWS else "Inter"))
    app.setStyleSheet(style())
    return app


if __name__ == "__main__":
    app = application()
    window = Window(online="--smoke-test" not in sys.argv)
    window.show()
    if "--smoke-test" in sys.argv:
        app.processEvents()
        sys.exit(0 if window.state is not None and window.isVisible() and not window.windowIcon().pixmap(32).isNull() else 1)
    sys.exit(app.exec())
