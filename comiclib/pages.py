"""Ingesta y manifiesto de páginas."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, asdict
from pathlib import Path

from PIL import Image

EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif"}


@dataclass
class Page:
    index: int          # 1-based, posición real de lectura
    path: str
    name: str
    sha1: str
    width: int
    height: int

    def as_dict(self) -> dict:
        return asdict(self)


def _natural(path: Path):
    return tuple(int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path.name))


def sha1_of(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def discover(folder: Path) -> list[Page]:
    if not folder.is_dir():
        raise FileNotFoundError(f"No existe la carpeta de entrada: {folder}")

    files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in EXTS]
    if not files:
        raise FileNotFoundError(f"No hay imágenes en {folder}")
    files.sort(key=_natural)

    pages: list[Page] = []
    for i, p in enumerate(files, start=1):
        with Image.open(p) as im:
            w, h = im.size
        pages.append(Page(i, str(p), p.name, sha1_of(p), w, h))

    _avisar_huecos(pages)
    return pages


def _avisar_huecos(pages: list[Page]) -> None:
    numeros = []
    for pg in pages:
        m = re.findall(r"\d+", pg.name)
        numeros.append(int(m[-1]) if m else None)
    if None in numeros:
        return
    if numeros != list(range(numeros[0], numeros[0] + len(numeros))):
        print("AVISO: la numeración de los ficheros no es consecutiva "
              f"({numeros[0]}..{numeros[-1]}). Se usará el ORDEN de ficheros como "
              "número de página.")


def by_index(pages: list[Page]) -> dict[int, Page]:
    return {p.index: p for p in pages}
