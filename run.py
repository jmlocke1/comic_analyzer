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
    ap.add_argument("--imagen", help="Imagen concreta para --ping (por defecto, una del cómic)")
    ap.add_argument("--benchmark", action="store_true",
                    help="Mide velocidad texto vs visión y distintos tamaños de imagen")


    args = ap.parse_args()

    config.MAX_PARALLEL = args.parallel

    PROMPT_BENCH = "Describe en 60-80 palabras la escena de esta página de cómic."


    def _benchmark(args, img) -> int:
        print("\n=== BENCHMARK DE RENDIMIENTO ===")
        casos = [("solo texto (sin imagen)", None)]
        for edge in (768, 1024, 1280, 1600):
            casos.append((f"imagen {edge}px", edge))

        resultados = []
        for nombre, edge in casos:
            msgs = [{"role": "user",
                    "content": PROMPT_BENCH if edge else
                                "Escribe un párrafo de 70 palabras sobre el cine negro."}]
            imgs = [] if edge is None else [llm.encode_image(str(img), max_edge=edge)]
            prev = llm.stats()
            t0 = time.time()
            try:
                llm.chat(msgs, images=imgs, max_tokens=260, json_mode=False)
            except llm.LLMError as exc:
                print(f"  {nombre:24s} ERROR: {exc}")
                continue
            dt = time.time() - t0
            s = llm.stats()
            ptok = s["prompt_tokens"] - prev["prompt_tokens"]
            ctok = s["completion_tokens"] - prev["completion_tokens"]
            vel = ctok / dt if dt else 0
            resultados.append((nombre, ptok, ctok, dt, vel))
            print(f"  {nombre:24s} prompt={ptok:5d} compl={ctok:4d} "
                f"{dt:6.1f}s  {vel:5.2f} tok/s")

        # caso extra: misma imagen con el razonamiento desactivado
        if config.EXTRA_BODY:
            print("\n  Mismo caso con razonamiento OFF:")
            prev = llm.stats()
            t0 = time.time()
            try:
                llm.chat([{"role": "user", "content": PROMPT_BENCH}],
                        images=[llm.encode_image(str(img), max_edge=1280)],
                        max_tokens=260, json_mode=False)
            except llm.LLMError as exc:
                print(f"     ERROR: {exc}")
            else:
                dt = time.time() - t0
                s = llm.stats()
                ctok = s["completion_tokens"] - prev["completion_tokens"]
                print(f"     imagen 1280px         prompt={s['prompt_tokens'] - prev['prompt_tokens']:5d} "
                    f"compl={ctok:4d} {dt:6.1f}s  {ctok / dt:5.2f} tok/s")

        print("\n--- LECTURA ---")
        if resultados:
            mejor = max(resultados, key=lambda r: r[4])
            print(f"  Config más rápida: {mejor[0]} ({mejor[4]:.2f} tok/s)")
            if resultados[0][4] > 0 and resultados[0][4] > 3:
                print("  El texto puro va razonablemente: el cuello de botella es la IMAGEN.")
                print("  -> prueba a bajar COMIC_MAX_EDGE o a usar un mmproj más pequeño.")
            else:
                print("  El texto puro también va lento: el cuello de botella es el MODELO/HW.")
                print("  -> revisa offload a GPU (-ngl), -c y -np del llama-server.")
        return 0


    def _ping(args) -> int:
        print("Servidor:")
        try:
            info = llm.server_info()
        except llm.LLMError as exc:
            print(f"  ERROR: {exc}")
            return 1
        for k, v in info.items():
            print(f"  {k}: {v}")

        n_ctx = (info.get("props") or {}).get("n_ctx")
        if n_ctx and int(n_ctx) < 4096:
            print(f"  AVISO: n_ctx={n_ctx} es pequeño para páginas a "
                f"{config.MAX_LONG_EDGE}px. Baja COMIC_MAX_EDGE a 1024 o sube -c.")

        img = None
        if args.imagen:
            img = Path(args.imagen).expanduser()
            if not img.is_file():
                print(f"  ERROR: no existe {img}")
                return 1
        else:
            carpeta = config.ENTRADA_BASE / args.comic
            if carpeta.is_dir():
                img = next((p for p in sorted(carpeta.iterdir())
                            if p.suffix.lower() in pages.EXTS), None)
            if img is None:
                img = next((p for p in config.ENTRADA_BASE.rglob("*")
                            if p.suffix.lower() in pages.EXTS), None)

        if img is None:
            print("\n  No encontré ninguna imagen de prueba.")
            print("  Pásala a mano:  ./.venv/bin/python run.py mi_comic --ping --imagen /ruta/foto.jpg")
            return 0
        if args.benchmark:
            return _benchmark(args, img)
        print(f"\nImagen de prueba: {img}")
        print(f"  payload enviado: {len(llm.encode_image(str(img))) // 1024} KiB (base64)")
        print(f"  presupuesto: {config.MAX_TOKENS_PING} tok")

        t0 = time.time()
        try:
            print("\nRespuesta:", llm.probar_vision(str(img)))
        except llm.LLMError as exc:
            print(f"\nERROR: {exc}")
            return 1
        print(f"  tiempo {time.time() - t0:.1f}s | {llm.stats()}")
        return 0


    if args.ping:
        return _ping(args)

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
