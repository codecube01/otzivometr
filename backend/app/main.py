import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from . import bot, config, db, monitor, pipeline, share, telegram

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # иначе в лог попадают полные URL запросов
log = logging.getLogger("otzivometr")

state = {"bot_username": "", "example_slug": ""}


def background_jobs() -> list:
    """Корутины, которые живут вместе с процессом (бот, мониторинг, пример)."""
    if not config.TELEGRAM_BOT_TOKEN:
        return []
    return [bot.poll_loop(), monitor.loop()]


@asynccontextmanager
async def lifespan(app: FastAPI):
    if db._conn is None:
        db.init()
    db.fail_unfinished_reports()
    if config.TELEGRAM_BOT_TOKEN:
        try:
            state["bot_username"] = await telegram.bot_username()
        except telegram.TelegramError as exc:
            log.warning("бот недоступен: %s", exc)
    await share.ensure_example(state)
    tasks = [asyncio.create_task(job) for job in background_jobs()]
    yield
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="Отзывометр", lifespan=lifespan, docs_url=None, redoc_url=None)


class ReportRequest(BaseModel):
    url: str | None = Field(default=None, max_length=2000)
    text: str | None = Field(default=None, max_length=200_000)


def client_ip(request: Request) -> str:
    """Адрес, который дописал наш nginx. Начало X-Forwarded-For присылает сам клиент — ему не верим."""
    real = request.headers.get("x-real-ip", "").strip()
    if real:
        return real
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


@app.get("/api/health")
async def health():
    return {"ok": True}


@app.get("/api/config")
async def get_config():
    example = db.get_report(state["example_slug"]) if state["example_slug"] else None
    ready = bool(example) and example["status"] == "done"
    return {"bot_username": state["bot_username"], "example_slug": state["example_slug"] if ready else "",
            "checks_left": db.llm_usage()["left"] // pipeline.LLM_CALLS_PER_REPORT}


@app.post("/api/reports")
async def create_report(body: ReportRequest, request: Request):
    try:
        slug = await pipeline.start_report(body.url, body.text, client_ip(request))
    except pipeline.ApiError as exc:
        raise HTTPException(exc.status, exc.code) from exc
    return {"slug": slug}


@app.get("/api/reports/{slug}")
async def get_report(slug: str):
    report = db.get_report(slug)
    if report is None:
        raise HTTPException(404, "not_found")
    body = {"status": report["status"], "progress": report["progress"]}
    if report["status"] == "done":
        body["report"] = report["data"]
    if report["status"] == "error":
        body["error"] = report["error"]
    return body


def _index(report: dict | None, slug: str | None) -> HTMLResponse:
    index = config.DIST_DIR / "index.html"
    if not index.exists():
        raise HTTPException(404, "frontend is not built")
    return HTMLResponse(share.render_index(index.read_text(encoding="utf-8"), report, slug),
                        headers={"Cache-Control": "no-cache"})


@app.get("/")
async def home():
    return _index(None, None)


@app.get("/r/{slug}")
async def report_page(slug: str):
    return _index(db.get_report(slug), slug)


@app.get("/{path:path}")
async def static_file(path: str):
    root = config.DIST_DIR.resolve()
    target = (root / path).resolve()
    if not target.is_file() or root not in target.parents:
        raise HTTPException(404, "not_found")
    headers = {"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else {}
    return FileResponse(target, headers=headers)
