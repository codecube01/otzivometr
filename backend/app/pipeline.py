"""От ссылки до готового отчёта: проверка запроса, лимиты, фоновая сборка."""
import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from . import analysis, config, db, llm, stats, twogis
from .limits import RateLimiter

log = logging.getLogger("otzivometr.pipeline")

MIN_TEXTED = 5
LLM_CALLS_PER_REPORT = 2   # разбор тем и черновики ответов
MIN_PASTED_CHARS = 40
ip_limiter = RateLimiter(config.REPORTS_PER_IP_PER_HOUR, 3600)
_tasks: set[asyncio.Task] = set()


class ApiError(Exception):
    def __init__(self, code: str, status: int):
        super().__init__(code)
        self.code, self.status = code, status


class _Stop(Exception):
    """Сборка отчёта остановлена с понятным пользователю кодом ошибки."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


async def start_report(url: str | None, text: str | None, ip: str) -> str:
    branch_id = None
    text = (text or "").strip() or None
    if text is None:
        branch_id = await twogis.parse_branch_id(url or "")
        if branch_id is None:
            raise ApiError("bad_link", 422)
        reusable = db.find_reusable_report(branch_id, config.REPORT_TTL_HOURS)
        if reusable:
            return reusable["slug"]
    elif len(text) < MIN_PASTED_CHARS:
        raise ApiError("bad_text", 422)

    day_ago = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    if db.count_reports_since(day_ago) >= config.REPORTS_PER_DAY or not ip_limiter.allow(ip, time.time()):
        raise ApiError("rate_limited", 429)

    if db.llm_usage()["left"] < LLM_CALLS_PER_REPORT:
        raise ApiError("ai_limit", 503)

    slug = db.create_report(branch_id)
    task = asyncio.create_task(build_report(slug, branch_id, text))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return slug


def _full_quote(review: dict) -> dict:
    return {"review_id": review["id"], "text": " ".join(review["text"].split())[:analysis.MAX_TEXT], "fragment": "",
            "author": review["author"], "date": review["date"], "rating": review["rating"]}


async def _build(slug: str, branch_id: str | None, text: str | None) -> dict:
    now = datetime.now(timezone.utc)
    progress = {"found": False, "rating": None, "total": 0, "loaded": 0, "stage": "fetching"}

    if branch_id:
        async def on_progress(summary: dict, loaded: int) -> None:
            progress.update(found=True, rating=summary["rating"], total=summary["total"], loaded=loaded)
            db.update_report(slug, progress=progress)

        try:
            summary, reviews = await twogis.fetch_reviews(branch_id, on_progress=on_progress)
        except twogis.TwoGisError as exc:
            raise _Stop(exc.code) from exc
        report_stats = stats.compute_stats(reviews, summary, now)
    else:
        reviews, summary, report_stats = analysis.parse_pasted(text)[:config.MAX_REVIEWS], None, None

    texted = stats.texted(reviews)
    progress.update(found=True, loaded=len(reviews), with_text=len(texted))
    if len(texted) < MIN_TEXTED:
        db.update_report(slug, progress=progress)
        raise _Stop("too_few")

    progress["stage"] = "analyzing"
    db.update_report(slug, status="analyzing", progress=progress)
    by_id = {r["id"]: r for r in reviews}
    try:
        if branch_id:
            negatives = stats.unanswered_negatives(reviews)
            result, drafts = await asyncio.gather(analysis.analyze(reviews, now), analysis.draft_replies(negatives))
        else:
            result = await analysis.analyze(reviews, now)
            negatives = [by_id[i] for i in result["negative_review_ids"]
                         if len(by_id[i]["text"].strip()) >= stats.MIN_REPLY_TEXT][:6]
            drafts = await analysis.draft_replies(negatives)
    except llm.LLMLimitError as exc:
        raise _Stop("ai_limit") from exc
    except llm.LLMError as exc:
        log.warning("llm failed for %s: %s", slug, exc)
        raise _Stop("llm_failed") from exc

    result.pop("negative_review_ids", None)
    if branch_id:
        fields = {"rating": summary["rating"], "total": summary["total"]}
        if result["business_name"]:
            fields["name"] = result["business_name"]
        db.upsert_branch(branch_id, **fields)
    return {
        "branch_id": branch_id,
        "mode": "2gis" if branch_id else "text",
        "stats": report_stats,
        "analysis": result,
        "replies": [{"review": _full_quote(by_id[d["review_id"]]), "reply": d["reply"]}
                    for d in drafts if d["review_id"] in by_id],
        "generated_at": now.isoformat(),
    }


async def build_report(slug: str, branch_id: str | None, text: str | None) -> None:
    try:
        data = await _build(slug, branch_id, text)
    except _Stop as stop:
        db.update_report(slug, status="error", error=stop.code)
    except Exception:
        log.exception("report %s crashed", slug)
        db.update_report(slug, status="error", error="internal")
    else:
        db.update_report(slug, status="done", data=data)
