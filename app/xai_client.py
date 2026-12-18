# app/xai_client.py
from __future__ import annotations

import os
import requests


XAI_BASE_URL = os.getenv("XAI_BASE_URL", "https://api.x.ai/v1")


def xai_chat(messages, temperature=0.2, max_tokens=3000, response_format=None) -> str:
    api_key = os.getenv("XAI_API_KEY")
    model = os.getenv("XAI_MODEL", "grok-4-1-fast")
    if not api_key:
        raise RuntimeError("XAI_API_KEY não definido no .env")

    url = f"{XAI_BASE_URL}/chat/completions"

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    # >>> IMPORTANT: força JSON válido quando suportado
    if response_format is not None:
        payload["response_format"] = response_format

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    r = requests.post(url, json=payload, headers=headers, timeout=120)
    r.raise_for_status()
    data = r.json()

    return data["choices"][0]["message"]["content"]
