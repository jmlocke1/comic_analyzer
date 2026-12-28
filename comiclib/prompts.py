"""Plantillas de prompts."""
from __future__ import annotations

import json

import config

SISTEMA_PAGINA = (
    "Eres un asistente especializado en catalogar cómics impresos "
    "(español, inglés, francés y alemán). "
    "Se te envía UNA página de un cómic. Analízala y responde SIEMPRE con un único "
    "objeto JSON válido, sin texto alrededor ni bloques de código.\n\n"

    'Valores posibles de "page_kind":\n'
    '  "portada": portada principal del ejemplar (logo de la serie, número, precio, '
    "código de barras, fecha, sello del editor).\n"
    '  "portada_alt": portada variante / promocional / interior de la portada, situada '
    "ANTES de la primera historia.\n"
    '  "historia_inicio": primera página de una historia o sección: título muy destacado '
    "y a menudo los créditos del equipo.\n"
    '  "historia_cuerpo": páginas interiores con viñetas y diálogos, sin título destacado.\n'
    '  "indice": tabla de contenidos del número.\n'
    '  "cartas": sección de cartas o correo de los lectores.\n'
    '  "publicidad": anuncios de otros cómics, suscripciones, mercadería, promos.\n'
    '  "proximo_numero": página que anuncia el número siguiente.\n'
    '  "otra": cualquier cosa que no encaje (contraportada, avisos legales, etcétera).\n\n'

    "Responde con EXACTAMENTE estas claves:\n"
    "{\n"
    '  "page_kind": "...",\n'
    '  "titulo": "título literal tal y como aparece, o null",\n'
    '  "titulo_destacado": true,\n'
    '  "titulo_confianza": 0.0,\n'
    '  "creditos": {"guion": null, "dibujo": null, "entintado": null, "color": null, '
    '"letra": null, "otros": null},\n'
    '  "texto": "RESUMEN fiel y compacto del contenido textual de la página: acotaciones, rótulos y el sentido de los diálogos que hacen avanzar la acción. Cadena vacía si no hay",\n'

    '  "resumen_visual": "2-3 frases en español describiendo la acción y la ilustración",\n'
    '  "es_historia": true,\n'
    '  "duda": false,\n'
    '  "motivo_duda": "breve explicación si duda es true",\n'
    '  "confianza": 0.0\n'
    "}\n\n"
    "Reglas:\n"
    "- \"titulo_destacado\" solo si el título es el encabezamiento de una historia o sección.\n"
    "- No inventes texto, títulos ni créditos que no puedas leer con seguridad.\n"
    "- Las páginas de publicidad NO son historias.\n"
    "- Si la página está borrosa, cortada o mal escaneada, reflejalo en \"duda\" y baja "
    "\"confianza\"."
    "- SE CONCISO. \"texto\" nunca debe pasar de 100 palabras. No copies diálogos literales "
    "completos, no listes onomatopeyas repetidas, no describas lo que ya cubre \"resumen_visual\".\n"
    "- \"resumen_visual\" son 2 frases máximo. No excedas 600 tokens en total.\n"
)


def user_pagina(page) -> str:
    return (f"Página {page.index} del cómic ({page.width}×{page.height} px).\n"
            f"Devuelve el JSON de análisis de esta página.")


def user_sinopsis(historia: dict, digest: str) -> str:
    return (
        "A continuación tienes el material de una historia de un cómic: título, créditos "
        "y el contenido página a página (acción visual + texto).\n\n"
        f"{digest}\n\n"
        "Escribe la sinopsis de esta historia en CUATRO idiomas: español, inglés, francés "
        "y alemán.\n"
        "Requisitos obligatorios:\n"
        "- Voz de NARRADOR que cuenta la historia (no folleto promocional, no reseña).\n"
        "- Entre 100 y 180 palabras por idioma.\n"
        "- NO reveles el desenlace ni los giros finales.\n"
        "- No inventes nada que no esté en el material.\n"
        "- Cada versión debe contar sustancialmente lo mismo, adaptada a su idioma.\n\n"
        'Responde SOLO con JSON: {"es": "...", "en": "...", "fr": "...", "de": "..."}'
    )


SISTEMA_SINOPSIS = (
    "Eres un narrador experto resumiendo cómics. Escribes con naturalidad y precisión, "
    "y respondes siempre con JSON válido."
)


def esquema_json_texto() -> str:
    return json.dumps({"claves": ["es", "en", "fr", "de"]}, ensure_ascii=False)
