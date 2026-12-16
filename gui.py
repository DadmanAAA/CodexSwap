"""CodexSwap desktop client."""
from functools import partial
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
from PySide6.QtGui import QFont, QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QWidget, QScrollArea, QFileDialog, QMenu, QMessageBox, QCheckBox, QFrame, QProgressBar, QComboBox, QTreeWidget, QTreeWidgetItem, QHeaderView,
)
from codex_swap import Error, Switcher, WINDOWS, resume_command, check_name

STYLE = """
* { color:#e9eaf4; font-size:14px; }
QWidget { background:transparent; }
QWidget#root, QDialog, QMessageBox { background:#11131a; }
QLabel { background:transparent; }
#brand { font-size:21px; font-weight:700; }
#mark { color:#1b1630; background:#b9a2ff; border-radius:11px; font-size:25px; font-weight:700; }
#muted { color:#a0a5b8; font-size:13px; }
#title { font-size:18px; font-weight:650; }
#current { background:#222036; border:1px solid #393352; border-radius:16px; }
#activeName { font-size:24px; font-weight:650; }
#live { color:#76dfbe; font-size:13px; font-weight:600; }
#row { background:#1b1e28; border-radius:12px; }
#row:hover { background:#202430; }
#name { font-size:15px; font-weight:600; }
QPushButton, QLineEdit, QMenu, QComboBox {
    border:1px solid #383b4c; background:#272a36; border-radius:9px; padding:9px 14px;
}
QPushButton { font-weight:550; }
QPushButton:hover, QMenu::item:selected { background:#383c50; }
QPushButton:pressed { background:#454962; }
QPushButton#primary { color:#1b1530; background:#b9a2ff; border:1px solid #b9a2ff; font-weight:650; }
QPushButton#primary:hover { background:#d0bfff; }
QPushButton:disabled, QPushButton#primary:disabled { background:#232531; color:#7e8298; border-color:#323544; }
QPushButton#quiet { color:#b5bbd2; background:transparent; border:1px solid transparent; padding:8px; }
QPushButton#quiet:hover { background:#303347; color:white; }
QLineEdit { background:#191c25; padding:9px 12px; selection-background-color:#785bbd; }
QLineEdit:focus, QPushButton:focus { border:1px solid #a48deb; }
QMenu { padding:5px; }
QComboBox QAbstractItemView {background:#232531; selection-background-color:#504375;}
QTreeWidget { background:#181b24; border:1px solid #343646; border-radius:10px; outline:0; }
QTreeWidget::item { padding:9px 5px; border-bottom:1px solid #272b38; }
QTreeWidget::item:selected { background:#453963; color:white; }
QHeaderView::section { padding:10px; background:#252937; color:#bfc3d6; border:none; }
QMenu::item { padding:8px 14px; border-radius:5px; }
QScrollArea { border:none; }
QScrollBar:vertical { width:7px; background:transparent; }
QScrollBar::handle:vertical { background:#44485e; min-height:30px; border-radius:3px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
#divider { background:#2b2e3b; }
#notice { color:#f8bc90; font-size:13px; }
"""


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
    bar = QProgressBar()
    bar.setTextVisible(False)
    bar.setFixedHeight(8)
    bar.setRange(0, 1000)
    bar.setValue(round((left or 0) * 10))
    color = "#7addbe" if (left or 0) > 30 else "#fac181" if (left or 0) > 10 else "#ff8e9b"
    bar.setStyleSheet("QProgressBar {background:#333749; border:0; border-radius:4px;}"
                      "QProgressBar::chunk {background:" + color + ";border-radius:4px;}")
    row.addWidget(bar, 1)
    amount = label("—" if left is None else f"{left:g}%", "name")
    amount.setFixedWidth(70)
    amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    amount.setStyleSheet("color:" + color)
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
        self.resize(810, 720)
        self.setMinimumSize(680, 530)
        self.settings = QSettings("CodexSwap", "Desktop")
        self.mode = QComboBox()
        self.mode.addItems(["Codex Desktop", "Codex CLI"])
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
        layout.setSpacing(16)
        head = line(layout)
        mark = label("⇄", "mark")
        mark.setFixedSize(38, 38)
        mark.setAlignment(Qt.AlignCenter)
        head.addWidget(mark)
        head.addWidget(label("CodexSwap", "brand"))
        head.addStretch()
        if WINDOWS:
            head.addWidget(self.mode)
        self.reload = button("Обновить", self.refresh, "quiet")
        head.addWidget(self.reload)
        self.add = button("＋  Добавить", self.add_profile, "primary")
        head.addWidget(self.add)

        hero = QFrame()
        hero.setObjectName("current")
        box = QHBoxLayout(hero)
        box.setContentsMargins(21, 17, 18, 17)
        left = QVBoxLayout()
        self.status = label("", "live")
        self.active = label("", "activeName")
        left.addWidget(self.status)
        left.addWidget(self.active)
        box.addLayout(left, 1)
        self.back = button("Назад", partial(self.switch, "back"))
        self.next = button("Следующий  →", partial(self.switch, "next"), "primary")
        self.save = button("Сохранить вход", partial(self.prompt, True), "primary")
        for item in (self.save, self.back, self.next):
            box.addWidget(item)
        layout.addWidget(hero)

        tools = line(layout)
        self.count = label("", "title")
        tools.addWidget(self.count)
        self.updated = label("")
        tools.addWidget(self.updated)
        tools.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск профиля    Ctrl+F")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(235)
        self.search.textChanged.connect(self.rows)
        tools.addWidget(self.search)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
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
        self.path = label("", "name")
        info.addWidget(self.path)
        bottom.addLayout(info, 1)
        self.browse = button("Выбрать…", self.choose)
        bottom.addWidget(self.browse)
        self.resume = button("Продолжить чат", self.launch, "primary")
        bottom.addWidget(self.resume)
        self.update_path()
        for key, fn in (("Ctrl+F", self.search.setFocus), ("F5", self.refresh),
                        ("Ctrl+N", self.add.click)):
            QShortcut(QKeySequence(key), self, activated=fn)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(30000)
        self.login_timer = QTimer(self)
        self.login_timer.timeout.connect(self.detect_login)
        self.mode.currentIndexChanged.connect(self.change_mode)
        self.refresh()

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
        self.updated.setText("Загружаю лимиты…")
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
        self.status.setText("●  Выбранный профиль" if active else self.mode.currentText())
        name = active or ("Вход не сохранён" if unknown else "Нет активного профиля")
        self.active.setText(self.active.fontMetrics().elidedText(name, Qt.ElideRight, 305))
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
        self.count.setText(f"Профили   {len(s.profiles) if s else 0}")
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
        colors = ["#bba5ff", "#8ddce3", "#f7ba94", "#96dfb0", "#efaac9"]
        for i, name in enumerate(s.profiles if s else []):
            if self.search.text().casefold() not in name.casefold():
                continue
            row = QFrame()
            row.setObjectName("row")
            block = QVBoxLayout(row)
            block.setContentsMargins(15, 11, 15, 13)
            block.setSpacing(8)
            box = line(block)
            box.setSpacing(13)
            avatar = label(name[:2].upper(), "name")
            avatar.setAlignment(Qt.AlignCenter)
            avatar.setFixedSize(38, 38)
            avatar.setStyleSheet(f"background:{colors[i % len(colors)]}; color:#191825; border-radius:19px;")
            box.addWidget(avatar)
            title = label(name, "name")
            title.setText(title.fontMetrics().elidedText(name, Qt.ElideRight, 186))
            title.setToolTip(name)
            info = QVBoxLayout()
            info.setSpacing(2)
            info.addWidget(title)
            report = self.reports.get(name, {})
            summary = quota.summary(report)
            if summary:
                info.addWidget(label(summary))
            box.addLayout(info, 1)
            if name == top:
                box.addWidget(label("Больше всего осталось", "live"))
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
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI" if WINDOWS else "Noto Sans"))
    app.setStyleSheet(STYLE)
    return app


if __name__ == "__main__":
    app = application()
    window = Window(online="--smoke-test" not in sys.argv)
    window.show()
    if "--smoke-test" in sys.argv:
        app.processEvents()
        sys.exit(0 if window.state is not None and window.isVisible() else 1)
    sys.exit(app.exec())
