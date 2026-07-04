@echo off
REM ============================================================
REM  Specter-TTY :: lanzador para Windows
REM  Doble clic o ejecuta  start.bat  en la terminal.
REM  La primera vez crea un entorno virtual e instala todo.
REM ============================================================
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [!] No se encontro Python en el PATH. Instala Python 3.10+ desde python.org
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [*] Creando entorno virtual (.venv)...
    python -m venv .venv
    call ".venv\Scripts\activate.bat"
    echo [*] Instalando dependencias...
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
) else (
    call ".venv\Scripts\activate.bat"
)

python start.py %*
endlocal
