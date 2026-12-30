@echo off
setlocal
cd /d "%~dp0"

if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [ERRORE] Ambiente virtuale .venv non trovato in "%~dp0.venv".
    echo Eseguire prima l'installazione delle dipendenze da requirements.txt.
    pause
    exit /b 1
)

"%~dp0.venv\Scripts\python.exe" "%~dp0app.py" %*
if errorlevel 1 (
    echo.
    echo L'applicazione si e' chiusa con un errore.
    pause
)

endlocal
