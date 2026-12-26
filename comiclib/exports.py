"""Copiado de ficheros y JSON final."""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

import config
from comiclib.pages import by_index


def sanitizar(nombre: str, usado: set[str], ext: str, max_len: int = 140) -> str:
    nombre = (nombre or "").replace("/", " ").replace("\x00", "").strip()
    nombre = re.sub(r"\s+", " ", nombre).strip(" .")
    if not nombre:
        nombre = "Historia"
    if len(nombre) > max_len:
        nombre = nombre[:max_len].rstrip(" .")
    base = nombre
    i = 2
    while f"{base}{ext}".lower() in usado:
        base = f"{nombre} ({i})"
        i += 1
    usado.add(f"{base}{ext}".lower())
    return f"{base}{ext}"


def _copiar(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.resolve() != src.resolve():
        shutil.copy2(src, dst)


def exportar(comic: str, segmentacion: dict, analisis: dict, pages: list,
             historias: list[dict], out_dir: Path) -> dict:
    """Copia portada, publicidad, próximo número y aperturas de historia. Devuelve un resumen."""
    pmap = by_index(pages)
    out_dir.mkdir(parents=True, exist_ok=True)
    pub_dir = out_dir / config.CARPETA_PUBLICIDAD
    usados: set[str] = set()
    hechos = {"portada": None, "historias": [], "publicidad": [], "proximos": [], "alt": []}

    # --- portada (nombre original)
    if segmentacion.get("portada"):
        src = Path(pmap[segmentacion["portada"]].path)
        dst = out_dir / src.name
        _copiar(src, dst)
        hechos["portada"] = dst.name

    # --- portadas alternativas
    if config.COPIAR_PORTADAS_ALT:
        for idx in segmentacion.get("portadas_alternativas", []):
            src = Path(pmap[idx].path)
            dst = out_dir / src.name
            _copiar(src, dst)
            usados.add(src.name.lower())
            hechos["alt"].append(dst.name)

    # --- publicidad (nombre original, en su subcarpeta)
    for idx in segmentacion.get("publicidad", []):
        src = Path(pmap[idx].path)
        dst = pub_dir / src.name
        _copiar(src, dst)
        hechos["publicidad"].append(str(dst.relative_to(out_dir)))

    # --- próximo número
    usados.add((config.NOMBRE_NEXT_ISSUE + ".jpg").lower())
    for n, idx in enumerate(segmentacion.get("proximos_numeros", [])):
        src = Path(pmap[idx].path)
        nombre = config.NOMBRE_NEXT_ISSUE if n == 0 else f"{config.NOMBRE_NEXT_ISSUE} ({n + 1})"
        dst = out_dir / f"{nombre}{src.suffix}"
        _copiar(src, dst)
        hechos["proximos"].append(dst.name)

    # --- primera página de cada historia, con el nombre del título
    for h in historias:
        src = Path(pmap[h["primera_pagina"]].path)
        nombre = sanitizar(h["titulo"], usados, src.suffix)
        dst = out_dir / nombre
        _copiar(src, dst)
        h["fichero_apertura"] = nombre
        hechos["historias"].append(nombre)

    return hechos


def json_final(comic: str, segmentacion: dict, historias: list[dict], total: int) -> dict:
    data = {
        "comic": comic,
        "total_paginas": total,
        "fecha": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "portada": {"pagina": segmentacion["portada"],
                    "fichero": next(iter([f for f in [historias]]), None) and None},
        "historias": [],
    }
    # portada -> su fichero real se rellena en run.py
    data["portada"] = {"pagina": segmentacion["portada"], "fichero": None}

    for h in historias:
        entrada = {
            "titulo": h["titulo"],
            "pagina_inicio": h["pagina_inicio"],
            "pagina_fin": h["pagina_fin"],
            "tipo": h["tipo"],
            "creditos": h.get("creditos") or None,
        }
        if config.EXPORTAR_RANGOS:
            entrada["rangos"] = h["rangos"]
        for cod, _ in config.IDIOMAS:
            entrada[f"sinopsis_{cod}"] = h.get(f"sinopsis_{cod}", "")
        data["historias"].append(entrada)

    return data


def escribir_json(out_dir: Path, comic: str, data: dict) -> Path:
    nombre = config.NOMBRE_JSON.format(comic=comic)
    ruta = out_dir / nombre
    ruta.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return ruta
