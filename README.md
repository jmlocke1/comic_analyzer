# comic_analyzer
Scripts para analizar cómics asistido por inteligencia artificial local

## Instalación

## Flags temporales

config.py : COPIAR_PORTADAS_ALT
Indica al programa que copie las portadas alternativas a su directorio de salida

## Estructura del programa
comic_analyzer/
├── config.py
├── requirements.txt
├── setup.sh
├── README.md
├── run.py                      # CLI + orquestador + reanudación
└── comiclib/
    ├── __init__.py
    ├── pages.py                # ingesta, orden, manifiesto, sha1
    ├── cache.py                # caché por hash + estado del cómic
    ├── llm.py                  # cliente llama.cpp (visión + texto), reintentos
    ├── prompts.py              # plantillas
    ├── analyze.py              # Fase A (página a página) + Fase B (segmentación)
    ├── synopsis.py             # digest de texto → 4 sinopsis
    ├── exports.py              # copiado de ficheros + JSON final
    └── ui.py                   # tkinter: revisión de dudas + formulario final
