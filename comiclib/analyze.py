"""Fase A: análisis página a página. Fase B: segmentación en historias."""
from __future__ import annotations

import time
from typing import Callable

import config
from comiclib import cache, llm, prompts
from comiclib.pages import Page, by_index

ReviewerFn = Callable[[Page, dict], dict | None]


# ------------------------------------------------------------------ Fase A
def analizar_paginas(pages: list[Page],
                     *,
                     reviewer: ReviewerFn | None = None,
                     draft: dict | None = None,
                     reanalizar: bool = False) -> dict[int, dict]:
    """Devuelve {indice: analisis}. Usa caché por sha1 y el borrador para reanudar."""
    resultados: dict[int, dict] = {}
    por_idx = by_index(pages)
    cache_hits = 0

    ya_en_borrador = {}
    if draft:
        for k, v in (draft.get("paginas") or {}).items():
            ya_en_borrador[int(k)] = v

    pendientes: list[tuple[Page, dict | None]] = []
    for pg in pages:
        if reanalizar:
            pendientes.append((pg, None))
            continue
        cached = cache.load_page(pg.sha1)
        if cached:
            cache_hits += 1
            resultados[pg.index] = cached
            continue
        rev = ya_en_borrador.get(pg.index, {}).get("revision")
        if rev and "analisis" in ya_en_borrador[pg.index]:
            resultados[pg.index] = ya_en_borrador[pg.index]["analisis"]
            continue
        pendientes.append((pg, None))

    total = len(pages)
    if cache_hits:
        print(f"  caché: {cache_hits}/{total} páginas ya analizadas")

    for n, (pg, _) in enumerate(pendientes, start=1):
        t0 = time.time()
        try:
            analisis = _analizar_una(pg)
        except llm.LLMError as exc:
            print(f"  [ERROR] página {pg.index} ({pg.name}): {exc}")
            analisis = _analisis_vacio(f"error: {exc}")

        _aplicar_revision(analisis, (ya_en_borrador.get(pg.index) or {}).get("revision"))
        cache.save_page(pg.sha1, analisis)
        resultados[pg.index] = analisis
        dt = time.time() - t0
        print(f"  [{len(resultados)}/{total}] {pg.name} -> "
              f"{analisis.get('page_kind')} ({dt:.1f}s)")

        # revisión humana de páginas dudosas
        if reviewer and _necesita_revision(analisis):
            decision = reviewer(por_idx[pg.index], analisis)
            if decision:
                _aplicar_decision(analisis, decision)
                cache.save_page(pg.sha1, analisis)
                analisis["_revision"] = decision

    return resultados


def _analizar_una(pg: Page) -> dict:
    msgs = [{"role": "system", "content": prompts.SISTEMA_PAGINA},
            {"role": "user", "content": prompts.user_pagina(pg)}]
    data = llm.chat(msgs,
                    images=[llm.encode_image(pg.path)],
                    max_tokens=config.MAX_TOKENS_PAGINA)
    return _normalizar(data)


def _analisis_vacio(motivo: str) -> dict:
    return {
        "page_kind": "otra", "titulo": None, "titulo_destacado": False,
        "titulo_confianza": 0.0,
        "creditos": {k: None for k in config.CAMPOS_CREDITOS},
        "texto": "", "resumen_visual": "", "es_historia": False,
        "duda": True, "motivo_duda": motivo, "confianza": 0.0,
    }


def _normalizar(d: dict) -> dict:
    kinds = {"portada", "portada_alt", "historia_inicio", "historia_cuerpo",
             "indice", "cartas", "publicidad", "proximo_numero", "otra"}
    base = _analisis_vacio("")
    base.update({k: d[k] for k in d if k in base or k == "page_kind"})
    if base["page_kind"] not in kinds:
        base["page_kind"] = "otra"
    base["titulo_confianza"] = _num(base.get("titulo_confianza"))
    base["confianza"] = _num(base.get("confianza"))
    base["titulo_destacado"] = bool(base.get("titulo_destacado"))
    base["es_historia"] = bool(base.get("es_historia"))
    base["duda"] = bool(base.get("duda"))
    cr = base.get("creditos") or {}
    base["creditos"] = {k: (cr.get(k) if isinstance(cr.get(k), str) else None)
                        for k in config.CAMPOS_CREDITOS}
    base["texto"] = (base.get("texto") or "").strip()
    base["resumen_visual"] = (base.get("resumen_visual") or "").strip()
    base["titulo"] = (base.get("titulo") or "").strip() or None
    return base


def _num(v) -> float:
    try:
        return max(0.0, min(1.0, float(v)))
    except (TypeError, ValueError):
        return 0.0


def _necesita_revision(a: dict) -> bool:
    if a.get("duda"):
        return True
    if a.get("page_kind") in ("portada", "portada_alt", "publicidad", "proximo_numero"):
        return False
    if a.get("confianza", 0) < config.CONF_PAGINA_OK:
        return True
    if a.get("page_kind") == "historia_inicio" and a.get("titulo_confianza", 0) < config.CONF_TITULO_OK:
        return True
    if a.get("page_kind") == "historia_cuerpo" and a.get("titulo_destacado"):
        return True
    return False


def _aplicar_revision(a: dict, rev: dict | None) -> None:
    if rev:
        _aplicar_decision(a, rev)


def _aplicar_decision(a: dict, rev: dict) -> None:
    a["_revision"] = rev
    accion = rev.get("accion")
    titulo = (rev.get("titulo") or "").strip()
    if accion == "nueva":
        a["page_kind"] = "historia_inicio"
        a["es_historia"] = True
        a["titulo_destacado"] = True
        a["titulo_confianza"] = 1.0
        if titulo:
            a["titulo"] = titulo
    elif accion == "continua":
        a["page_kind"] = "historia_cuerpo"
        a["es_historia"] = True
        a["titulo_destacado"] = False
    elif accion == "publicidad":
        a["page_kind"] = "publicidad"
        a["es_historia"] = False
    elif accion == "indice":
        a["page_kind"] = "indice"
        a["es_historia"] = True
        a["titulo_destacado"] = True
        a["titulo"] = titulo or config.NOMBRE_INDICE
    elif accion == "cartas":
        a["page_kind"] = "cartas"
        a["es_historia"] = True
        a["titulo_destacado"] = True
        a["titulo"] = titulo or "Cartas al lector"
    elif accion == "proximo":
        a["page_kind"] = "proximo_numero"
        a["es_historia"] = False
    elif accion == "portada_alt":
        a["page_kind"] = "portada_alt"
        a["es_historia"] = False
    elif accion == "descartar":
        a["page_kind"] = "otra"
        a["es_historia"] = False
    a["duda"] = False


# ------------------------------------------------------------------ Fase B
def segmentar(pages: list[Page], analisis: dict[int, dict]) -> dict:
    """Agrupa las páginas en historias/secciones y clasifica el resto."""
    historias: list[dict] = []
    publicidad: list[int] = []
    proximos: list[int] = []
    portadas_alt: list[int] = []
    otras: list[int] = []
    portada = pages[0].index if pages else None

    actual: dict | None = None

    for pg in pages:
        a = analisis[pg.index]
        kind = a.get("page_kind")

        if pg.index == portada and kind == "portada":
            continue
        if kind == "portada":
            continue
        if kind == "portada_alt":
            portadas_alt.append(pg.index)
            continue
        if kind == "proximo_numero":
            proximos.append(pg.index)
            continue
        if kind == "publicidad":
            publicidad.append(pg.index)          # NO rompe la historia
            continue
        if kind == "otra":
            otras.append(pg.index)
            actual = None
            continue

        if _abre_nueva(a):
            tipo = "indice" if kind == "indice" else ("cartas" if kind == "cartas" else "historia")
            titulo = config.NOMBRE_INDICE if kind == "indice" else (a.get("titulo") or "Cartas al lector")
            actual = {"titulo": titulo, "tipo": tipo, "rangos": [], "creditos": _vacios()}
            historias.append(actual)
        elif actual is None:
            # primera página de contenido sin apertura clara: se marca para revisión
            actual = {"titulo": a.get("titulo") or "(sin título)", "tipo": "historia",
                      "rangos": [], "creditos": _vacios(), "pendiente_revision": True}
            historias.append(actual)

        abrir_rango(actual, pg.index)
        _fusionar_creditos(actual["creditos"], a.get("creditos") or {})

    for h in historias:
        h["paginas"] = _aplanar(h["rangos"])
        h["pagina_inicio"] = h["rangos"][0][0]
        h["pagina_fin"] = h["rangos"][-1][1]
        h["primera_pagina"] = h["rangos"][0][0]

    return {
        "historias": historias,
        "portada": portada,
        "publicidad": publicidad,
        "proximos_numeros": proximos,
        "portadas_alternativas": portadas_alt,
        "otras": otras,
    }


def _abre_nueva(a: dict) -> bool:
    kind = a.get("page_kind")
    if kind in ("indice", "cartas"):
        return True
    if kind in ("historia_inicio", "historia_cuerpo"):
        return bool(a.get("titulo_destacado")) and bool(a.get("titulo"))
    return False


def abrir_rango(h: dict, idx: int) -> None:
    if h["rangos"] and h["rangos"][-1][1] == idx - 1:
        h["rangos"][-1][1] = idx
    else:
        h["rangos"].append([idx, idx])


def _aplanar(rangos: list[list[int]]) -> list[int]:
    out = []
    for a, b in rangos:
        out.extend(range(a, b + 1))
    return out


def _vacios() -> dict:
    return {k: None for k in config.CAMPOS_CREDITOS}


def _fusionar_creditos(destino: dict, nuevos: dict) -> None:
    for k, v in nuevos.items():
        if isinstance(v, str) and v.strip() and not destino.get(k):
            destino[k] = v.strip()
