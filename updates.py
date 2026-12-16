"""Install stable GitHub Releases after explicit consent, outside the Codex home."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

from languages import tr

VERSION = "1.5.0"
REPO = "DadmanAAA/CodexSwap"
RELEASES = f"https://github.com/{REPO}/releases/latest"
API = f"repos/{REPO}/releases"
LINUX = "CodexSwap-Linux.zip"
BUNDLE = "CodexSwap-Windows-x64.zip"
EXE = "CodexSwap.exe"
CLI_FILES = ("codex_swap.py", "shared_chats.py", "quota.py", "languages.py", "updates.py")
GUI_FILES = CLI_FILES + ("console_ui.py", "gui.py", "desktop.py", "codex-swap.png")
WIN_FILES = (EXE, "cxs.exe", "CodexSwap.cmd")
MAX_BYTES = 160 * 1024 * 1024
WINDOWS = os.name == "nt"


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    asset: str
    asset_id: int
    digest: str
    size: int
    private: bool


def version_tuple(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v?\d{1,6}\.\d{1,6}\.\d{1,6}", tag):
        raise UpdateError(tr("Invalid release version."))
    return tuple(map(int, tag.removeprefix("v").split(".")))


def asset_name():
    if not WINDOWS:
        return LINUX
    path = Path(sys.executable)
    if path.name.lower() == "cxs.exe" or (
        path.name.lower() == EXE.lower() and
        all((path.parent / name).is_file() for name in WIN_FILES)
    ):
        return BUNDLE
    return EXE


def private_api(path, output=None):
    if WINDOWS:
        # Never search the current working directory implicitly.
        gh = next((str(Path(folder) / "gh.exe") for folder in os.get_exec_path()
                   if Path(folder).is_absolute() and (Path(folder) / "gh.exe").is_file()), None)
    else:
        gh = shutil.which("gh")
    if gh:
        command = [gh, "api", "--hostname", "github.com", path]
        if output is not None:
            command.extend(["-H", "Accept: application/octet-stream"])
        result = subprocess.run(
            command, stdout=output if output is not None else subprocess.PIPE,
            stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            cwd=Path.home(), timeout=180 if output is not None else 15,
            creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0,
        )
        if result.returncode == 0:
            return result.stdout
    raise UpdateError(tr("GitHub release unavailable. For a private repository, sign in with gh auth login."))


def public_api(path, binary=False):
    request = urllib.request.Request("https://api.github.com/" + path, headers={
        "User-Agent": "CodexSwap/" + VERSION,
        "Accept": "application/octet-stream" if binary else "application/vnd.github+json",
    })
    return urllib.request.urlopen(request, timeout=30 if binary else 10)


def check():
    private = False
    path = API + "/latest"
    try:
        try:
            with public_api(path) as response:
                raw = response.read(2**20)
        except urllib.error.HTTPError as error:
            if error.code not in (403, 404, 429):
                raise
            private = True
            raw = private_api(path)
        data = json.loads(raw)
        tag = data["tag_name"]
        if data.get("draft") or data.get("prerelease") or version_tuple(tag) <= version_tuple(VERSION):
            return None
        name = asset_name()
        for asset in data["assets"]:
            if asset["name"] != name or asset.get("state") != "uploaded":
                continue
            digest = asset.get("digest") or ""
            size, key = asset["size"], asset["id"]
            if (not re.fullmatch("sha256:[a-f0-9]{64}", digest)
                    or type(size) is not int or not 0 < size <= MAX_BYTES
                    or type(key) is not int or key < 1):
                raise UpdateError(tr("Invalid release file or missing SHA-256."))
            return Release(tag.lstrip("v"), name, key, digest[7:], size, private)
        raise UpdateError(tr("This release has no compatible download."))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError) as exc:
        raise UpdateError(tr("Could not check GitHub Releases. Try again later.")) from exc


def download(release, path):
    endpoint = API + "/assets/" + str(release.asset_id)
    with path.open("xb") as dest:
        if release.private:
            private_api(endpoint, dest)
        else:
            with public_api(endpoint, binary=True) as response:
                while chunk := response.read(256 * 1024):
                    if dest.tell() + len(chunk) > release.size:
                        raise UpdateError(tr("Update verification failed."))
                    dest.write(chunk)
    with path.open("rb") as stream:
        if path.stat().st_size != release.size or hashlib.file_digest(stream, "sha256").hexdigest() != release.digest:
            raise UpdateError(tr("Update verification failed."))


def extract(source, stage, names):
    # No paths, links or executable install scripts from the archive are extracted.
    with zipfile.ZipFile(source) as archive:
        if sum(i.file_size for i in archive.infolist()) > MAX_BYTES:
            raise UpdateError(tr("Invalid update archive."))
        for name in names:
            if archive.namelist().count(name) != 1:
                raise UpdateError(tr("Invalid update archive."))
            with archive.open(name) as src, (stage / name).open("xb") as dest:
                shutil.copyfileobj(src, dest)


def linux_install(stage):
    cli = Path.home() / ".local/lib/codex-swap"
    gui = Path.home() / ".local/share/codex-swap-gui"
    targets = [(cli, CLI_FILES), (gui, GUI_FILES)]
    if Path(__file__).resolve().parent not in (cli.resolve(), gui.resolve()):
        raise UpdateError(tr("Run the installed app to update. Source checkouts use git pull."))
    for name in GUI_FILES:
        if name.endswith(".py"):
            compile((stage / name).read_bytes(), name, "exec")
    saved = []
    try:
        for folder, names in targets:
            if not (folder / "codex_swap.py").is_file():
                continue
            for name in names:
                target = folder / name
                if target.is_symlink():
                    raise UpdateError(tr("Cannot update a symbolic link."))
                previous = target.read_bytes() if target.exists() else None
                with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
                    tmp.write((stage / name).read_bytes())
                try:
                    os.replace(tmp.name, target)
                finally:
                    Path(tmp.name).unlink(missing_ok=True)
                saved.append((target, previous))
    except Exception:
        for target, previous in reversed(saved):
            if previous is None:
                target.unlink(missing_ok=True)
            else:
                target.write_bytes(previous)
        raise


# A frozen EXE cannot replace itself. Use a fixed local script, never release text.
WINDOWS_REPLACE = r"""
$ErrorActionPreference = 'Stop'
$root = $env:CXS_UPDATE_DIR
$dest = [IO.Path]::GetDirectoryName($env:CXS_CURRENT)
$installed = @()
try {
    $items = Get-Content -LiteralPath (Join-Path $root 'manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($item in $items) {
        $src = Join-Path $root $item.name
        $target = Join-Path $dest $item.target
        $backup = Join-Path $root ($item.name + '.previous')
        $sha = [Security.Cryptography.SHA256]::Create()
        $stream = [IO.File]::OpenRead($src)
        try {
            $hash = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '')
        } finally {
            $stream.Dispose()
            $sha.Dispose()
        }
        if ($hash -ne $item.digest) { throw 'Digest' }
        for ($i=0; ; $i++) {
            try {
                [IO.File]::Replace($src, $target, $backup)
                break
            } catch {
                if ($i -ge 80) { throw }
                Start-Sleep -Milliseconds 250
            }
        }
        $installed += $item
    }
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    [array]::Reverse($installed)
    foreach ($item in $installed) {
        [IO.File]::Replace((Join-Path $root ($item.name + '.previous')), (Join-Path $dest $item.target), (Join-Path $root ($item.name + '.failed')))
    }
    if ($env:CXS_RESTART -eq '1') {
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show($env:CXS_FAILED, 'CodexSwap')
    }
    exit 1
}
Remove-Item -LiteralPath $root -Recurse -Force
if ($env:CXS_RESTART -eq '1') { Start-Process -FilePath $env:CXS_CURRENT }
"""


def windows_install(stage, exe, bundle, restart, *, stderr=subprocess.DEVNULL):
    names = WIN_FILES if bundle else (EXE,)
    manifest = []
    for name in names:
        target = exe if not bundle else exe.parent / name
        if not target.is_file() or target.is_symlink():
            raise UpdateError(tr("Keep the three Windows bundle files together."))
        with (stage / name).open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        manifest.append({"name": name, "target": target.name, "digest": digest})
    (stage / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1", CXS_UPDATE_DIR=str(stage), CXS_CURRENT=str(exe),
               CXS_RESTART=str(int(restart)), CXS_FAILED=tr("Update failed. Close all copies and try again."))
    return subprocess.Popen([str(powershell), "-NoProfile", "-NonInteractive", "-Command", WINDOWS_REPLACE],
                            env=env, cwd=exe.parent, creationflags=subprocess.CREATE_NO_WINDOW,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=stderr)


def install(release, restart=False):
    if release.asset != asset_name() or version_tuple(release.version) <= version_tuple(VERSION):
        raise UpdateError(tr("Invalid release version."))
    if WINDOWS and not getattr(sys, "frozen", False):
        raise UpdateError(tr("Run the installed app to update. Source checkouts use git pull."))
    exe = Path(sys.executable)
    try:
        stage = Path(tempfile.mkdtemp(prefix=".codexswap-", dir=exe.parent if WINDOWS else None))
    except OSError as exc:
        raise UpdateError(tr("Update failed. Close all copies and try again.")) from exc
    cleanup = True
    try:
        archive = stage / "download"
        download(release, archive)
        if release.asset == EXE:
            archive.rename(stage / EXE)
        else:
            extract(archive, stage, WIN_FILES if WINDOWS else GUI_FILES)
        if WINDOWS:
            windows_install(stage, exe, release.asset == BUNDLE, restart)
            cleanup = False
        else:
            linux_install(stage)
    except (OSError, zipfile.BadZipFile, subprocess.SubprocessError, SyntaxError) as exc:
        raise UpdateError(tr("Update failed. Close all copies and try again.")) from exc
    finally:
        if cleanup:
            shutil.rmtree(stage, ignore_errors=True)
