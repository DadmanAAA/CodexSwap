@echo off
setlocal EnableExtensions DisableDelayedExpansion
for /f "tokens=2 delims=:" %%C in ('chcp') do set "oldcp=%%C"
chcp 65001 >nul
set "tool=%~dp0cxs.exe"
set "PYTHONUTF8=1"
set "NoDefaultCurrentDirectoryInExePath=1"
if not exist "%tool%" (
    echo Extract CodexSwap.cmd and cxs.exe to the same folder.
    echo Распакуй CodexSwap.cmd и cxs.exe в одну папку.
    pause
    exit /b 1
)
title CodexSwap
:menu
cls
set "lang=en"
if exist "%LOCALAPPDATA%\codex-swap\language" (
    "%SystemRoot%\System32\findstr.exe" /x "ru" "%LOCALAPPDATA%\codex-swap\language" >nul && set "lang=ru"
)
echo.
echo    CODEX SWAP    /    ChatGPT
echo    ==========================================================
echo.
"%tool%" list
echo.
echo    ----------------------------------------------------------
if /i "%lang%"=="ru" goto russian
echo    [1] Next and resume chat         [2] Next profile
echo    [3] Pick by name or number       [4] Previous profile
echo    [5] Resume chat                  [6] Change folder
echo.
echo    [A] Browser sign-in              [S] Save login
echo    [D] Device code                  [R] Remove profile
echo    [U] Quotas and resets            [C] Shared chats
echo    [G] Open CodexSwap               [Q] Quit
echo    [L] Русский                      [V] Check for updates
echo    [N] Night mode (CLI, read-only)
echo    ----------------------------------------------------------
echo    Project folder
cd
echo.
choice /n /c 123456ASDRGUCQLVN /m "   Choose an action  > "
goto dispatch
:russian
echo    [1] Следующий и продолжить чат    [2] Следующий профиль
echo    [3] Выбрать по имени или номеру   [4] Предыдущий профиль
echo    [5] Продолжить чат                [6] Сменить папку
echo.
echo    [A] Добавить через браузер        [S] Сохранить вход
echo    [D] Добавить по коду устройства   [R] Удалить профиль
echo    [U] Остаток лимитов и сброс       [C] Общие чаты
echo    [G] Открыть окно CodexSwap        [Q] Выход
echo    [L] English                      [V] Проверить обновления
echo    [N] Ночной режим (CLI, только чтение)
echo    ----------------------------------------------------------
echo    Папка проекта
cd
echo.
choice /n /c 123456ASDRGUCQLVN /m "   Выбери действие  > "
:dispatch
if errorlevel 18 goto done
if errorlevel 17 goto night
if errorlevel 16 goto update
if errorlevel 15 goto language
if errorlevel 14 goto done
if errorlevel 13 goto chats
if errorlevel 12 goto usage
if errorlevel 11 goto gui
if errorlevel 10 goto remove
if errorlevel 9 goto device
if errorlevel 8 goto save
if errorlevel 7 goto add
if errorlevel 6 goto folder
if errorlevel 5 goto resume
if errorlevel 4 goto back
if errorlevel 3 goto select
if errorlevel 2 goto next
if errorlevel 1 goto swap
goto done

:language
if /i "%lang%"=="ru" (
    "%tool%" --language en
) else (
    "%tool%" --language ru
)
goto result
:night
"%tool%" --night
pause
goto menu
:update
"%tool%" --update
pause
goto done
:swap
"%tool%" next -r
goto result
:next
"%tool%" next
goto result
:select
"%tool%" use
goto result
:back
"%tool%" back
goto result
:resume
"%tool%" --continue-chat
goto result
:folder
set "project="
if /i not "%lang%"=="ru" set /p "project=Project folder (Enter to cancel): "
if /i "%lang%"=="ru" set /p "project=Путь к папке проекта (Enter для отмены): "
if not defined project goto menu
set "project=%project:"=%"
cd /d "%project%"
if errorlevel 1 pause
goto menu
:add
"%tool%" add
goto result
:save
"%tool%" save
goto result
:device
"%tool%" add --device
goto result
:remove
"%tool%" remove
goto result
:chats
cls
"%tool%" chats
goto result
:usage
cls
"%tool%" usage
pause
goto menu
:gui
"%tool%" --gui
:result
if errorlevel 1 pause
goto menu
:done
if defined oldcp chcp %oldcp% >nul
endlocal
