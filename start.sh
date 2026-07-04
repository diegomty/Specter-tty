#!/usr/bin/env bash
# ============================================================
#  Specter-TTY :: lanzador para Linux / macOS
#  Ejecuta:   ./start.sh
#  La primera vez crea un entorno virtual e instala todo.
# ============================================================
set -e
cd "$(dirname "$0")"

# elige el interprete de python disponible
PY=""
for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
    echo "[!] No se encontro Python 3. Instalalo primero."
    exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
    echo "[*] Creando entorno virtual (.venv)..."
    "$PY" -m venv .venv
    # shellcheck disable=SC1091
    source .venv/bin/activate
    echo "[*] Instalando dependencias..."
    pip install --upgrade pip >/dev/null
    pip install -r requirements.txt
else
    # shellcheck disable=SC1091
    source .venv/bin/activate
fi

python start.py "$@"
