#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 -I -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else "Python 3.11+ required")'
command -v codex >/dev/null || { echo "Codex CLI not found" >&2; exit 1; }
bin="$HOME/.local/bin"
fishdir="${XDG_CONFIG_HOME:-$HOME/.config}/fish/completions"
mkdir -p "$bin"
lib="$HOME/.local/lib/codex-swap"
mkdir -p "$lib"
install -m 644 languages.py updates.py codex_swap.py shared_chats.py quota.py "$lib/"
cat > "$bin/cxs" <<'LAUNCH'
#!/bin/sh
exec python3 -Es "$HOME/.local/lib/codex-swap/codex_swap.py" "$@"
LAUNCH
chmod 755 "$bin/cxs"
if [ ! -e "$bin/cds" ] && [ ! -L "$bin/cds" ] && ! command -v cds >/dev/null; then
    ln -s cxs "$bin/cds"
fi
if command -v fish >/dev/null; then
    mkdir -p "$fishdir"
    install -m 644 cxs.fish "$fishdir/cxs.fish"
    if [ "$(readlink "$bin/cds" || true)" = cxs ] && [ ! -e "$fishdir/cds.fish" ] && [ ! -L "$fishdir/cds.fish" ]; then
        printf '%s\n' 'complete -c cds -w cxs' > "$fishdir/cds.fish"
    fi
fi
echo "Installed $bin/cxs"
