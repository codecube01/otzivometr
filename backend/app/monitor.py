"""Слежение за новыми отзывами и уведомления подписчикам."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from html import escape

from . import analysis, config, db, llm, stats, telegram, twogis
from .text import plural, rating, reviews_count

log = logging.getLogger("otzivometr.monitor")

MSK = timezone(timedelta(hours=3))
BULK_FROM = 6          # если новых отзывов столько и больше — одно сводное сообщение
MAX_REVIEW_CHARS = 1500


def branch_name(branch_id: str) -> str:
    branch = db.get_branch(branch_id)
    return (branch or {}).get("name") or f"Карточка 2ГИС № {branch_id}"


def find_new(reviews: list[dict], last_date: str | None) -> list[dict]:
    """Отзывы позже last_date, от старых к новым. Без точки отсчёта новых нет."""
    border = twogis.parse_date(last_date)
    if border is None:
        return []
    fresh = [(twogis.parse_date(r["date"]), r) for r in reviews]
    fresh = [(date, r) for date, r in fresh if date is not None and date > border]
    return [r for _, r in sorted(fresh, key=lambda pair: pair[0])]


def _stars(value: int) -> str:
    return "★" * value + "☆" * (5 - value) if 1 <= value <= 5 else ""


def _needs_reply(review: dict) -> bool:
    return 1 <= review["rating"] <= stats.NEGATIVE_MAX and review["answer"] is None \
        and len(review["text"].strip()) >= stats.MIN_REPLY_TEXT


def format_review(review: dict, name: str, draft: str | None = None, example: bool = False) -> str:
    text = review["text"].strip()
    if len(text) > MAX_REVIEW_CHARS:
        text = text[:MAX_REVIEW_CHARS].rstrip() + "…"
    lines = []
    if example:
        lines += ["Пример уведомления — так придёт настоящий новый отзыв.", ""]
    lines.append(f"<b>Новый отзыв</b> · {escape(name)}")
    lines.append(" ".join(part for part in (_stars(review["rating"]), escape(review["author"])) if part))
    lines.append(f"<blockquote>{escape(text)}</blockquote>" if text else "<i>Без текста, только оценка.</i>")
    if draft:
        lines += ["", "<b>Как можно ответить</b>", escape(draft)]
    return "\n".join(lines)


def format_bulk(reviews: list[dict], name: str) -> str:
    n = len(reviews)
    head = f"<b>{n} {plural(n, ('новый отзыв', 'новых отзыва', 'новых отзывов'))}</b> · {escape(name)}"
    rows = []
    for r in reviews:
        text = " ".join(r["text"].split())
        text = text[:140].rstrip() + "…" if len(text) > 140 else text
        rows.append(f"{_stars(r['rating'])} {escape(r['author'])}: {escape(text) or 'без текста'}")
    return "\n".join([head, "", *rows])


def digest_due(now: datetime, last_digest_at: str | None) -> bool:
    """Понедельник после 10:00 по Москве, если на этой неделе сводку ещё не отправляли."""
    local = now.astimezone(MSK)
    if local.weekday() != 0 or local.hour < 10:
        return False
    last = twogis.parse_date(last_digest_at)
    return last is None or last.astimezone(MSK).date() < local.date()


def format_digest(reviews: list[dict], name: str, summary: dict, now: datetime) -> str | None:
    week_ago = now - timedelta(days=7)
    week = [r for r in reviews if (twogis.parse_date(r["date"]) or week_ago) > week_ago]
    if not week:
        return None
    rated = [r["rating"] for r in week if 1 <= r["rating"] <= 5]
    unanswered = sum(1 for r in week if 1 <= r["rating"] <= stats.NEGATIVE_MAX and r["answer"] is None)
    n = len(week)
    lines = [f"<b>Неделя в отзывах</b> · {escape(name)}", "",
             f"{n} {plural(n, ('новый отзыв', 'новых отзыва', 'новых отзывов'))} за 7 дней"]
    if rated:
        lines.append(f"Средняя оценка недели: {rating(sum(rated) / len(rated))}")
    lines.append(f"Негативных без ответа: {unanswered}")
    lines.append(f"Общий рейтинг: {rating(summary.get('rating'))}, всего {reviews_count(summary.get('total') or 0)}")
    return "\n".join(lines)


async def draft_for(review: dict) -> str | None:
    if not _needs_reply(review):
        return None
    try:
        drafts = await analysis.draft_replies([review], model=config.LLM_MODEL_FAST)
    except llm.LLMError as exc:
        log.warning("draft failed: %s", exc)
        return None
    return drafts[0]["reply"] if drafts else None


async def _broadcast(branch_id: str, html: str) -> None:
    for chat_id in db.subscribers_of(branch_id):
        try:
            await telegram.send(chat_id, html)
        except telegram.Blocked:
            db.unsubscribe(chat_id)
        except telegram.TelegramError as exc:
            log.warning("send to %s failed: %s", chat_id, exc)


async def check_branch(branch_id: str, now: datetime | None = None) -> int:
    """Проверяет карточку, рассылает новые отзывы. Возвращает, сколько новых нашлось."""
    now = now or datetime.now(timezone.utc)
    summary, reviews = await twogis.fetch_latest(branch_id, limit=20)
    branch = db.get_branch(branch_id) or {}
    fresh = find_new(reviews, branch.get("last_review_date"))
    dates = [d for d in (twogis.parse_date(r["date"]) for r in reviews) if d]
    newest = max(reviews, key=lambda r: twogis.parse_date(r["date"]) or datetime.min.replace(tzinfo=timezone.utc))["date"] if dates else None

    fields = {"rating": summary["rating"], "total": summary["total"], "last_checked_at": now.isoformat()}
    if newest and (fresh or not branch.get("last_review_date")):
        fields["last_review_date"] = newest
    db.upsert_branch(branch_id, **fields)

    name = branch_name(branch_id)
    if len(fresh) >= BULK_FROM:
        await _broadcast(branch_id, format_bulk(fresh, name))
    else:
        for review in fresh:
            await _broadcast(branch_id, format_review(review, name, draft=await draft_for(review)))

    if digest_due(now, branch.get("last_digest_at")):
        db.upsert_branch(branch_id, last_digest_at=now.isoformat())
        digest = format_digest(reviews, name, summary, now)
        if digest:
            await _broadcast(branch_id, digest)
    return len(fresh)


async def loop() -> None:
    await asyncio.sleep(60)
    while True:
        for branch_id in db.watched_branches():
            try:
                await check_branch(branch_id)
            except twogis.TwoGisError as exc:
                log.warning("check %s: %s", branch_id, exc.code)
            except Exception:
                log.exception("check %s crashed", branch_id)
            await asyncio.sleep(1)
        await asyncio.sleep(config.MONITOR_INTERVAL_MIN * 60)
