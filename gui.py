"""CodexSwap desktop client."""
from functools import partial
import os
from pathlib import Path
import shutil
import subprocess
import sys

from PySide6.QtCore import Qt, QSettings, QThread, Signal
from PySide6.QtGui import QFont, QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QWidget, QScrollArea, QFileDialog, QMenu, QMessageBox, QCheckBox, QFrame,
)
from codex_swap import Error, Switcher, WINDOWS, codex_path, check_name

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
QPushButton, QLineEdit, QMenu {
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


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle("CodexSwap")
        self.resize(760, 680)
        self.setMinimumSize(680, 530)
        self.settings = QSettings("CodexSwap", "Desktop")
        self.project = self.settings.value("project", str(Path.cwd()))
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
        head.addWidget(button("Обновить", self.refresh, "quiet"))
        self.add = button("＋  Добавить", self.prompt, "primary")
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
        self.note = label("", "notice")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedHeight(1)
        layout.addWidget(divider)
        bottom = line(layout)
        info = QVBoxLayout()
        info.addWidget(label("Папка проекта"))
        self.path = label("", "name")
        info.addWidget(self.path)
        bottom.addLayout(info, 1)
        bottom.addWidget(button("Выбрать…", self.choose))
        self.resume = button("Продолжить чат", self.launch, "primary")
        bottom.addWidget(self.resume)
        self.update_path()
        for key, fn in (("Ctrl+F", self.search.setFocus), ("F5", self.refresh),
                        ("Ctrl+N", self.add.click)):
            QShortcut(QKeySequence(key), self, activated=fn)
        self.refresh()

    def update_path(self):
        self.path.setText(self.path.fontMetrics().elidedText(self.project, Qt.ElideMiddle, 295))
        self.path.setToolTip(self.project)

    def choose(self):
        path = QFileDialog.getExistingDirectory(self, "Выбери проект", self.project)
        if path:
            self.project = path
            self.settings.setValue("project", path)
            self.update_path()

    def launch(self):
        try:
            if not Path(self.project).is_dir():
                raise Error("Выбери существующую папку проекта.")
            if Switcher().active != self.state.active:
                raise Error("Аккаунт изменился. Проверь выбранный профиль.")
            terminal([codex_path(), "resume", "--last"], cwd=self.project)
        except (Error, OSError) as exc:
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
        self.status.setText("●  Активный профиль" if active else "Codex CLI")
        name = active or ("Вход не сохранён" if unknown else "Нет активного профиля")
        self.active.setText(self.active.fontMetrics().elidedText(name, Qt.ElideRight, 305))
        self.active.setToolTip(name)
        self.save.setVisible(unknown)
        self.back.setVisible(not unknown)
        self.next.setVisible(not unknown)
        self.next.setEnabled(bool(s and len(s.profiles) > int(bool(active))))
        self.back.setEnabled(bool(s and s.previous in s.profiles and s.previous != active))
        self.add.setEnabled(bool(s))
        self.resume.setEnabled(bool(active))
        self.note.setText(message)
        self.note.setVisible(bool(message))
        self.count.setText(f"Профили   {len(s.profiles) if s else 0}")
        self.rows()

    def rows(self):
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
            box = QHBoxLayout(row)
            box.setContentsMargins(14, 11, 12, 11)
            box.setSpacing(13)
            avatar = label(name[:2].upper(), "name")
            avatar.setAlignment(Qt.AlignCenter)
            avatar.setFixedSize(38, 38)
            avatar.setStyleSheet(f"background:{colors[i % len(colors)]}; color:#191825; border-radius:19px;")
            box.addWidget(avatar)
            title = label(name, "name")
            title.setText(title.fontMetrics().elidedText(name, Qt.ElideRight, 310))
            title.setToolTip(name)
            box.addWidget(title, 1)
            if name == s.active:
                box.addWidget(label("●  Активен   ", "live"))
            else:
                switch = button("Переключить", partial(self.switch, name))
                switch.setEnabled(not s.current or bool(s.active))
                box.addWidget(switch)
                more = button("•••", partial(self.menu, name), "quiet")
                more.setToolTip("Повторный вход или удаление")
                box.addWidget(more)
            layout.addWidget(row)
        if not layout.count():
            text = "Профили не найдены" if self.search.text() else "Сохрани текущий вход или добавь аккаунт"
            empty = label(text)
            empty.setAlignment(Qt.AlignCenter)
            layout.addWidget(empty, 1)
        else:
            layout.addStretch()
        self.scroll.setWidget(panel)

    def menu(self, name):
        from PySide6.QtGui import QCursor
        menu = QMenu(self)
        renew = menu.addAction("Войти заново")
        remove = menu.addAction("Удалить профиль")
        selected = menu.exec(QCursor.pos())
        if selected == renew:
            self.prompt(False, name)
        elif selected == remove and QMessageBox.question(
            self, "Удалить профиль", f"Удалить сохранённый вход «{name}» с этого устройства?"
        ) == QMessageBox.Yes:
            self.perform(lambda: self.state.remove(name, confirmed=True))
        menu.deleteLater()

    def perform(self, fn):
        try:
            fn()
        except (Error, OSError) as exc:
            self.refresh(str(exc))
        else:
            self.search.clear()
            self.refresh()

    def switch(self, name):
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
        field = QLineEdit(existing or ("main" if save else ""))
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
    window = Window()
    window.show()
    if "--smoke-test" in sys.argv:
        app.processEvents()
        sys.exit(0 if window.state is not None and window.isVisible() else 1)
    sys.exit(app.exec())
