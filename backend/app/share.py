"""Страница отчёта для мессенджеров: заголовок и описание подставляются на сервере."""
from html import escape

from . import config, db, pipeline
from .text import rating, reviews_count

SITE_TITLE = "Отзывометр — разбор отзывов из 2ГИС"
SITE_DESCRIPTION = ("Вставьте ссылку на карточку в 2ГИС и узнайте, за что вас любят клиенты и из-за чего уходят: "
                    "темы с цитатами, три шага на неделю и готовые ответы на негатив.")
EXAMPLE_TTL_HOURS = 7 * 24


def _texts(report: dict | None) -> tuple[str, str, str]:
    """(title страницы, og:title, описание)"""
    data = (report or {}).get("data") if (report or {}).get("status") == "done" else None
    if not data:
        return SITE_TITLE, SITE_TITLE, SITE_DESCRIPTION
    analysis, stats = data.get("analysis") or {}, data.get("stats")
    description = analysis.get("headline") or SITE_DESCRIPTION
    if not stats:
        return "Разбор отзывов — Отзывометр", "Разбор отзывов", description
    name = analysis.get("business_name") or "Карточка 2ГИС"
    title = f"{name}: рейтинг {rating(stats.get('rating'))} · {reviews_count(stats.get('total') or 0)}"
    return f"{title} — Отзывометр", title, description


def render_index(index_html: str, report: dict | None, slug: str | None) -> str:
    title, og_title, description = _texts(report)
    url = f"{config.PUBLIC_URL}/r/{slug}" if slug else config.PUBLIC_URL + "/"
    meta = "\n    ".join([
        f"<title>{escape(title)}</title>",
        f'<meta name="description" content="{escape(description)}">',
        f'<meta property="og:title" content="{escape(og_title)}">',
        f'<meta property="og:description" content="{escape(description)}">',
        f'<meta property="og:url" content="{escape(url)}">',
        f'<meta property="og:image" content="{config.PUBLIC_URL}/og.png">',
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="Отзывометр">',
        '<meta name="twitter:card" content="summary_large_image">',
    ])
    return index_html.replace("<!--meta-->", meta)


async def ensure_example(state: dict) -> None:
    """Пример на главной: готовый отчёт по EXAMPLE_BRANCH_ID не старше недели, иначе строим заново."""
    branch_id = config.EXAMPLE_BRANCH_ID
    if not branch_id:
        return
    report = db.find_reusable_report(branch_id, EXAMPLE_TTL_HOURS)
    if report:
        state["example_slug"] = report["slug"]
        return
    try:
        state["example_slug"] = await pipeline.start_report(branch_id, None, "example")
    except pipeline.ApiError:
        state["example_slug"] = ""
