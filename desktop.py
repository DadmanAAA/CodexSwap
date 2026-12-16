"""Native Windows Store activation. This module never starts a Codex CLI."""
import ctypes
from languages import tr
import os
from pathlib import Path

from codex_swap import Error, WINDOWS, read, write, lock, protect
import json

FAMILY = "OpenAI.Codex_2p2nqsd0c76g0"
SHELL_ID = "shell:AppsFolder\\" + FAMILY + "!App"


def installed():
    if not WINDOWS:
        return False
    count, size = ctypes.c_uint32(), ctypes.c_uint32()
    result = ctypes.windll.kernel32.GetPackagesByPackageFamily(
        FAMILY, ctypes.byref(count), None, ctypes.byref(size), None)
    return result in (0, 122) and count.value > 0


def running():
    import win32api
    import win32process
    import pywintypes
    kernel = ctypes.windll.kernel32
    for pid in win32process.EnumProcesses():
        if not pid:
            continue
        try:
            process = win32api.OpenProcess(0x1000, False, pid)  # Query limited information
        except pywintypes.error:
            continue
        try:
            family = ctypes.create_unicode_buffer(128)
            size = ctypes.c_uint32(len(family))
            result = kernel.GetPackageFamilyName(
                ctypes.c_void_p(int(process)), ctypes.byref(size), family)
            if result == 0 and family.value == FAMILY:
                return True
        finally:
            process.Close()
    return False


def check(state, *, closed=True):
    if not installed():
        raise Error(tr("Microsoft Store app not found (OpenAI.Codex)."))
    if state.path.parent != (Path.home() / ".codex").resolve():
        raise Error(tr("The app requires the default Windows folder %USERPROFILE%\\.codex. Check CODEX_HOME."))
    if closed and running():
        raise Error(tr("Finish running tasks and quit Codex Desktop, including the tray icon. Then try again."))


def open_app(chat=None):
    try:
        os.startfile(f"codex://threads/{chat.id}" if chat else SHELL_ID)
    except OSError as exc:
        if chat:
            open_app()
            raise Error(tr("Windows could not open the chat link. Select it in Codex.")) from exc
        raise Error(tr("Windows could not open Codex Desktop. Try launching from Start.")) from exc


def switch_and_open(state, name, chat=None):
    check(state)
    state.switch(name)
    try:
        open_app(chat)
    except Error as exc:
        raise Error(tr("Profile changed. ") + str(exc)) from exc


def begin_login(state):
    """Start the Store sign-in screen after preserving the current file in the vault."""
    check(state)
    if state.current and not state.active:
        raise Error(tr("Save the current login first."))
    if not state.current:
        open_app()
        return
    state.commit()
    with lock(state.vault / "lock"), lock(state.path.with_name("auth.json.lock")):
        saved = json.loads(protect(read(state.db), decrypt=True))
        if (saved["profiles"].get(state.active) != state.current or
                read(state.path) != state.raw):
            raise Error(tr("Login changed. Click Refresh and try again."))
        state.path.unlink()
        try:
            open_app()
        except Error:
            if read(state.path) is None:
                write(state.path, state.raw)
            raise
