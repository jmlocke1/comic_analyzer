"""Digest de texto por historia y generación de las 4 sinopsis."""
from __future__ import annotations

import config
from comiclib import llm, prompts
from comiclib.pages import by_index

MAX_TEXTO_PAGINA = 900
MAX_VISUAL_PAGINA = 420
MAX_DIGEST = 14000


def construir_digest(historia: dict, analisis: dict[int, dict],
                     pages: dict[int, "object"]) -> tuple[str, list[str]]:
    lineas = [f"TÍTULO: {historia['titulo']}",
              f"TIPO: {historia['tipo']}",
              f"PÁGINAS: {', '.join(str(p) for p in historia['paginas'])}"]
    cr = {k: v for k, v in historia.get("creditos", {}).items() if v}
    if cr:
        lineas.append("CRÉDITOS: " + "; ".join(f"{k} {v}" for k, v in cr.items()))
    if historia["tipo"] == "indice":
        lineas.append("NOTA: es el ÍNDICE del número, no una historia narrativa.")
    if historia["tipo"] == "cartas":
        lineas.append("NOTA: es la sección de CARTAS DE LOS LECTORES.")

    for idx in historia["paginas"]:
        a = analisis.get(idx, {})
        vis = (a.get("resumen_visual") or "")[:MAX_VISUAL_PAGINA]
        txt = (a.get("texto") or "")[:MAX_TEXTO_PAGINA]
        lineas.append(f"--- Página {idx} ---\nVisual: {vis}\nTexto: {txt}")

    digest = "\n".join(lineas)
    if len(digest) > MAX_DIGEST:
        digest = digest[:MAX_DIGEST] + "\n[... material truncado]"

    pobre = len(digest) < 400
    return digest, ([i for i in historia["paginas"]][:6] if pobre else [])


def generar(historia: dict, analisis: dict[int, dict], pages: dict[int, "object"]) -> dict:
    digest, paginas_imagen = construir_digest(historia, analisis, pages)

    if paginas_imagen:
        # el OCR no dio material suficiente: vamos directamente a las imágenes
        msgs = [{"role": "system", "content": prompts.SISTEMA_SINOPSIS},
                {"role": "user", "content": prompts.user_sinopsis(historia, digest)}]
        imgs = [llm.encode_image(pages[i].path) for i in paginas_imagen]
        data = llm.chat(msgs, images=imgs, max_tokens=config.MAX_TOKENS_SINOPSIS)
    else:
        msgs = [{"role": "system", "content": prompts.SISTEMA_SINOPSIS},
                {"role": "user", "content": prompts.user_sinopsis(historia, digest)}]
        data = llm.chat(msgs, max_tokens=config.MAX_TOKENS_SINOPSIS)

    return {f"sinopsis_{cod}": (data.get(cod) or "").strip() for cod, _ in config.IDIOMAS}
