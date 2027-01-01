"""Chat model client for LastNighter.

The live demo uses Groq's free API (an OpenAI-compatible endpoint), so the large language model runs
on Groq's servers and the app itself needs no GPU. Set GROQ_API_KEY (on Hugging Face: Settings ->
Variables and secrets -> New secret). LLM_BASE_URL / LLM_MODELS can point it at any other
OpenAI-compatible server instead.
"""
import json
import os
import re
import time

import requests

BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
# Tried in order. The big model writes better quiz questions; the small one has much higher free limits.
PREFERRED = [m.strip() for m in os.environ.get(
    "LLM_MODELS", "openai/gpt-oss-120b,qwen/qwen3.8-27b,openai/gpt-oss-20b,llama-3.3-70b-versatile,"
                  "llama-3.1-8b-instant").split(",") if m.strip()]

STUDY_SYSTEM = ("You are a careful study assistant for university students. You only use facts from the student's "
                "notes, you never invent facts, and you write in clear, simple English.")


class LLMError(Exception):
    """A problem the user should see in plain words."""


def _key():
    return os.environ.get("GROQ_API_KEY") or os.environ.get("LLM_API_KEY")


def available():
    return bool(_key())


_models_cache = {"at": 0.0, "models": None}


def _models():
    """The preferred models this account can use (checked at most once an hour)."""
    if _models_cache["models"] and time.time() - _models_cache["at"] < 3600:
        return _models_cache["models"]
    try:
        r = requests.get(f"{BASE_URL}/models", headers={"Authorization": f"Bearer {_key()}"}, timeout=15)
        r.raise_for_status()
        ids = {m["id"] for m in r.json().get("data", [])}
        models = [m for m in PREFERRED if m in ids] or PREFERRED
    except Exception:
        models = PREFERRED
    _models_cache.update(at=time.time(), models=models)
    return models


_cooldown = {}   # model -> time when it may be used again (after a rate limit)
_no_reasoning_param = set()


def chat(prompt, system=STUDY_SYSTEM, max_tokens=800, temperature=0.2, json_mode=False):
    """Send one prompt to the chat model and return its reply text.

    Free models are often "busy" for a few seconds. Instead of waiting on a busy model, move straight to the
    next one, and only wait when every model is resting.
    """
    if not available():
        raise LLMError("The AI model is not set up yet: add a GROQ_API_KEY secret to the app.")
    body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "max_tokens": max_tokens, "temperature": temperature}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    last_error, deadline = "unknown error", time.time() + 60
    for _ in range(3):
        models = _models()
        ready = [m for m in models if _cooldown.get(m, 0) - time.time() <= SHORT_WAIT]
        if not ready:                                      # every model is resting: wait for the first one back
            soonest = min(models, key=lambda m: _cooldown.get(m, 0))
            if _cooldown.get(soonest, 0) > deadline:
                break
            ready = [soonest]
        for model in ready:
            text, error = _ask(model, body, json_mode)
            if text is not None:
                return text
            last_error = error
        if time.time() > deadline:
            break
    raise LLMError(f"The AI model could not answer right now ({last_error}). Please try again in a minute.")


SHORT_WAIT = 3   # seconds we are willing to wait for a busy model before trying the next one


def _ask(model, body, json_mode):
    """Try one model. Returns (text, None), or (None, reason) when the next model should be tried."""
    error = "the free AI quota is busy"
    for _ in range(3):
        wait = _cooldown.get(model, 0) - time.time()
        if wait > 0:
            time.sleep(wait)
        payload = {**body, "model": model}
        if model not in _no_reasoning_param:
            if "gpt-oss" in model:                         # reasoning models: think briefly, leave room for the answer
                payload["reasoning_effort"] = "low"
                payload["max_tokens"] = body["max_tokens"] + 1200
            elif "qwen3" in model:
                payload["reasoning_effort"] = "none"
        try:
            r = requests.post(f"{BASE_URL}/chat/completions", json=payload, timeout=45,
                              headers={"Authorization": f"Bearer {_key()}"})
        except requests.RequestException as e:
            _cooldown[model] = time.time() + 15
            return None, f"network error ({type(e).__name__})"
        if r.status_code == 200:
            return r.json()["choices"][0]["message"]["content"].strip(), None
        if r.status_code == 429:                           # busy: a short wait is fine, else try the next model
            retry = _retry_after(r)
            _cooldown[model] = time.time() + retry
            if retry > SHORT_WAIT:
                return None, error
            continue
        if r.status_code == 400 and "reasoning" in r.text.lower() and model not in _no_reasoning_param:
            _no_reasoning_param.add(model)                 # this model does not take the setting: ask again without it
            continue
        if r.status_code == 400 and json_mode and "json" in r.text.lower() and "response_format" in body:
            body.pop("response_format", None)              # model refused JSON mode: ask again without it
            continue
        if r.status_code in (400, 404) and "model" in r.text.lower():
            _cooldown[model] = time.time() + 3600
            return None, f"model {model} is not available"
        if r.status_code == 401:
            raise LLMError("The AI key was rejected. Check the GROQ_API_KEY secret.")
        _cooldown[model] = time.time() + 20                # server error: give this model a short rest
        return None, f"AI service error {r.status_code}"
    return None, error


def _retry_after(r):
    for h in ("retry-after", "x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
        v = r.headers.get(h)
        if v:
            m = re.match(r"(?:(\d+)m)?([\d.]+)s?$", v.strip())
            if m:
                return float(m.group(1) or 0) * 60 + float(m.group(2))
    return 10.0


def chat_json(prompt, max_tokens=1500, **kw):
    """Ask for JSON and parse it, even if the model wraps it in text or adds a trailing comma."""
    text = chat(prompt, max_tokens=max_tokens, json_mode=True, **kw)
    return parse_json(text)


def parse_json(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    m = re.search(r"[\[{].*[\]}]", text, re.S)
    if not m:
        return {}
    for candidate in (m.group(0), re.sub(r",\s*([\]}])", r"\1", m.group(0))):
        try:
            return json.loads(candidate)
        except Exception:
            pass
    return {}
