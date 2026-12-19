"""OpenRouter chat client (stdlib only). The API key is read from the environment or a git-ignored .env file.

The LLM is used ONLY to produce a fraud probability + short rationale from tool outputs that are passed as quoted data.
It has no tools and no write path: escalation rules (decide), grounding validation and human sign-off stay in plain code.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

from ..common import path

URL = "https://openrouter.ai/api/v1/chat/completions"


class LLMError(Exception):
    pass


def load_env():
    fp = path(".env")
    if os.path.exists(fp):
        with open(fp, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, _, v = line.partition("=")
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def api_key():
    load_env()
    return os.environ.get("OPENROUTER_API_KEY", "")


def available():
    return bool(api_key())


def chat(model, messages, temperature, max_tokens=500, timeout=20.0, retries=1, pricing=None):
    """Return dict(text, latency_s, prompt_tokens, completion_tokens, cost_usd). Raises LLMError."""
    key = api_key()
    if not key:
        raise LLMError("OPENROUTER_API_KEY not set")
    body = json.dumps({"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens,
                       "response_format": {"type": "json_object"}, "usage": {"include": True}}).encode()
    last = None
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        req = urllib.request.Request(URL, data=body, headers={"Authorization": f"Bearer {key}",
                                     "Content-Type": "application/json", "X-Title": "Fraud Copilot (synthetic demo)"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.load(r)
            msg = d["choices"][0]["message"]["content"]
            u = d.get("usage") or {}
            return {"text": msg, "latency_s": time.perf_counter() - t0, "prompt_tokens": u.get("prompt_tokens", 0),
                    "completion_tokens": u.get("completion_tokens", 0), "cost_usd": float(u.get("cost") or 0.0),
                    "attempts": attempt + 1}
        except urllib.error.HTTPError as e:
            last = LLMError(f"HTTP {e.code} from OpenRouter")
            if e.code in (400, 401, 402, 403, 404):  # not retryable
                break
        except Exception as e:  # timeout, DNS, bad JSON
            last = LLMError(f"{type(e).__name__}: {e}")
    raise last


def parse_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise LLMError("no JSON object in model output")
    try:
        return json.loads(m.group(0))
    except ValueError as e:
        raise LLMError(f"invalid JSON: {e}")
