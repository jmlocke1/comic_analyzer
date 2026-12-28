"""Cliente para el endpoint OpenAI-compatible de llama.cpp.

Robustez: reintentos de red con backoff, crecimiento automático del presupuesto
de tokens cuando una respuesta se corta, limpieza de bloques de razonamiento y
JSON tolerante. Nunca lanza traceback por un corte de longitud.
"""
from __future__ import annotations

import base64
import io
import json
import re
import threading
import time
from typing import Any, Sequence

import requests
from PIL import Image

import config


class LLMError(RuntimeError):
    pass


class Truncated(LLMError):
    """La respuesta alcanzó el límite de tokens. Lleva el texto parcial."""

    def __init__(self, text: str, budget: int, ceiling: int):
        self.text = text
        self.budget = budget
        self.ceiling = ceiling
        super().__init__(
            f"Respuesta cortada a {budget} tokens (techo {ceiling}). "
            f"Parcial: {text[:200]!r}"
        )


class _NetError(LLMError):
    pass


_SEM = threading.Semaphore(max(1, config.MAX_PARALLEL))
_STATS_LOCK = threading.Lock()
_STATS = {"llamadas": 0, "prompt_tokens": 0, "completion_tokens": 0, "cortes": 0}


def stats() -> dict:
    with _STATS_LOCK:
        return dict(_STATS)


# ----------------------------------------------------------------- imagen
def encode_image(path: str, max_edge: int | None = None, quality: int | None = None) -> str:
    max_edge = max_edge or config.MAX_LONG_EDGE
    quality = quality or config.JPEG_QUALITY
    with Image.open(path) as im:
        im.load()
        w, h = im.size
        longest = max(w, h)
        if longest > max_edge:
            scale = max_edge / longest
            im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
        if im.mode != "RGB":
            im = im.convert("RGB")
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _messages_with_images(messages: list[dict], images: Sequence[str]) -> list[dict]:
    out = []
    for msg in messages:
        if msg["role"] == "user" and isinstance(msg["content"], str):
            content = [{"type": "image_url", "image_url": {"url": u}} for u in images]
            content.append({"type": "text", "text": msg["content"]})
            out.append({"role": "user", "content": content})
        else:
            out.append(msg)
    return out


# ----------------------------------------------------------------- servidor
def server_info() -> dict:
    base = config.LLAMA_URL.rstrip("/")
    try:
        requests.get(base + "/health", timeout=10).raise_for_status()
    except requests.RequestException as exc:
        raise LLMError(f"El servidor no responde en {base}: {exc}") from exc

    info: dict = {"salud": "ok", "modelos": [], "props": {}}
    try:
        r = requests.get(base + "/v1/models", timeout=10)
        info["modelos"] = [m.get("id") for m in r.json().get("data", [])]
    except Exception:
        pass
    try:
        p = requests.get(base + "/props", timeout=10).json()
        claves = ("n_ctx", "n_parallel", "n_gpu_layers", "model_path", "chat_template")
        info["props"] = {k: p[k] for k in claves if k in p}
    except Exception:
        pass
    return info


# ----------------------------------------------------------------- texto / json
_THINK_FULL = re.compile(r"<think>.*?</think>", re.S | re.I)
_THINK_OPEN = re.compile(r"<think>.*$", re.S | re.I)


def strip_thinking(text: str) -> str:
    """Elimina bloques <think> (cerrados o cortados a mitad)."""
    t = _THINK_FULL.sub(" ", text)
    t = _THINK_OPEN.sub(" ", t)
    return re.sub(r"</?think>", "", t).strip()


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def _repair(raw: str) -> str | None:
    """Cierre defensivo de un JSON truncado (heurístico)."""
    s = raw.rstrip()
    s = re.sub(r",\s*$", "", s)
    if s.count('"') % 2 == 1:
        s += '"'
    abre = s.count("{") - s.count("}")
    corch = s.count("[") - s.count("]")
    if abre < 0 or corch < 0:
        return None
    return s + ("]" * corch) + ("}" * abre)


def extract_json(text: str) -> dict:
    m = _FENCE.search(text)
    cand = m.group(1) if m else text
    start = cand.find("{")
    if start == -1:
        raise LLMError(f"Respuesta sin JSON: {text[:300]!r}")
    end = cand.rfind("}")
    raw = cand[start:end + 1] if end > start else cand[start:] + "}"
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        rep = _repair(raw)
        if rep:
            try:
                return json.loads(rep)
            except json.JSONDecodeError:
                pass
    raise LLMError(f"JSON inválido: {raw[:300]!r}")


# ----------------------------------------------------------------- post
def _post(url: str, payload: dict, timeout: int):
    with _SEM:
        try:
            return requests.post(url, json=payload, timeout=timeout)
        except requests.RequestException as exc:
            raise _NetError(f"error de red: {exc}") from exc


# ----------------------------------------------------------------- llamada
def chat(messages: list[dict],
         *,
         images: Sequence[str] = (),
         max_tokens: int = 1200,
         temperature: float | None = None,
         json_mode: bool = True,
         timeout: int | None = None,
         retries: int | None = None,
         ceiling: int | None = None) -> Any:
    """Devuelve dict si json_mode=True, si no str.

    Si la respuesta se corta por longitud y esperábamos JSON, se reintenta
    duplicando el presupuesto hasta MAX_TOKENS_TECHO antes de rendirse.
    """
    timeout = timeout or config.LLAMA_TIMEOUT
    retries = retries or config.REINTENTOS
    ceiling = ceiling or config.MAX_TOKENS_TECHO
    temperature = config.TEMPERATURE if temperature is None else temperature
    url = config.LLAMA_URL.rstrip("/") + "/v1/chat/completions"

    base_payload = {
        "messages": _messages_with_images(messages, images) if images else messages,
        "temperature": temperature,
        "stream": False,
    }
    extra = dict(config.EXTRA_BODY or {})
    extra_on = bool(extra)

    want_json = json_mode
    use_schema = json_mode
    schema_rechazado = False
    extra_rechazado = False

    budget = max_tokens
    intentos_red = 0
    intentos_budget = 0
    intentos_json = 0
    total = 0

    while total < 8:
        total += 1
        payload = dict(base_payload)
        payload["max_tokens"] = budget
        if use_schema:
            payload["response_format"] = {"type": "json_object"}

        try:
            r = _post(url, payload, timeout)
        except _NetError as exc:
            intentos_red += 1
            if intentos_red < retries:
                time.sleep(min(2 * intentos_red, 15))
                continue
            raise LLMError(str(exc)) from exc

        # El servidor no acepta response_format: seguimos, pero parseando el texto.
        if r.status_code == 400:
            if use_schema and not schema_rechazado:
                schema_rechazado = True
                use_schema = False
                print("    [aviso] el servidor rechaza response_format; sigo sin él")
                continue
            if extra_on and not extra_rechazado:
                extra_rechazado = True
                extra_on = False
                print("    [aviso] el servidor rechaza chat_template_kwargs; sigo sin ellos")
                continue
            raise LLMError(f"HTTP 400: {r.text[:400]}")

        if r.status_code >= 500:
            intentos_red += 1
            if intentos_red < retries:
                time.sleep(min(2 * intentos_red, 15))
                continue
            raise LLMError(f"HTTP {r.status_code}: {r.text[:200]}")

        if r.status_code != 200:
            raise LLMError(f"HTTP {r.status_code}: {r.text[:400]}")

        data = r.json()
        choice = data["choices"][0]
        finish = choice.get("finish_reason")
        text = (choice.get("message") or {}).get("content")
        if text is None:
            text = choice.get("text", "") or ""
        text = strip_thinking(text)

        usage = data.get("usage") or {}
        with _STATS_LOCK:
            _STATS["llamadas"] += 1
            _STATS["prompt_tokens"] += usage.get("prompt_tokens", 0)
            _STATS["completion_tokens"] += usage.get("completion_tokens", 0)

        # ---- ¿corte por longitud?
        if finish == "length":
            with _STATS_LOCK:
                _STATS["cortes"] += 1
            if not want_json:
                return text                      # texto libre: el parcial sirve
            if want_json and intentos_json < 1:
                # Un único reintento. El prompt ahora acota la salida, así que
                # duplicar el presupuesto casi siempre es tirar tokens a la basura.
                nuevo = min(ceiling, max(budget, 1200))
                print(f"    [aviso] cortado a {budget} tok -> único reintento con {nuevo}")
                budget = nuevo
                intentos_json += 1
                continue
            raise Truncated(text, budget, ceiling)

        # ---- ¿JSON?
        if want_json:
            try:
                return extract_json(text)
            except LLMError as exc:
                if budget < ceiling and intentos_json < 2:
                    nuevo = min(ceiling, budget * 2)
                    print(f"    [aviso] JSON incompleto -> reintento con {nuevo} tok")
                    budget = nuevo
                    intentos_json += 1
                    continue
                raise

        return text

    raise LLMError("Demasiados reintentos; abortando la petición")


# ----------------------------------------------------------------- utilidades
def probar_vision(ruta_imagen: str, max_tokens: int | None = None) -> str:
    """Prueba de extremo a extremo de la capacidad visual. No lanza por cortes."""
    max_tokens = max_tokens or config.MAX_TOKENS_PING
    msgs = [{"role": "user",
             "content": "Describe en una frase qué se ve en esta imagen."}]
    try:
        return chat(msgs, images=[encode_image(ruta_imagen)],
                    max_tokens=max_tokens, json_mode=False, ceiling=max(2048, max_tokens * 4))
    except Truncated as exc:
        return f"[CORTADO tras {exc.budget} tok] {exc.text[:400]}"
