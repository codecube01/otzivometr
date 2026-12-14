"""Тонкая обёртка над Telegram Bot API."""
import re

import httpx

from . import config

LIMIT = 4096
_username: str | None = None


class TelegramError(Exception):
    pass


class Blocked(TelegramError):
    """Пользователь заблокировал бота или удалил чат."""


async def call(method: str, _timeout: float = 20, **params) -> dict:
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{method}"
    try:
        async with httpx.AsyncClient(timeout=_timeout) as client:
            resp = await client.post(url, json=params)
            data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise TelegramError(exc.__class__.__name__) from exc  # без текста исключения: в нём URL с токеном
    if data.get("ok"):
        return data.get("result")
    if data.get("error_code") == 403:
        raise Blocked(data.get("description", ""))
    raise TelegramError(f"{data.get('error_code')}: {data.get('description')}")


def truncate(html: str, limit: int = LIMIT) -> str:
    """Режет сообщение до лимита Telegram, не оставляя оборванных тегов и сущностей."""
    if len(html) <= limit:
        return html
    head = html[:limit - 40]
    head = re.sub(r"<[^>]*$", "", head)            # оборванный тег
    head = re.sub(r"&[a-z#0-9]*$", "", head)       # оборванная сущность
    open_tags: list[str] = []
    for closing, name in re.findall(r"<(/?)([a-z]+)[^>]*>", head):
        if closing:
            if open_tags and open_tags[-1] == name:
                open_tags.pop()
        else:
            open_tags.append(name)
    return head.rstrip() + "…" + "".join(f"</{name}>" for name in reversed(open_tags))


async def send(chat_id: int, html: str, buttons: list[list[dict]] | None = None) -> None:
    params = {"chat_id": chat_id, "text": truncate(html), "parse_mode": "HTML",
              "link_preview_options": {"is_disabled": True}}
    if buttons:
        params["reply_markup"] = {"inline_keyboard": buttons}
    await call("sendMessage", **params)


async def bot_username() -> str:
    global _username
    if _username is None:
        _username = (await call("getMe")).get("username", "")
    return _username
