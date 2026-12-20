"""Thin client for the local Ollama server running inside GitHub Actions."""
import requests
from . import config
from .util import extract_json, log

class LLMUnavailable(Exception):
    pass

def available():
    try:
        return requests.get(config.OLLAMA_HOST + "/api/tags", timeout=5).status_code == 200
    except Exception:
        return False

def chat(prompt, system="", model=None, json_mode=False, temperature=0.6, max_tokens=900, timeout=1500):
    model = model or config.FAST_MODEL
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": prompt})
    payload = {"model": model, "messages": msgs, "stream": False, "keep_alive": "45m",
               "options": {"temperature": temperature, "top_p": 0.9, "num_ctx": 8192,
                           "num_predict": max_tokens, "repeat_penalty": 1.08}}
    if json_mode:
        payload["format"] = "json"
    last = None
    for attempt in range(3):
        try:
            r = requests.post(config.OLLAMA_HOST + "/api/chat", json=payload, timeout=timeout)
            if r.status_code == 200:
                txt = (r.json().get("message") or {}).get("content", "").strip()
                if txt:
                    return txt
            last = f"HTTP {r.status_code}"
        except Exception as e:
            last = str(e)
        log(f"llm retry {attempt + 1} ({model}): {last}")
    raise LLMUnavailable(last or "no response")

def chat_json(prompt, system="", model=None, temperature=0.4, max_tokens=900):
    for t in (temperature, 0.2):
        try:
            out = extract_json(chat(prompt, system, model, True, t, max_tokens))
        except LLMUnavailable:
            raise
        if out is not None:
            return out
    return None
