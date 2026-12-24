import json
import logging
from typing import Any, Dict, Optional
import httpx
from backend.app.config import get_settings

logger = logging.getLogger(__name__)


def llm_is_configured() -> bool:
    settings = get_settings()
    if settings.LLM_PROVIDER.lower() == "heuristic":
        return False
    return bool(settings.LLM_API_KEY and settings.LLM_API_KEY.strip())


def call_llm_json(system_prompt: str, user_prompt: str, temperature: float = 0.1) -> Optional[Dict[str, Any]]:
    """
    Calls an OpenAI-compatible chat completions endpoint (OpenAI, Gemini OpenAI endpoint, Groq, etc.)
    and parses a JSON object response. Returns None if not configured or on failure.
    """
    if not llm_is_configured():
        return None

    settings = get_settings()
    base_url = settings.LLM_BASE_URL.strip()
    if not base_url:
        if settings.LLM_PROVIDER.lower() == "gemini":
            base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
        else:
            base_url = "https://api.openai.com/v1"

    endpoint = base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.LLM_API_KEY.strip()}",
        "Content-Type": "application/json",
    }
    payload: Dict[str, Any] = {
        "model": settings.LLM_MODEL,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(endpoint, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return json.loads(content)
    except Exception as exc:
        logger.warning("LLM JSON call failed, falling back to heuristic mode: %s", exc)
        return None
