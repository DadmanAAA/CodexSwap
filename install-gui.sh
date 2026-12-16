#!/bin/sh
set -eu
cd "$(dirname "$0")"
base="$HOME/.local/share/codex-swap-gui"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
bin="$HOME/.local/bin"
mkdir -p "$base" "$apps" "$bin"
if command -v uv >/dev/null; then
    if [ ! -x "$base/venv/bin/python" ]; then
        uv venv --python 3.13 "$base/venv"
    fi
    uv pip install --python "$base/venv/bin/python" -r requirements.txt
else
    python3 -m venv "$base/venv"
    "$base/venv/bin/python" -m pip install -r requirements.txt
fi
./install.sh
install -m 644 codex-swap.png console_ui.py gui.py codex_swap.py desktop.py shared_chats.py quota.py "$base/"
cat > "$bin/codex-swap" <<'LAUNCH'
#!/bin/sh
base="$HOME/.local/share/codex-swap-gui"
exec "$base/venv/bin/python" -Es "$base/gui.py" "$@"
LAUNCH
chmod 755 "$bin/codex-swap"
cat > "$apps/codex-swap.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=CodexSwap
Comment=Переключение профилей Codex CLI
Exec="$bin/codex-swap"
Icon=$base/codex-swap.png
Terminal=false
Categories=Development;
StartupWMClass=CodexSwap
DESKTOP
echo 'Открой CodexSwap в меню приложений или выполни cds --gui'
