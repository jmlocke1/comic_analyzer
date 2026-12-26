"""Cliente mínimo para el endpoint OpenAI-compatible de llama.cpp."""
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
    pass


_SEM = threading.Semaphore(max(1, config.MAX_PARALLEL))
_STATS = {"llamadas": 0}
_STATS_LOCK = threading.Lock()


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
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _messages_with_images(messages: list[dict], images: Sequence[str]) -> list[dict]:
    out = []
    for msg in messages:
        if msg["role"] == "user" and isinstance(msg["content"], str):
            content: list[dict] = [{"type": "image_url", "image_url": {"url": u}} for u in images]
            content.append({"type": "text", "text": msg["content"]})
            out.append({"role": "user", "content": content})
        else:
            out.append(msg)
    return out


# ----------------------------------------------------------------- servidor
def server_info() -> dict:
    try:
        r = requests.get(config.LLAMA_URL.rstrip("/") + "/health", timeout=10)
        r.raise_for_status()
    except requests.RequestException as exc:
        raise LLMError(f"El servidor no responde en {config.LLAMA_URL}: {exc}") from exc
    modelos = []
    try:
        r = requests.get(config.LLAMA_URL.rstrip("/") + "/v1/models", timeout=10)
        modelos = [m.get("id") for m in r.json().get("data", [])]
    except Exception:
        pass
    return {"salud": "ok", "modelos": modelos}


# ----------------------------------------------------------------- json
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> dict:
    m = _FENCE.search(text)
    cand = m.group(1) if m else text
    start, end = cand.find("{"), cand.rfind("}")
    if start == -1 or end <= start:
        raise LLMError(f"Respuesta sin JSON: {text[:300]!r}")
    try:
        return json.loads(cand[start:end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError(f"JSON inválido ({exc}): {text[:300]!r}") from exc


# ----------------------------------------------------------------- llamada
def chat(messages: list[dict],
         *,
         images: Sequence[str] = (),
         max_tokens: int = 700,
         temperature: float | None = None,
         json_mode: bool = True,
         timeout: int | None = None) -> Any:
    """Devuelve dict si json_mode=True, si no str."""
    timeout = timeout or config.LLAMA_TIMEOUT
    temperature = config.TEMPERATURE if temperature is None else temperature
    url = config.LLAMA_URL.rstrip("/") + "/v1/chat/completions"

    payload = {
        "messages": _messages_with_images(messages, images) if images else messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    ultimo = None
    for intento in range(1, config.REINTENTOS + 1):
        with _SEM:
            try:
                r = requests.post(url, json=payload, timeout=timeout)
            except requests.RequestException as exc:
                ultimo = f"error de red: {exc}"
                if intento < config.REINTENTOS:
                    time.sleep(min(2 * intento, 15))
                    continue
                raise LLMError(ultimo) from exc

        if r.status_code == 400 and json_mode and "response_format" in json.dumps(payload):
            payload.pop("response_format", None)
            json_mode = False
            continue

        if r.status_code >= 500:
            ultimo = f"HTTP {r.status_code}: {r.text[:200]}"
            if intento < config.REINTENTOS:
                time.sleep(min(2 * intento, 15))
                continue
            raise LLMError(ultimo)

        if r.status_code != 200:
            raise LLMError(f"HTTP {r.status_code}: {r.text[:400]}")

        data = r.json()
        choice = data["choices"][0]
        text = (choice.get("message") or {}).get("content")
        if text is None:
            text = choice.get("text", "")
        if choice.get("finish_reason") == "length":
            raise Truncated("Respuesta cortada por max_tokens")

        with _STATS_LOCK:
            _STATS["llamadas"] += 1
        return extract_json(text) if json_mode else text

    raise LLMError(str(ultimo))


def probar_vision(ruta_imagen: str) -> str:
    msgs = [{"role": "user", "content": "Describe en una frase qué se ve en esta imagen."}]
    return chat(msgs, images=[encode_image(ruta_imagen)], max_tokens=120, json_mode=False)
