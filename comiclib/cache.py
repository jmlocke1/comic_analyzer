"""Caché por hash de página + estado por cómic (reanudación)."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import config


def _ensure(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


def _slug(nombre: str) -> str:
    s = re.sub(r"[^\w\s.-]", "", nombre, flags=re.UNICODE).strip().replace(" ", "_")
    return s[:120] or "comic"


def page_path(sha1: str) -> Path:
    return _ensure(config.CACHE_BASE / "pages" / sha1[:2]) / f"{sha1}.{config.PROMPT_VERSION}.json"


def load_page(sha1: str) -> dict | None:
    f = page_path(sha1)
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
    return None


def save_page(sha1: str, data: dict) -> None:
    page_path(sha1).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def comic_dir(comic: str) -> Path:
    return _ensure(config.CACHE_BASE / "comics" / _slug(comic))


def draft_path(comic: str) -> Path:
    return comic_dir(comic) / "borrador.json"


def load_draft(comic: str) -> dict | None:
    f = draft_path(comic)
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
    return None


def save_draft(comic: str, draft: dict) -> None:
    draft["actualizado"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    draft_path(comic).write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
