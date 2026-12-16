@echo off
setlocal EnableExtensions DisableDelayedExpansion
for /f "tokens=2 delims=:" %%C in ('chcp') do set "oldcp=%%C"
chcp 65001 >nul
set "tool=%~dp0cxs.exe"
set "PYTHONUTF8=1"
set "NoDefaultCurrentDirectoryInExePath=1"
if not exist "%tool%" (
    echo Распакуй CodexSwap.cmd и cxs.exe в одну папку.
    pause
    exit /b 1
)
title CodexSwap
:menu
cls
echo.
echo    CODEX SWAP    /    Профили ChatGPT
echo    ==========================================================
echo.
"%tool%" list
echo.
echo    ----------------------------------------------------------
echo    [1] Следующий и продолжить чат    [2] Следующий профиль
echo    [3] Выбрать по имени или номеру   [4] Предыдущий профиль
echo    [5] Продолжить последний чат      [6] Сменить папку
echo.
echo    [A] Добавить через браузер        [S] Сохранить вход
echo    [D] Добавить по коду устройства   [R] Удалить профиль
echo    [U] Остаток лимитов и сброс      [C] Общие чаты
echo    [G] Открыть окно CodexSwap        [Q] Выход
echo    ----------------------------------------------------------
echo    Папка проекта
cd
echo.
choice /n /c 123456ASDRGUCQ /m "   Выбери действие  > "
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
set /p "project=Путь к папке проекта (Enter для отмены): "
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
