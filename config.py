"""Configuración central. Todo se puede sobrescribir con variables de entorno."""
from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------- rutas
ENTRADA_BASE = Path(os.environ.get("COMIC_ENTRADA", "/home/josemi/comic/comic_entrada"))
SALIDA_BASE  = Path(os.environ.get("COMIC_SALIDA",  "/home/josemi/comic/comic_salida"))
CACHE_BASE   = Path(os.environ.get("COMIC_CACHE",   "/home/jcomic_cache_placeholder"))
if "COMIC_CACHE" not in os.environ:
    CACHE_BASE = Path("/home/josemi/comic/cache")

# ---------------------------------------------------------------- servidor
LLAMA_URL     = os.environ.get("LLAMA_URL", "http://localhost:8080")
LLAMA_TIMEOUT = int(os.environ.get("LLAMA_TIMEOUT", "600"))
REINTENTOS    = int(os.environ.get("LLAMA_REINTENTOS", "3"))

# ---------------------------------------------------------------- imagen
MAX_LONG_EDGE = int(os.environ.get("COMIC_MAX_EDGE", "1280"))
JPEG_QUALITY  = int(os.environ.get("COMIC_JPEG_Q", "85"))

# ---------------------------------------------------------------- paralelismo
# DEBE coincidir con el nº de slots de llama.cpp (-np). Si dudas, pon 1.
MAX_PARALLEL = int(os.environ.get("COMIC_PARALLEL", "1"))

# ---------------------------------------------------------------- generación
MAX_TOKENS_PAGINA = int(os.environ.get("COMIC_MAX_TOKENS_PAG", "700"))
MAX_TOKENS_SINOPSIS = int(os.environ.get("COMIC_MAX_TOKENS_SYN", "1800"))
TEMPERATURE = 0.1

# ---------------------------------------------------------------- umbrales
CONF_TITULO_OK = 0.75    # por debajo -> revisión humana
CONF_PAGINA_OK = 0.70    # por debajo -> revisión humana

# ---------------------------------------------------------------- salida
CARPETA_PUBLICIDAD = "publicidad"
NOMBRE_NEXT_ISSUE  = "Próximo número"
NOMBRE_INDICE      = "Índice"
COPIAR_PORTADAS_ALT = True
EXPORTAR_RANGOS    = False          # True -> añade "rangos" al JSON
NOMBRE_JSON        = "{comic}.json"

IDIOMAS = [("es", "Español"), ("en", "English"), ("fr", "Français"), ("de", "Deutsch")]
CAMPOS_CREDITOS = ["guion", "dibujo", "entintado", "color", "letra", "otros"]

# versión de prompts: si cambias un prompt, súbele este número y la caché se invalida
PROMPT_VERSION = "v1"
