#!/usr/bin/env python3
"""Analizador agéntico de cómics: página a página, con caché y revisión humana."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import config
from comiclib import analyze, cache, exports, llm, pages, synopsis, ui


def ruta_salida(comic: str) -> Path:
    return config.SALIDA_BASE / comic


def main() -> int:
    ap = argparse.ArgumentParser(description="Analiza un cómic y genera su JSON + ficheros.")
    ap.add_argument("comic", help="Nombre de la carpeta dentro de comic_entrada")
    ap.add_argument("--salida", help="Carpeta de salida explícita")
    ap.add_argument("--parallel", type=int, default=config.MAX_PARALLEL,
                    help="Peticiones simultáneas (debe coincidir con -np de llama.cpp)")
    ap.add_argument("--no-gui", action="store_true", help="Preguntas por consola en vez de GTK/Tk")
    ap.add_argument("--sin-revision", action="store_true",
                    help="No muestra el formulario final: escribe el JSON directamente")
    ap.add_argument("--reanalizar", action="store_true", help="Ignora la caché de páginas")
    ap.add_argument("--ping", action="store_true", help="Comprueba el servidor y la visión")
    args = ap.parse_args()

    config.MAX_PARALLEL = args.parallel

    if args.ping:
        info = llm.server_info()
        print("Servidor:", info)
        primera = sorted(config.ENTRADA_BASE.rglob("*"))
        img = next((p for p in primera if p.suffix.lower() in pages.EXTS), None)
        if img:
            print("Prueba de visión:", llm.probar_vision(str(img)))
        return 0

    comic = args.comic
    in_dir = config.ENTRADA_BASE / comic
    out_dir = Path(args.salida) if args.salida else ruta_salida(comic)

    print(f"\n=== {comic} ===")
    print(f"  entrada: {in_dir}")
    print(f"  salida : {out_dir}")

    # ---------------------------------------------------------- 1. ingesta
    t0 = time.time()
    pag = pages.discover(in_dir)
    print(f"  {len(pag)} páginas detectadas")

    draft = cache.load_draft(comic) or {
        "comic": comic,
        "manifest": [p.as_dict() for p in pag],
        "paginas": {},
        "historias": [],
        "segmentacion": {},
    }
    # si cambió el número de páginas, se invalida el borrador de segmentación
    if len(draft["manifest"]) != len(pag):
        print("  AVISO: el número de páginas ha cambiado, se reinicia el borrador")
        draft = {"comic": comic, "manifest": [p.as_dict() for p in pag],
                 "paginas": {}, "historias": [], "segmentacion": {}}

    # ---------------------------------------------------------- 2. análisis
    if args.no_gui:
        reviewer = None
    else:
        reviewer = lambda pg, a: ui.revisar_pagina(pg, a)

    analisis = analyze.analizar_paginas(pag, reviewer=reviewer, draft=draft,
                                        reanalizar=args.reanalizar)

    # volcar análisis al borrador (permite reanudar sin caché)
    for pg in pag:
        entry = draft["paginas"].setdefault(str(pg.index), {})
        entry["sha1"] = pg.sha1
        entry["analisis"] = analisis[pg.index]
    cache.save_draft(comic, draft)

    # ---------------------------------------------------------- 3. segmentación
    segmentacion = analyze.segmentar(pag, analisis)
    draft["segmentacion"] = segmentacion
    draft["historias"] = segmentacion["historias"]
    cache.save_draft(comic, draft)

    hs = segmentacion["historias"]
    print(f"  Historias: {len(hs)} | Publicidad: {len(segmentacion['publicidad'])} | "
          f"Próximo número: {len(segmentacion['proximos_numeros'])}")
    for h in hs:
        print(f"    - {h['titulo']}  ({h['pagina_inicio']}-{h['pagina_fin']})")

    # ---------------------------------------------------------- 4. sinopsis
    pmap = pages.by_index(pag)
    for h in hs:
        if h.get("sinopsis_es"):
            continue
        print(f"  Sinopsis de «{h['titulo']}»...")
        try:
            h.update(synopsis.generar(h, analisis, pmap))
        except llm.LLMError as exc:
            print(f"    [ERROR] {exc}")
            h.update({f"sinopsis_{c}": "" for c, _ in config.IDIOMAS})
        cache.save_draft(comic, draft)

    draft["historias"] = hs
    cache.save_draft(comic, draft)

    # ---------------------------------------------------------- 5. revisión
    if args.sin_revision:
        final = hs
    else:
        final = ui.revision_final(hs, pmap, comic)
        if final is None:
            print("  Cancelado por el usuario. El borrador queda guardado en:")
            print(f"    {cache.draft_path(comic)}")
            return 1

    # ---------------------------------------------------------- 6. exportación
    hechos = exports.exportar(comic, segmentacion, analisis, pag, final, out_dir)
    data = exports.json_final(comic, segmentacion, final, len(pag))
    if hechos["portada"]:
        data["portada"]["fichero"] = hechos["portada"]
    ruta = exports.escribir_json(out_dir, comic, data)

    print(f"\n  Portada -> {hechos['portada']}")
    print(f"  Publicidad -> {len(hechos['publicidad'])} ficheros en {config.CARPETA_PUBLICIDAD}/")
    for n in hechos["proximos"]:
        print(f"  Próximo número -> {n}")
    for n in hechos["historias"]:
        print(f"  Apertura de historia -> {n}")
    print(f"\n  JSON -> {ruta}")
    print(f"  Llamadas al modelo: {llm.stats()['llamadas']} | total {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInterrumpido. Puedes relanzar el comando: se reanudará solo.")
        sys.exit(130)
