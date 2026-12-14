"""Отзывы из 2ГИС: разбор ссылки на карточку и постраничная загрузка."""
import re
from contextlib import asynccontextmanager
from datetime import datetime

import httpx

from . import config

API = "https://public-api.reviews.2gis.com/2.0/branches/{branch_id}/reviews"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

_FIRM_RE = re.compile(r"firm/(\d{8,})")
_SHORT_RE = re.compile(r"https?://go\.2gis\.com/\S+")
_BARE_RE = re.compile(r"^\d{8,}$")


class TwoGisError(Exception):
    """code: not_found — карточки нет; source_down — 2ГИС не ответил как надо."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code


@asynccontextmanager
async def _client(client: httpx.AsyncClient | None):
    if client is not None:
        yield client
        return
    async with httpx.AsyncClient(timeout=20, headers={"User-Agent": UA}) as own:
        yield own


async def parse_branch_id(text: str) -> str | None:
    """id филиала из ссылки 2gis.ru/<город>/firm/<id>, короткой ссылки go.2gis.com или голого id."""
    text = (text or "").strip()
    if _BARE_RE.match(text):
        return text
    found = _FIRM_RE.findall(text)
    if found:
        return found[-1]
    short = _SHORT_RE.search(text)
    if not short:
        return None
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True, headers={"User-Agent": UA}) as client:
            resp = await client.get(short.group(0))
    except httpx.HTTPError:
        return None
    found = _FIRM_RE.findall(f"{resp.url} {resp.text[:5000]}")
    return found[-1] if found else None


def _normalize(raw: dict) -> dict:
    answer = raw.get("official_answer") or None
    user = raw.get("user") or {}
    return {
        "id": str(raw["id"]),
        "rating": int(raw.get("rating") or 0),
        "text": (raw.get("text") or "").strip(),
        "date": raw.get("date_created") or "",
        "author": (user.get("first_name") or user.get("name") or "").strip()[:40],
        "likes": int(raw.get("likes_count") or 0),
        "photos": len(raw.get("photos") or []),
        "answer": (answer.get("text") or "").strip() if answer else None,
        "answer_date": answer.get("date_created") if answer else None,
        "org_name": (answer.get("org_name") or "").strip() if answer else "",
    }


async def _page(client: httpx.AsyncClient, branch_id: str, limit: int, url: str | None) -> tuple[dict, list[dict], str | None]:
    params = None
    if url is None:
        url = API.format(branch_id=branch_id)
        params = {
            "limit": limit,
            "sort_by": "date_created",
            "key": config.TWOGIS_REVIEWS_KEY,
            "locale": "ru_RU",
            "fields": "meta.branch_rating,meta.branch_reviews_count,meta.total_count",
        }
    try:
        resp = await client.get(url, params=params)
    except httpx.HTTPError as exc:
        raise TwoGisError("source_down", exc.__class__.__name__) from exc
    if resp.status_code == 404:
        raise TwoGisError("not_found")
    if resp.status_code != 200:
        raise TwoGisError("source_down", f"HTTP {resp.status_code}")
    try:
        data = resp.json()
    except ValueError as exc:
        raise TwoGisError("source_down", "not json") from exc
    meta = data.get("meta") or {}
    reviews = [_normalize(r) for r in data.get("reviews") or [] if not r.get("is_hidden")]
    return meta, reviews, meta.get("next_link")


def _summary(meta: dict) -> dict:
    return {
        "rating": meta.get("branch_rating"),
        "total": meta.get("branch_reviews_count") or meta.get("total_count") or 0,
    }


async def fetch_reviews(branch_id: str, max_reviews: int | None = None, on_progress=None,
                        client: httpx.AsyncClient | None = None) -> tuple[dict, list[dict]]:
    """(сводка карточки, отзывы от новых к старым) — без дублей и скрытых."""
    max_reviews = max_reviews or config.MAX_REVIEWS
    reviews: list[dict] = []
    seen: set[str] = set()
    summary: dict | None = None
    next_url = None
    async with _client(client) as http:
        for _ in range(max_reviews // 50 + 2):  # потолок страниц: API не должен водить по кругу
            meta, page, next_url = await _page(http, branch_id, 50, next_url)
            if summary is None:
                summary = _summary(meta)
            fresh = [review for review in page if review["id"] not in seen]
            seen.update(review["id"] for review in fresh)
            reviews.extend(fresh)
            if on_progress:
                await on_progress(summary, min(len(reviews), max_reviews))
            if not fresh or not next_url or len(reviews) >= max_reviews:
                break
    summary = summary or {"rating": None, "total": 0}
    if not reviews and not summary["total"]:
        raise TwoGisError("not_found")
    return summary, reviews[:max_reviews]


async def fetch_latest(branch_id: str, limit: int = 20, client: httpx.AsyncClient | None = None) -> tuple[dict, list[dict]]:
    """Первая страница — для мониторинга новых отзывов."""
    async with _client(client) as http:
        meta, page, _ = await _page(http, branch_id, limit, None)
    return _summary(meta), page


def parse_date(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
