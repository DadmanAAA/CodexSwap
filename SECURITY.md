# Profile data and updates · Данные профилей и обновления

[English](#english) · [Русский](#русский)

## English

CodexSwap uses file-based ChatGPT sign-in. API keys, keyring, auto and ephemeral stores are unsupported. Close Codex, IDE sessions and other instances before switching. A running client can keep the previous login in memory or write refreshed tokens.

| Location | Contents |
| --- | --- |
| `CODEX_HOME/auth.json` | Live Codex login, normally in `~/.codex` |
| `%LOCALAPPDATA%\codex-swap\<id>\profiles.dpapi` | Windows profile store protected by DPAPI for the current Windows user |
| `~/.local/share/codex-swap/<id>/profiles.json` | **Plaintext** Linux profile store, directory mode 700 and file mode 600 |

The ID depends on the local Codex home. Processes running as your user can access your logins. Never commit or sync these files. Removing a local profile does not revoke a remote session. If credentials leak, revoke the affected sessions through the account provider.

- **Chats** use the local index in read-only mode. Pinning stores a chat ID. Resuming may share conversation and project context with the selected account.
- **Quotas** are requested directly from `https://chatgpt.com/backend-api/wham/usage` with each profile's access token and account ID. The GUI fetches usage on open and refresh. Responses stay in memory. This internal endpoint may change.
- **Updates** query GitHub Releases. Private access uses the local GitHub CLI. Codex credentials and chat content are excluded from update requests. The download is checked against GitHub's SHA-256 digest. This verifies file integrity but provides no independent publisher signature. Only install releases from a repository you trust. Disable automatic checks in the language menu if needed.

Report suspected vulnerabilities privately to the repository owner. Include the app version, platform and reproduction steps using dummy accounts. Never attach credentials, raw logs or real chat data.

## Русский

CodexSwap поддерживает файловый вход ChatGPT. API-ключи и режимы keyring, auto и ephemeral не поддерживаются. Перед переключением закрой Codex, сессии IDE и другие копии программы. Работающий клиент может помнить прошлый вход или записать обновлённые токены.

| Расположение | Содержимое |
| --- | --- |
| `CODEX_HOME/auth.json` | Активный вход Codex, обычно в `~/.codex` |
| `%LOCALAPPDATA%\codex-swap\<id>\profiles.dpapi` | Хранилище Windows, защищённое DPAPI для текущего пользователя |
| `~/.local/share/codex-swap/<id>/profiles.json` | Входы Linux **открытым текстом**, права папки 700 и файла 600 |

Идентификатор зависит от каталога Codex. Процессы от твоего пользователя могут получить доступ к входам. Не добавляй эти файлы в Git или синхронизацию. Удаление локального профиля не отзывает сеанс на сервере. При утечке отзови затронутые сеансы в настройках аккаунта.

- **Чаты** читаются из локального индекса без записи. При закреплении сохраняется идентификатор чата. При продолжении контекст переписки и проекта может отправляться через выбранный аккаунт.
- **Лимиты** запрашиваются напрямую у `https://chatgpt.com/backend-api/wham/usage` с токеном и идентификатором каждого аккаунта. Окно запрашивает данные при открытии и обновлении. Ответы остаются в памяти. Внутренний API может измениться.
- **Обновления** проверяются через GitHub Releases. Для приватного доступа используется локальный GitHub CLI. Данные входа Codex и чаты в эти запросы не попадают. Сверка SHA-256 с GitHub проверяет целостность файла. Независимой подписи издателя нет. Устанавливай обновления только из доверенного репозитория. Автопроверку можно отключить в меню языка.

Сообщай об уязвимостях владельцу репозитория лично. Укажи версию программы, платформу и шаги для воспроизведения на вымышленных аккаунтах. Не прикладывай данные входа, полные журналы или настоящие чаты.
