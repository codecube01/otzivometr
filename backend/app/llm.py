"""Вызов модели через OpenRouter со строгой JSON-схемой ответа."""
import asyncio
import json

import httpx

from . import config, db

RETRY_DELAY = 1.5


class LLMError(Exception):
    pass


class LLMLimitError(LLMError):
    """Пожизненный лимит обращений к ИИ исчерпан."""


async def _once(client: httpx.AsyncClient, payload: dict) -> dict:
    resp = await client.post(
        f"{config.OPENROUTER_BASE_URL}/chat/completions",
        headers={"Authorization": f"Bearer {config.OPENROUTER_API_KEY}"},
        json=payload,
    )
    if resp.status_code != 200:
        raise LLMError(f"HTTP {resp.status_code}")
    try:
        choice = resp.json()["choices"][0]
        if choice.get("finish_reason") == "length":
            raise LLMError("ответ модели обрезан по лимиту")
        data = json.loads(choice["message"]["content"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise LLMError("ответ модели не разобрался как JSON") from exc
    if not isinstance(data, dict):
        raise LLMError("ответ модели не объект")
    return data


async def complete_json(model: str, system: str, user: str, schema_name: str, schema: dict,
                        max_tokens: int = 12000, client: httpx.AsyncClient | None = None) -> dict:
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0.3,
        "max_tokens": max_tokens,
        # Минимум «размышлений»: при обычном уровне они съедают лимит ответа, и JSON приходит обрезанным.
        "reasoning": {"effort": "low"},
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": schema_name, "strict": True, "schema": schema}},
    }
    if not db.take_llm_call():   # одно обращение = один вызов, повторная попытка не считается отдельно
        raise LLMLimitError("лимит обращений к ИИ исчерпан")
    own = client is None
    http = client or httpx.AsyncClient(timeout=120)
    try:
        for attempt in (1, 2):
            try:
                return await _once(http, payload)
            except (LLMError, httpx.HTTPError) as exc:
                if attempt == 2:
                    raise LLMError(str(exc) or exc.__class__.__name__) from exc
                await asyncio.sleep(RETRY_DELAY)
    finally:
        if own:
            await http.aclose()
    raise LLMError("unreachable")
