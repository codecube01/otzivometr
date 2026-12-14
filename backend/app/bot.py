"""Telegram-бот: подписка на карточку, пример уведомления, отписка."""
import asyncio
import logging
import re
from html import escape

from . import config, db, monitor, pipeline, telegram, twogis
from .text import rating, reviews_count

log = logging.getLogger("otzivometr.bot")

ASK_LINK = ("Пришлите ссылку на карточку в 2ГИС — буду писать, когда там появится новый отзыв, "
            "а к плохому сразу предложу ответ.\n\nСсылка выглядит так: https://2gis.ru/moscow/firm/…")


async def _report_url(branch_id: str, chat_id: int) -> str | None:
    if not config.PUBLIC_URL.startswith("https://"):
        return None  # Telegram не принимает кнопки со ссылками на localhost
    report = db.find_reusable_report(branch_id, config.REPORT_TTL_HOURS)
    if report:
        return f"{config.PUBLIC_URL}/r/{report['slug']}"
    try:
        slug = await pipeline.start_report(branch_id, None, f"bot:{chat_id}")
    except pipeline.ApiError:
        return None
    return f"{config.PUBLIC_URL}/r/{slug}"


async def _subscribe(chat_id: int, branch_id: str) -> None:
    try:
        summary, reviews = await twogis.fetch_latest(branch_id, limit=20)
    except twogis.TwoGisError as exc:
        text = ("Не нашли отзывов по этой ссылке. Проверьте, что она ведёт на карточку компании в 2ГИС."
                if exc.code == "not_found" else "2ГИС сейчас не отвечает. Попробуйте ещё раз через пару минут.")
        await telegram.send(chat_id, text)
        return
    if not reviews and not summary["total"]:
        await telegram.send(chat_id, "Не нашли отзывов по этой ссылке. Проверьте, что она ведёт на карточку компании в 2ГИС.")
        return

    was_watched = bool(db.subscribers_of(branch_id))
    db.subscribe(chat_id, branch_id)
    branch = db.get_branch(branch_id) or {}
    fields = {"rating": summary["rating"], "total": summary["total"]}
    # пока за карточкой никто не следил, она не проверялась: отсчёт начинаем заново, иначе старое придёт как новое
    if (not was_watched or not branch.get("last_review_date")) and reviews:
        fields["last_review_date"] = max(reviews, key=lambda r: twogis.parse_date(r["date"]).timestamp()
                                         if twogis.parse_date(r["date"]) else 0)["date"]
    db.upsert_branch(branch_id, **fields)

    name = branch.get("name")
    subject = f"«{escape(name)}»" if name else f"карточкой 2ГИС № {branch_id}"
    text = (f"Слежу за {subject}. Сейчас рейтинг {rating(summary['rating'])}, {reviews_count(summary['total'])}.\n\n"
            "Напишу, когда появится новый отзыв; на плохой сразу предложу ответ.")
    buttons = [[{"text": "Показать пример уведомления", "callback_data": f"ex:{branch_id}"}]]
    url = await _report_url(branch_id, chat_id)
    if url:
        buttons.append([{"text": "Открыть разбор", "url": url}])
    buttons.append([{"text": "Перестать следить", "callback_data": f"stop:{branch_id}"}])
    await telegram.send(chat_id, text, buttons)


async def _example(chat_id: int, branch_id: str) -> None:
    try:
        _, reviews = await twogis.fetch_latest(branch_id, limit=20)
    except twogis.TwoGisError:
        await telegram.send(chat_id, "2ГИС сейчас не отвечает. Попробуйте ещё раз через пару минут.")
        return
    if not reviews:
        await telegram.send(chat_id, "В карточке пока нет отзывов — показать пример не на чем.")
        return
    negative = [r for r in reviews if 1 <= r["rating"] <= 3 and r["text"].strip()]
    review = negative[0] if negative else reviews[0]
    draft = await monitor.draft_for(review)
    await telegram.send(chat_id, monitor.format_review(review, monitor.branch_name(branch_id), draft=draft, example=True))


async def _list(chat_id: int) -> None:
    branches = db.subscriptions_of(chat_id)
    if not branches:
        await telegram.send(chat_id, "Пока ни за чем не слежу. Пришлите ссылку на карточку в 2ГИС.")
        return
    lines = ["Слежу за карточками:"] + [f"• {escape(monitor.branch_name(b))}" for b in branches]
    buttons = [[{"text": f"Перестать: {monitor.branch_name(b)[:40]}", "callback_data": f"stop:{b}"}] for b in branches]
    await telegram.send(chat_id, "\n".join(lines), buttons)


async def _message(chat_id: int, text: str) -> None:
    text = text.strip()
    command = text.split()[0].split("@")[0] if text.startswith("/") else ""
    if command == "/start":
        payload = text[len(text.split()[0]):].strip()
        if re.fullmatch(r"\d{8,}", payload):
            await _subscribe(chat_id, payload)
        else:
            await telegram.send(chat_id, "Это Отзывометр. " + ASK_LINK)
    elif command == "/list":
        await _list(chat_id)
    elif command == "/stop":
        db.unsubscribe(chat_id)
        await telegram.send(chat_id, "Больше ни за чем не слежу. Чтобы вернуться, пришлите ссылку на карточку.")
    else:
        branch_id = await twogis.parse_branch_id(text) if "2gis" in text.lower() else None
        if branch_id:
            await _subscribe(chat_id, branch_id)
        else:
            await telegram.send(chat_id, ASK_LINK)


async def _callback(query: dict) -> None:
    chat_id = ((query.get("message") or {}).get("chat") or {}).get("id")
    action, _, branch_id = (query.get("data") or "").partition(":")
    try:
        await telegram.call("answerCallbackQuery", callback_query_id=query.get("id"))
    except telegram.TelegramError:
        pass
    if chat_id is None or not branch_id.isdigit():
        return
    if action == "ex":
        await _example(chat_id, branch_id)
    elif action == "stop":
        db.unsubscribe(chat_id, branch_id)
        await telegram.send(chat_id, f"Больше не слежу за: {escape(monitor.branch_name(branch_id))}.")


async def handle_update(update: dict) -> None:
    try:
        if "callback_query" in update:
            await _callback(update["callback_query"])
            return
        message = update.get("message") or {}
        chat_id = (message.get("chat") or {}).get("id")
        if chat_id is None:
            return
        text = message.get("text")
        if text:
            await _message(chat_id, text)
        else:
            await telegram.send(chat_id, ASK_LINK)
    except telegram.Blocked:
        pass
    except Exception:
        log.exception("update %s failed", update.get("update_id"))


async def poll_loop() -> None:
    offset = None
    while True:
        try:
            updates = await telegram.call("getUpdates", _timeout=45, timeout=30, offset=offset,
                                          allowed_updates=["message", "callback_query"])
        except Exception as exc:  # бот не должен умирать до перезапуска из-за одной ошибки
            log.warning("getUpdates: %s", type(exc).__name__)
            await asyncio.sleep(5)
            continue
        for update in updates or []:
            offset = update["update_id"] + 1
            await handle_update(update)
