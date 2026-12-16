"""CodexSwap desktop client."""
from functools import partial
from html import escape
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import quota
import desktop
import shared_chats as chats

from PySide6.QtCore import Qt, QSettings, QThread, Signal, QTimer
from PySide6.QtGui import QFont, QShortcut, QKeySequence, QIcon
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QWidget, QScrollArea, QFileDialog, QMenu, QMessageBox, QCheckBox, QFrame, QProgressBar, QComboBox, QTreeWidget, QTreeWidgetItem, QHeaderView,
)
from codex_swap import Error, Switcher, WINDOWS, resume_command, check_name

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
            raise Error("Установи Konsole, Kitty, Alacritty, GNOME Terminal или xterm.")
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
            self.done.emit("Не удалось выполнить вход. Проверь Codex CLI и права на папку.")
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
        self.setWindowTitle("Общие чаты")
        self.resize(820, 560)
        self.choice = None
        self.setMinimumSize(660, 400)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 20, 20, 20)
        box.setSpacing(12)
        top = line(box)
        top.addWidget(label("Общие чаты", "title"))
        self.total = label("")
        top.addWidget(self.total)
        top.addStretch()
        self.find = QLineEdit()
        self.find.setPlaceholderText("Название или папка проекта")
        self.find.setClearButtonEnabled(True)
        self.find.setMinimumWidth(275)
        top.addWidget(self.find)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels(["Чат", "Проект", "Последняя активность"])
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
        hint = label("Закреплённый чат останется выбранным при смене аккаунта. "
                     "При продолжении его контекст может быть отправлен через новый аккаунт.")
        hint.setWordWrap(True)
        box.addWidget(hint)
        actions = line(box)
        self.auto = button("Снять закрепление", partial(self.finish, "auto"))
        self.auto.setEnabled(bool(pinned))
        actions.addWidget(self.auto)
        actions.addStretch()
        self.pin = button("Закрепить", partial(self.finish, "pin"))
        actions.addWidget(self.pin)
        self.start = button("Открыть", partial(self.finish, "open"), "primary")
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
        self.total.setText(str(len(visible)) if visible else "Нет совпадений")
        self.start.setEnabled(bool(visible))
        self.pin.setEnabled(bool(visible))

    def finish(self, action):
        row = self.tree.currentItem()
        if action != "auto" and (not row or row.isHidden()):
            return
        self.choice = action, row.data(0, Qt.UserRole) if action != "auto" else None
        self.accept()


class Window(QWidget):
    def __init__(self, *, online=True):
        super().__init__()
        self.online = online
        self.setObjectName("root")
        self.setWindowTitle("CodexSwap")
        self.resize(930, 820)
        self.setMinimumSize(680, 530)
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
        self.commands = button(">_ Ctrl K", self.palette, "key")
        self.commands.setToolTip("Команды и быстрый выбор профиля  ·  Ctrl+K")
        self.commands.setAccessibleName("Команды")
        head.addWidget(self.commands)
        self.reload = button("Обновить", self.refresh, "quiet")
        head.addWidget(self.reload)
        self.add = button("+  Добавить", self.add_profile, "primary")
        head.addWidget(self.add)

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
        self.back = button("←  Назад", partial(self.switch, "back"))
        self.next = button("Следующий  →", partial(self.switch, "next"), "primary")
        self.save = button("Сохранить вход", partial(self.prompt, True), "primary")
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
        self.compact.setAccessibleName("Компактный список")
        self.compact.setToolTip("Компактный список  ·  Ctrl+L")
        tools.addWidget(self.compact)
        self.sort_quota = button("По остатку ↓", self.sort_profiles, "key")
        self.sort_quota.setCheckable(True)
        self.sort_quota.setToolTip("Сначала профили с наибольшим остатком по основным лимитам")
        tools.addWidget(self.sort_quota)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск    Ctrl+F")
        self.search.setToolTip("Enter переключает профиль, если найден один результат")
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
        self.conversations = button("Общие чаты", self.pick_chat)
        shared.addWidget(self.conversations)
        self.chat_info = label("")
        shared.addWidget(self.chat_info, 1)
        self.note = label("", "notice")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedHeight(1)
        layout.addWidget(divider)
        bottom = line(layout)
        info = QVBoxLayout()
        self.caption = label("Папка проекта")
        info.addWidget(self.caption)
        self.path = label("", "path")
        info.addWidget(self.path)
        bottom.addLayout(info, 1)
        self.browse = button("Выбрать…", self.choose)
        bottom.addWidget(self.browse)
        self.resume = button("Продолжить чат", self.launch, "primary")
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
            ("Общие чаты   /   Ctrl+J", self.conversations.click),
            ("Поиск профиля   /   Ctrl+F", self.search.setFocus),
            ("Обновить лимиты   /   F5", self.reload.click),
            (self.resume.text(), self.resume.click),
            ("Добавить профиль   /   Ctrl+N", self.add.click),
            ("Исходный порядок" if self.sort_quota.isChecked() else "Сортировать по остатку",
             self.sort_quota.click),
            ("Полный список   /   Ctrl+L" if self.compact.isChecked() else
             "Компактный список   /   Ctrl+L", self.compact.click),
            ("Отключить анимацию" if self.banner.motion else "Включить анимацию",
             self.toggle_motion),
        ]
        if self.state and (self.state.active or not self.state.current):
            actions += [("Переключить  →  " + name, partial(self.switch, name))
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
        if self.state.current and QMessageBox.question(
            self, "Добавить аккаунт",
            "Закрой Codex Desktop. Сохранить текущий вход в зашифрованном хранилище "
            "и освободить файл входа для нового аккаунта? После запуска войди в приложении. "
            "Для отмены можно вернуться к сохранённому профилю.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        ) != QMessageBox.Yes:
            return
        try:
            desktop.begin_login(self.state)
        except (Error, OSError, chats.HistoryError) as exc:
            self.refresh(str(exc))
            return
        self.waiting = True
        self.login_timer.start(1500)
        self.refresh("Войди в Codex Desktop. Вернись сюда и сохрани новый вход.")

    def detect_login(self):
        if self.state and self.state.path.is_file():
            try:
                fresh = Switcher()
            except (Error, OSError, ValueError, TypeError, KeyError):
                return
            if fresh.current:
                self.refresh()

    def tick(self):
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
        self.updated.setText("Загрузка…")
        self.reader.finished.connect(self.apply_usage)
        self.reader.start()

    def apply_usage(self):
        worker, self.reader = self.reader, None
        self.reload.setEnabled(True)
        if self.pending:
            self.pending = False
            self.load_usage()
        else:
            self.reports = worker.reports
            self.updated.setText("Остаток на " + time.strftime("%H:%M"))
            self.rows()
        worker.deleteLater()

    def update_path(self):
        self.path.setText(self.path.fontMetrics().elidedText(self.project, Qt.ElideMiddle, 295))
        self.path.setToolTip(self.project)

    def choose(self):
        path = QFileDialog.getExistingDirectory(self, "Выбери проект", self.project)
        if path:
            self.project = path
            self.settings.setValue("project", path)
            self.update_path()
            self.update_chat()

    def current_chat(self):
        return self.state.preferred_chat(None if self.desktop_mode() else self.project)

    def update_chat(self):
        self.conversations.setEnabled(bool(self.state))
        if not self.state:
            self.chat_info.clear()
            return
        try:
            selected = self.current_chat()
            text = "Закреплён  ·  " if self.state.pinned_id() else "Последний  ·  "
            text = text + selected.title if selected else "Выбери общий чат для продолжения"
        except (chats.HistoryError, OSError) as exc:
            text = str(exc)
        self.chat_info.setText(self.chat_info.fontMetrics().elidedText(text, Qt.ElideRight, 435))
        self.chat_info.setToolTip(text)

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
                    raise Error("Вход изменился. Проверь выбранный профиль.")
                desktop.open_app(selected)
            except (Error, OSError, chats.HistoryError) as exc:
                self.refresh(str(exc))
            return
        try:
            folder = str(selected.folder()) if selected else self.project
            if not Path(folder).is_dir():
                raise Error("Выбери существующую папку проекта.")
            if Switcher().active != self.state.active:
                raise Error("Аккаунт изменился. Проверь выбранный профиль.")
            terminal(resume_command(selected), cwd=folder)
        except (Error, OSError, chats.HistoryError) as exc:
            self.refresh(str(exc))

    def refresh(self, message=""):
        try:
            self.state = Switcher()
        except Error as exc:
            self.state, message = None, str(exc)
        except Exception:
            self.state, message = None, "Проверь config.toml, auth.json и доступ к профилям."
        s = self.state
        unknown = bool(s and s.current and not s.active)
        active = s.active if s else None
        is_app = self.desktop_mode()
        if self.waiting and s and s.current:
            self.waiting = False
            self.login_timer.stop()
            message = "Вход найден. Нажми «Сохранить вход»." if unknown else "Вход уже есть в списке."
        self.status.setText("//  ВЫБРАННЫЙ ПРОФИЛЬ" if active else "//  " + self.mode.currentText().upper())
        name = active or ("Вход не сохранён" if unknown else "Нет активного профиля")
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
        self.resume.setText("Открыть Codex" if is_app else "Продолжить чат")
        self.browse.setVisible(not is_app)
        self.caption.setText("Приложение Windows" if is_app else "Папка проекта")
        if is_app:
            self.path.setText("Закрой Codex перед сменой профиля")
            self.path.setToolTip("После переключения приложение откроется автоматически.")
        else:
            self.update_path()
        self.update_chat()
        self.note.setText(message)
        self.note.setVisible(bool(message))
        self.count.setText(f"Профили   /   {len(s.profiles) if s else 0:02}")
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
                box.addWidget(label("Лимит исчерпан", "notice"))
            elif report.get("resets") and not compact:
                box.addWidget(label("Сбросы  " + str(report["resets"])))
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
                best = label("↑  Макс. остаток", "tag")
                best.setToolTip("Наибольший остаток по основным лимитам")
                box.addWidget(best)
            if name == s.active:
                box.addWidget(label("●  Выбран   ", "live"))
            else:
                switch = button("Переключить", partial(self.switch, name))
                switch.setEnabled(not s.current or bool(s.active))
                box.addWidget(switch)
                more = button("•••", partial(self.menu, name), "quiet")
                more.setToolTip("Повторный вход или удаление")
                box.addWidget(more)
            if "error" in report:
                block.addWidget(label(report["error"], "notice"))
            if not compact or not any(not w["scope"] for w in report.get("windows", [])):
                for window in report.get("windows", []):
                    self.clocks.append(meter(block, window))
            layout.addWidget(row)
        if not layout.count():
            text = "Профили не найдены" if self.search.text() else "Сохрани текущий вход или добавь аккаунт"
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
        renew = menu.addAction("Войти заново") if not self.desktop_mode() else None
        remove = menu.addAction("Удалить профиль")
        selected = menu.exec(QCursor.pos())
        if renew and selected == renew:
            self.prompt(False, name)
        elif selected == remove and QMessageBox.question(
            self, "Удалить профиль", f"Удалить сохранённый вход «{name}» с этого устройства?"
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
        title = "Сохранить текущий вход" if save else ("Войти заново" if existing else "Добавить профиль")
        layout.addWidget(label(title, "title"))
        default = "main" if "main" not in self.state.profiles else ""
        field = QLineEdit(existing or (default if save else ""))
        field.setReadOnly(bool(existing))
        field.setPlaceholderText("Имя профиля, например work")
        layout.addWidget(field)
        device = QCheckBox("Вход по коду устройства")
        if not save:
            layout.addWidget(device)
            layout.addWidget(label("Вход откроется в отдельном терминале."))
        buttons = line(layout)
        buttons.addStretch()
        cancel = button("Отмена", dialog.reject)
        cancel.setAutoDefault(False)
        buttons.addWidget(cancel)
        ok = button("Сохранить" if save else "Войти", dialog.accept, "primary")
        ok.setDefault(True)
        buttons.addWidget(ok)
        if not dialog.exec():
            return
        name = field.text().strip()
        try:
            check_name(name)
            if not existing and name in self.state.profiles:
                raise Error("Это имя уже занято. Выбери другое.")
        except Error as exc:
            self.refresh(str(exc))
            return
        if save:
            self.perform(lambda: self.state.add(name, False, True))
        else:
            self.setEnabled(False)
            self.note.setText("Заверши вход в терминале. Для отмены нажми там Ctrl+C.")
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
        if self.worker and self.worker.isRunning():
            event.ignore()
        elif self.reader:
            self.pending = False
            self.hide()
            self.reader.finished.connect(QApplication.instance().quit)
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
