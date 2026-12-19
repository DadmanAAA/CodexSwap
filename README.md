<div align="center">
  <img src="codex-swap.png" width="72" alt="">
  <h1>CodexSwap</h1>
  <p><strong>Switch Codex accounts and pick up the same local conversation.</strong></p>
  <p>Windows x64 · Linux · English / Русский · <strong>100% VibeCode</strong></p>
  <p><b>English</b> · <a href="README.ru.md">Русский</a> · <a href="https://github.com/kr1kaTF/CodexSwap/releases/latest">Latest release</a> · <a href="CHANGELOG.md">What's new</a> · <a href="SECURITY.md">Privacy</a></p>
</div>

![CodexSwap with three example profiles, remaining quotas and a pinned chat](docs/preview-en.png)

## Choose your download

| Platform | Download | Start here |
| --- | --- | --- |
| Windows · Codex Desktop | [CodexSwap.exe](https://github.com/kr1kaTF/CodexSwap/releases/latest/download/CodexSwap.exe) | Run the standalone app. No Python or terminal required. |
| Windows · GUI + CLI + CMD | [CodexSwap-Windows-x64.zip](https://github.com/kr1kaTF/CodexSwap/releases/latest/download/CodexSwap-Windows-x64.zip) | Extract all three files together. Open `CodexSwap.exe` or `CodexSwap.cmd`. |
| Linux · GUI + CLI | [CodexSwap-Linux.zip](https://github.com/kr1kaTF/CodexSwap/releases/latest/download/CodexSwap-Linux.zip) | Extract and run the [Linux installer](#linux). |

**100% VibeCode.** This independent project was built entirely through vibe coding. It handles real login data. Read [how profiles are stored](SECURITY.md) before adding accounts. Windows builds are unsigned.

## First switch

### Windows Desktop

1. Sign in to the Microsoft Store version of Codex (`OpenAI.Codex`). Finish any tasks and quit Codex, including the tray icon.
2. Open CodexSwap, select **Codex Desktop** and click **Save login**. Name this profile `main`.
3. Click **+ Add** and confirm. CodexSwap saves the current login, clears the active login file and opens Codex. Sign in to another account, return and **Save login** as `work`.
4. Quit Codex again and click **Switch** next to `main`. Check the account in the reopened Codex window. To cancel an unfinished sign-in, close Codex and switch back to a saved profile.

Use file-based ChatGPT sign-in in the default `%USERPROFILE%\.codex` directory. App versions using a different credential store may ignore a switch. For CLI mode, install [Codex CLI](https://developers.openai.com/codex/cli/) separately and run the commands below with `.\cxs.exe`.

### Linux

Install Python 3.11+, Codex CLI with `--no-daemon` support and either `uv` or `venv` + `pip`. Make sure `~/.local/bin` is on PATH.

```sh
unzip CodexSwap-Linux.zip -d CodexSwap
cd CodexSwap
./install-gui.sh
cxs --gui
```

Open **CodexSwap** from the applications menu next time. For a terminal-only installation, run `./install.sh`. Both installers provide `cxs`, Fish completions and the shortcut `cds` if available.

### CLI quick start

Exit running Codex sessions first. If you have no existing login, start with `cxs add main` instead of saving one.

```sh
cxs save main
cxs add work personal
cxs usage
cxs chats --pin
cxs work -r
```

In the newly launched Codex session, run `/status`. If it still shows the old profile, close existing clients and use `cxs work -r` or `codex --no-daemon`. A long-running server can retain its previous login.

## One local history

Use **Ctrl+J → Shared chats** to search by title or project. **Open** resumes once. **Pin** keeps that conversation selected across switches, including from another directory. Without a pin, the CLI resumes the latest chat in the selected project. Desktop tries the most recent local chat through `codex://`, subject to app support.

Only the active `auth.json` changes inside `CODEX_HOME`. Sessions, local memory, project files, skills, settings and MCP configuration stay in place. The picker reads the local SQLite index. Separate homes, WSL installations, other devices and cloud histories stay separate. The Codex sidebar may still vary by account.

> [!IMPORTANT]
> Resuming can send chat and project context through the selected account. Only use profiles authorized for that work. Shared history provides no backup.

## Night mode

For a task that may hit a usage limit, start it **inside CodexSwap**. Install Codex CLI on PATH even if you normally use Windows Desktop. Close other Codex sessions, keep the computer awake and leave CodexSwap open.

1. Choose **Night mode** next to **Shared chats**. Check the profile, chat title and project folder.
2. Enter the task or leave the field blank to continue an unfinished task. Turn on **Allow edits in the project folder** only when the task needs file changes.
3. Click **Start night mode**. The activity panel shows checks, reset times and attempts. **Stop** cancels the run. Closing the dialog while running requests cancellation.

The runner uses the selected account and chat ID throughout. It waits for a verified primary quota reset and checks again before continuing. A successful Codex reply ends the run, even if it asks a question. Review the answer in the original chat. Account changes, missing quota data and unrelated errors stop the run. The maximum is 12 hours and four waits. Sleep, quitting the program or restarting the computer can interrupt work.

In Windows CMD press **N** for a read-only run. From an interactive terminal, run `cxs --night` for the pinned or latest project chat. Use `cxs --night --chat 3 --workspace-write` to choose a specific chat and allow project edits. Read-only is the default. Press **Ctrl+C** to cancel. Review any tools and MCP servers configured for the project before unattended use.

## Quotas and shortcuts

Bars show **remaining** quota. Hover to see usage, or hover over compact percentages to see reset times. Sort by **Quota ↓** to rank profiles by the lowest remaining percentage across their primary limits. Plan, extra limits and manual resets appear when available. Switching and spending resets are always manual.

| Shortcut | Action |
| --- | --- |
| `Ctrl+K` | Search commands and profiles, or disable the short ASCII animation |
| `Ctrl+F` / `Ctrl+N` | Find a profile / add an account |
| `Ctrl+J` / `Ctrl+L` | Shared chats / compact view |
| `F5` | Refresh profiles and quotas |

<details>
<summary><b>Terminal commands and Windows menu</b></summary>

| Command | Action |
| --- | --- |
| `cxs` / `cxs list` | Interactive menu / list local profiles offline |
| `cxs 2` / `cxs work` | Switch by number or name |
| `cxs next -r` / `cxs back` | Cycle and resume / restore previous profile |
| `cxs add work --device` | Sign in with a device code where available |
| `cxs remove work` | Remove an inactive local login after confirmation |
| `cxs chats` / `cxs chats --unpin` | Pick a chat / clear the pin |
| `cxs work --chat 3` | Open chat 3 once with the work profile |
| `cxs usage work` / `cxs usage --json` | Check one profile / export quota data |
| `cxs --help` | Show all options |

In `CodexSwap.cmd`, press **1** to switch and resume, **2** to switch only, **U** for quotas, **C** for chats, **G** for the GUI and **Q** to exit.

</details>

## Language and updates

English is the default. Choose **EN ▾ → Русский** or **RU ▾ → English**. The app restarts and remembers your choice. In CMD press **L**, or run `cxs --language ru` / `cxs --language en`.

The GUI checks the latest stable GitHub Release at startup and every six hours while visible. Choose **Later** or **Update and restart**. The latter downloads the matching package, verifies its size and SHA-256 against GitHub and replaces application files. Keep the Windows app in a writable folder and close other copies first.

- **EN ▾ → Check automatically** toggles background checks. **Check for updates** runs one immediately.
- In CMD press **V**. In the terminal, use `cxs --check-update` or `cxs --update` and confirm. Reopen after installation.
- Public releases download directly without signing in to GitHub.
- Versions before 1.5 need one manual upgrade. Source checkouts use `git pull` and the installer.

## Development

On Linux, run `~/.local/share/codex-swap-gui/venv/bin/python -m unittest -v` from the checkout after installation. Run `python3 package_linux.py` to build the Linux ZIP. The [Windows workflow](https://github.com/kr1kaTF/CodexSwap/blob/main/.github/workflows/windows.yml) tests the updater, compiles both executables with PyInstaller and launches them with sample data.

Quota display and request handling were inspired by [maddada/codex-swap](https://github.com/maddada/codex-swap). This implementation uses Python and PySide6.
