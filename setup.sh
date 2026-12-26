#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

python3 -m venv .venv
./.venv/bin/pip install --upgrade pip
./.venv/bin/pip install -r requirements.txt

# tkinter (suele faltar en instalaciones mínimas de Mint)
if ! ./.venv/bin/python -c "import tkinter" 2>/dev/null; then
    echo "Instalando python3-tk..."
    sudo apt-get update && sudo apt-get install -y python3-tk
fi

mkdir -p /home/josemi/comic/comic_entrada /home/josemi/comic/comic_salida /home/josemi/comic/cache
echo "Listo. Uso: ./.venv/bin/python run.py nombre_del_comic"
