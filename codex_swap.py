#!/usr/bin/env -S python3 -Es
"""Local ChatGPT profile switcher for Codex CLI on Linux and Windows."""
import argparse
import languages
import updates
from languages import tr
import base64
import shutil
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import tomllib
import shared_chats as chats
from uuid import UUID
from contextlib import contextmanager


WINDOWS = os.name == "nt"
if WINDOWS:
    import msvcrt
    import win32crypt
else:
    import fcntl


class Error(Exception):
    pass


def private(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    s = path.lstat()
    if not stat.S_ISDIR(s.st_mode) or (not WINDOWS and (
        s.st_uid != os.getuid() or s.st_mode & 0o077
    )):
        raise Error(tr("A private folder with permissions 700 is required — {}").format(path))
    return path


def read(path):
    if path.is_symlink():
        raise Error(tr("Symbolic links are unsupported — {}").format(path))
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def write(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".cxs-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        if WINDOWS:
            return
        directory = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextmanager
def lock(path):
    if path.is_symlink():
        raise Error(tr("Invalid lock file link."))
    fd = os.open(path, getattr(os, "O_NOFOLLOW", 0) | os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            if WINDOWS:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Error(tr("File busy. Try again when the operation finishes."))
        yield
    finally:
        os.close(fd)


def protect(data, decrypt=False):
    if not WINDOWS:
        return data
    try:
        if decrypt:
            return win32crypt.CryptUnprotectData(data, None, None, None, 1)[1]
        return win32crypt.CryptProtectData(data, "CodexSwap", None, None, None, 1)
    except Exception as exc:
        raise Error(tr("Windows could not access the profile store.")) from exc


def codex_path():
    for name in (("codex.exe", "codex.cmd") if WINDOWS else ("codex",)):
        path = shutil.which(name)
        if path:
            return os.path.abspath(path)
    raise Error(tr("Codex CLI not found. Install it and check PATH."))


def identity(auth):
    """Use local claims for matching profiles only. Codex validates the login."""
    try:
        t = auth["tokens"]
        if auth["auth_mode"] != "chatgpt" or not all(
            isinstance(t[k], str) and t[k] for k in
            ("account_id", "id_token", "access_token", "refresh_token")
        ):
            raise ValueError
        claims = json.loads(base64.urlsafe_b64decode(t["id_token"].split(".")[1] + "==="))
        subject = claims["sub"]
        if not isinstance(subject, str) or not subject:
            raise ValueError
        return subject, t["account_id"]
    except (TypeError, KeyError, ValueError, IndexError):
        raise Error(tr("Sign in to ChatGPT with codex login first."))


COMMANDS = ("list", "add", "save", "use", "next", "back", "remove", "names")


def check_name(name):
    if not re.fullmatch(r"[\w][\w.-]{0,39}", name) or name.isdecimal() or name in (*COMMANDS, "q"):
        raise Error(tr("Pick a name up to 40 characters, like work2. Numbers and commands are reserved."))


def login(device, vault, runner=subprocess.run):
    with tempfile.TemporaryDirectory(dir=vault, prefix="login-") as tmp:
        cmd = [codex_path(), "login"]
        if device:
            cmd.append("--device-auth")
        env = dict(os.environ, CODEX_HOME=tmp)
        for key in ("CODEX_API_KEY", "OPENAI_API_KEY", "CODEX_ACCESS_TOKEN"):
            env.pop(key, None)
        result = runner(cmd, env=env, cwd=tmp)
        data = read(Path(tmp) / "auth.json")
        if result.returncode or not data:
            raise Error(tr("Sign-in incomplete. Your current login is unchanged."))
        auth = json.loads(data)
        identity(auth)
        return auth


class Switcher:
    def __init__(self, *, output=None):
        self.output = output or (lambda *args, **kwargs: None)
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        config = tomllib.loads((read(home / "config.toml") or b"").decode())
        if config.get("cli_auth_credentials_store", "file") != "file":
            raise Error(tr("Only cli_auth_credentials_store = \"file\" is supported."))
        key = hashlib.sha256(os.fsencode(home)).hexdigest()[:20]
        base = Path(os.environ["LOCALAPPDATA"]) if WINDOWS else Path.home() / ".local/share"
        self.vault = private(private(base / "codex-swap") / key)
        self.db = self.vault / ("profiles.dpapi" if WINDOWS else "profiles.json")
        self.path = home / "auth.json"
        self.raw = read(self.path)
        self.current = json.loads(self.raw) if self.raw is not None else None
        self.snapshot = read(self.db)
        state = json.loads(protect(self.snapshot, decrypt=True)) if self.snapshot is not None else {"profiles": {}}
        self.profiles = state["profiles"]
        self.previous = state.get("previous")
        self.active = None
        current_id = identity(self.current) if self.raw is not None else None
        for name, auth in self.profiles.items():
            check_name(name)
            if identity(auth) == current_id:
                self.active = name

    def commit(self, target=None):
        with lock(self.vault / "lock"), lock(self.path.with_name("auth.json.lock")):
            if read(self.path) != self.raw or read(self.db) != self.snapshot:
                raise Error(tr("The login or profile list changed. Reopen cxs."))
            # Capture rotated tokens before touching the live file.
            if self.active:
                self.profiles[self.active] = self.current
            if target:
                if self.current and not self.active:
                    raise Error(tr("Save your current login first — cxs save name"))
                self.previous = self.active
            state = {"profiles": self.profiles, "previous": self.previous}
            write(self.db, protect(json.dumps(state).encode()))
            if target:
                write(self.path, json.dumps(self.profiles[target]).encode())

    def pinned_id(self):
        raw = read(self.vault / "shared-chat")
        if not raw:
            return ""
        try:
            return str(UUID(raw.decode("ascii")))
        except ValueError:
            raise chats.HistoryError(tr("Unpin the chat with cds chats --unpin."))

    def pin_chat(self, chat):
        path = self.vault / "shared-chat"
        if chat:
            write(path, chat.id.encode("ascii"))
        else:
            path.unlink(missing_ok=True)

    def preferred_chat(self, project=None):
        pinned = self.pinned_id()
        if pinned:
            return chats.select(chats.history(self.path.parent), pinned)
        return chats.latest(self.path.parent, project)

    def credentials(self):
        # The live file may have rotated since this account was saved.
        return {k: self.current if k == self.active else v for k, v in self.profiles.items()}

    def show(self):
        self.output(tr("Selected profile  ·  ") + (self.active or (tr("unsaved login") if self.current else tr("signed out"))))
        for i, name in enumerate(self.profiles, 1):
            self.output(f" {'●' if name == self.active else ' '} {i:>2}  {name}")
        if self.current and not self.active:
            self.output(tr("Save current login — cxs save name"))
        if len(self.profiles) < 2:
            self.output(tr("Add an account — cxs add name"))

    def resolve(self, name):
        if name.isdecimal() and 1 <= int(name) <= len(self.profiles):
            return list(self.profiles)[int(name) - 1]
        if name not in self.profiles:
            raise Error(tr("Unknown profile. Run cxs list to see your profiles."))
        return name

    def add(self, name, device, save, runner=subprocess.run):
        check_name(name)
        if name in ("usage", "chats") and name not in self.profiles:
            raise Error(tr("This name is reserved for a command."))
        if save and not self.current:
            raise Error(tr("No current login. Run cxs add name"))
        if not save and name == self.active:
            raise Error(tr("To refresh your active profile, run codex login and cxs save ") + name)
        if not save:
            self.output(tr("Signing in to {}. Choose your account in the browser.").format(name), flush=True)
        auth = self.current if save else login(device, self.vault, runner)
        for other, value in self.profiles.items():
            if identity(value) == identity(auth) and other != name:
                raise Error(tr("This account is already saved as {}. Choose another in the browser.").format(other))
            if other == name and identity(value) != identity(auth):
                raise Error(tr("Another account already uses this name."))
        self.profiles[name] = auth
        self.commit()
        self.output(tr("Saved {}. To switch, run cxs {}").format(name, name))

    def switch(self, name):
        if name == "next":
            names = list(self.profiles)
            if not names or (self.active and len(names) == 1):
                raise Error(tr("Add another account — cxs add name"))
            name = names[(names.index(self.active) + 1) % len(names)] if self.active else names[0]
        elif name == "back":
            if self.previous not in self.profiles:
                raise Error(tr("No previous profile."))
            name = self.previous
        name = self.resolve(name)
        if name != self.active:
            self.commit(name)
        self.output(tr("Selected profile  ·  {}").format(name), flush=True)

    def remove(self, name, confirmed=False):
        name = self.resolve(name)
        if name == self.active:
            raise Error(tr("Switch to another profile first."))
        if not confirmed and input(tr("Remove local login {}? [y/N] ").format(name)).strip().lower() not in ("y", "д"):
            return
        del self.profiles[name]
        if self.previous == name:
            self.previous = None
        self.commit()
        self.output(tr("Removed {}").format(name))


def resume_command(chat=None):
    # The shared server may still hold the login from before the profile switch.
    return [codex_path(), "--no-daemon", "resume", chat.id if chat else "--last"]


def resume_chat(chat):
    cmd = resume_command(chat)
    if chat:
        os.chdir(chat.folder())
    if WINDOWS:
        sys.exit(subprocess.run(cmd).returncode)
    os.execv(cmd[0], cmd)


def pick_chat(home, value=None):
    items = chats.history(home)
    if not items:
        raise Error(tr("No local chats found."))
    if not value:
        for index, c in enumerate(items, 1):
            print(f"{index:>3}  {c.date}  {chats.clean(Path(c.project).name)}  ·  {c.title[:80]}")
        if not sys.stdin.isatty():
            return None
        value = input(tr("Chat number or Enter to cancel  › ")).strip()
        if not value:
            return None
    return chats.select(items, value)


def main():
    parser = argparse.ArgumentParser(
        prog="cxs", description=tr("Switch local Codex profiles. Run without arguments for the menu."),
        epilog="cxs add work  ·  cxs 2  ·  cxs next -r  ·  cxs back  ·  cxs save main")
    parser.add_argument("action", nargs="?", help=tr("name, number, chats, usage or ") + ", ".join(COMMANDS[:-1]))
    parser.add_argument("names", nargs="*", help=tr("profile name, multiple names supported for add"))
    parser.add_argument("--json", action="store_true", help=tr("print usage as JSON"))
    pin = parser.add_mutually_exclusive_group()
    pin.add_argument("--pin", action="store_true", help=tr("pin a shared chat across all profiles"))
    pin.add_argument("--unpin", action="store_true", help=tr("unpin the shared chat"))
    parser.add_argument("--chat", metavar="ID", help=tr("open a shared chat by number or UUID"))
    parser.add_argument("--continue-chat", action="store_true", help=tr("resume without switching profiles"))
    parser.add_argument("--gui", action="store_true", help=tr("open the CodexSwap window"))
    parser.add_argument("-r", "--resume", action="store_true", help=tr("resume the latest project chat"))
    parser.add_argument("--device", action="store_true", help=tr("use a device code for add"))
    parser.add_argument("--version", action="version", version="CodexSwap " + updates.VERSION)
    special = parser.add_mutually_exclusive_group()
    special.add_argument("--language", choices=("en", "ru"), help=tr("set the interface language"))
    special.add_argument("--check-update", action="store_true", help=tr("check for a new stable release"))
    special.add_argument("--update", action="store_true", help=tr("offer to install the latest release"))
    args = parser.parse_args()
    if args.language:
        languages.set_language(args.language)
        print(tr("Language saved."))
        return
    if args.check_update or args.update:
        if args.action:
            parser.error(tr("Use this option on its own."))
        print(tr("Checking GitHub Releases…"), flush=True)
        release = updates.check()
        if not release:
            print(tr("You have the latest version."))
            return
        print(tr("CodexSwap {} is available").format(release.version))
        if args.update and input(tr("Install this update? [y/N] ")).strip().casefold() in ("y", "д"):
            print(tr("Downloading and verifying the update…"), flush=True)
            updates.install(release)
            print(tr("Update prepared. Reopen CodexSwap after installation."))
        return
    if (args.pin or args.unpin) and args.action != "chats":
        parser.error(tr("--pin and --unpin require chats"))
    if args.continue_chat:
        resume_chat(Switcher().preferred_chat(Path.cwd()))
        return
    if args.gui:
        if WINDOWS:
            gui = Path(sys.executable).with_name("CodexSwap.exe")
            if not gui.is_file():
                raise Error(tr("Place CodexSwap.exe next to cxs.exe."))
            subprocess.Popen([str(gui)])
            return
        gui = Path.home() / ".local/bin/codex-swap"
        if not gui.is_file():
            raise Error(tr("Run ./install-gui.sh first"))
        os.execv(gui, [str(gui)])
    action = args.action
    name = args.names[0] if args.names else None
    if args.json and action != "usage":
        parser.error(tr("--json requires usage"))
    if len(args.names) > 1 and action != "add":
        parser.error(tr("only add accepts multiple names"))
    if args.device and action != "add":
        parser.error(tr("--device requires add"))
    if name and action not in ("add", "save", "use", "remove", "usage", "chats"):
        parser.error(tr("unexpected argument"))
    if (args.resume or args.chat) and action in ("list", "names", "save", "add", "remove", "usage", "chats"):
        parser.error(tr("-r requires a profile switch"))
    s = Switcher(output=print)
    if action == "chats" or (args.chat and not action):
        if args.unpin:
            s.pin_chat(None)
            print(tr("Chat unpinned."))
            return
        selected = pick_chat(s.path.parent, name or args.chat)
        if selected and args.pin:
            s.pin_chat(selected)
            print(tr("Pinned shared chat — ") + selected.title)
        elif selected:
            resume_chat(selected)
        return
    if action == "usage":
        import quota
        profiles = s.credentials()
        if name:
            key = s.resolve(name)
            profiles = {key: profiles[key]}
        reports = quota.snapshots(profiles)
        if args.json:
            print(json.dumps(reports, ensure_ascii=False))
            return
        if not reports:
            raise Error(tr("No profiles. Save your current login first."))
        print(tr("Remaining quota  ·  reset time"))
        for key, report in reports.items():
            print(f"\n{'●' if key == s.active else ' '} {key}  {quota.summary(report)}")
            for line in quota.lines(report):
                print("    " + line)
        top = quota.best(reports)
        if len(reports) > 1 and top:
            print(tr("\nMost remaining quota — {}").format(top))
        return
    if not action:
        s.show()
        if not sys.stdin.isatty():
            return
        choice = input(tr("Number or name · + add · Enter next · q quit  › ")).strip()
        if choice == "q":
            return
        action = "add" if choice == "+" else choice or "next"
    if action in ("add", "save", "use", "remove") and not name:
        name = input(tr("Profile name  › ")).strip()
    if action == "list":
        s.show()
    elif action == "names":
        for key in s.profiles:
            print(key)
    elif action in ("add", "save"):
        names = args.names or [name]
        for profile in names:
            check_name(profile)
        if len(set(names)) != len(names):
            raise Error(tr("Names must be unique."))
        for i, profile in enumerate(names):
            if i:
                s = Switcher(output=print)
            s.add(profile, args.device, action == "save")
    elif action == "remove":
        s.remove(name)
    else:
        # Resolve the chat before switching so the new account cannot change the selection.
        selected = None
        if args.chat:
            selected = pick_chat(s.path.parent, args.chat)
            if selected:
                selected.folder()
        elif args.resume:
            selected = s.preferred_chat(Path.cwd())
            if selected:
                selected.folder()
        s.switch(name if action == "use" else action)
        if args.resume or selected:
            resume_chat(selected)


if __name__ == "__main__":
    if WINDOWS:
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            if stream is not None:
                stream.reconfigure(encoding="utf-8")
    try:
        main()
    except (Error, chats.HistoryError, updates.UpdateError) as exc:
        sys.exit(f"cxs — {exc}")
    except OSError as exc:
        sys.exit(f"cxs — {exc.strerror} ({exc.filename})")
    except (ValueError, KeyError, TypeError, AttributeError):
        sys.exit(tr("cxs — check the format of config, profiles and auth.json."))
    except (KeyboardInterrupt, EOFError):
        sys.exit(130)
