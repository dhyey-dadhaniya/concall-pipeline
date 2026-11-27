"""A very small Gemini client. Change only this file to use another LLM."""
import json
import time

import httpx

from . import config

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def ask_json(prompt, attempts=4):
    """Send a prompt and get back a Python dict."""
    if not config.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is missing. Add it to the .env file.")
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }
    last = "unknown error"
    for attempt in range(attempts):
        try:
            res = httpx.post(URL.format(model=config.GEMINI_MODEL), json=body, timeout=120,
                             headers={"x-goog-api-key": config.GEMINI_API_KEY})
            if res.status_code == 200:
                parts = res.json()["candidates"][0]["content"]["parts"]
                data = json.loads("".join(p.get("text", "") for p in parts))
                if isinstance(data, dict):
                    return data
                last = "model did not return a JSON object"
            elif res.status_code in (429, 500, 503):
                last = f"HTTP {res.status_code} (rate limit or server busy)"
            else:
                # Wrong key or model name: retrying will not help
                raise RuntimeError(f"Gemini error {res.status_code}: {res.text[:300]}")
        except (httpx.HTTPError, KeyError, IndexError, json.JSONDecodeError) as e:
            last = f"{type(e).__name__}: {e}"
        if attempt < attempts - 1:
            time.sleep(15 * (attempt + 1))  # wait longer each time
    raise RuntimeError(f"Gemini failed after {attempts} tries: {last}")
