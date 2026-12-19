# Changelog · История изменений

## [1.6.0](https://github.com/kr1kaTF/CodexSwap/releases/tag/v1.6.0) · 2026-12-19

### English

- **Night mode** runs a task in an existing local chat on the selected account. After confirmed quota exhaustion it waits for the reset, rechecks quota and resumes the same chat.
- Install Codex CLI and open **Night mode** next to **Shared chats**, or run `cxs --night`. Project edits require explicit opt-in. The session stops after a successful reply, an unrelated error, cancellation or 12 hours.
- Updated the GitHub download and update links after the repository moved.

### Русский

- **Ночной режим** запускает задачу в существующем локальном чате на выбранном аккаунте. Когда основной лимит исчерпан, программа дожидается сброса, проверяет остаток и продолжает тот же чат.
- Установи Codex CLI и открой **Ночной режим** рядом с кнопкой **Общие чаты** или выполни `cxs --night`. Изменения в проекте включаются отдельно. Запуск завершается после успешного ответа, другой ошибки, отмены или через 12 часов.
- Обновлены ссылки для загрузки и проверки обновлений после переезда репозитория.

## [1.5.0](https://github.com/kr1kaTF/CodexSwap/releases/tag/v1.5.0) · 2026-12-16

### English

- English is the default across the GUI, CLI and Windows menu. Choose **EN ▾ → Русский** or press **L** in CMD. Your choice is saved.
- The GUI offers stable GitHub Releases on startup and every six hours while visible. Choose **Later** or **Update and restart**. Each download is checked for size and SHA-256.
- Check manually with **V** in CMD or `cxs --check-update`. Use `cxs --update` to install after confirmation.
- Linux now has a dedicated ZIP with installers for the GUI and CLI.

### Русский

- По умолчанию окно, CLI и меню Windows открываются на английском. Выбери **EN ▾ → Русский** или нажми **L** в CMD. Выбор сохраняется.
- При запуске и каждые шесть часов, пока окно видно, программа предлагает новые стабильные релизы GitHub. Выбери **Позже** или **Обновить и перезапустить**. Перед установкой проверяются размер и SHA-256.
- Для ручной проверки нажми **V** в CMD или выполни `cxs --check-update`. Команда `cxs --update` устанавливает обновление после подтверждения.
- Для Linux появился отдельный ZIP с установщиками окна и CLI.
