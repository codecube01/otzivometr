"""ИИ-разбор отзывов. Модель группирует и формулирует; всё, что она вернула, сверяется с исходными отзывами."""
import re
from datetime import datetime, timedelta

from . import config, llm
from .stats import texted
from .twogis import parse_date

MAX_TEXT = 600
QUOTE_LEN = 220
MAX_THEMES, MAX_QUOTES, MAX_PHRASES, MAX_ACTIONS = 3, 2, 5, 3
TREND_DAYS = 90

_QUOTE = {"type": "object", "additionalProperties": False, "required": ["review_id", "fragment"],
          "properties": {"review_id": {"type": "string"}, "fragment": {"type": "string"}}}
_IDS = {"type": "array", "items": {"type": "string"}}


def _theme_schema(with_fix: bool) -> dict:
    props = {"title": {"type": "string"}, "summary": {"type": "string"}, "review_ids": _IDS,
             "quotes": {"type": "array", "items": _QUOTE}}
    if with_fix:
        props["fix"] = {"type": "string"}
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


ANALYSIS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["business_name", "niche", "headline", "loved", "pains", "ad_phrases", "actions", "negative_review_ids"],
    "properties": {
        "business_name": {"type": "string"},
        "niche": {"type": "string"},
        "headline": {"type": "string"},
        "loved": {"type": "array", "items": _theme_schema(False)},
        "pains": {"type": "array", "items": _theme_schema(True)},
        "ad_phrases": {"type": "array", "items": _QUOTE},
        "actions": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["title", "how", "effect"],
            "properties": {"title": {"type": "string"}, "how": {"type": "string"}, "effect": {"type": "string"}}}},
        "negative_review_ids": _IDS,
    },
}

REPLIES_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["replies"],
    "properties": {"replies": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["review_id", "reply"],
        "properties": {"review_id": {"type": "string"}, "reply": {"type": "string"}}}}},
}

SYSTEM_ANALYSIS = """Ты разбираешь отзывы клиентов для владельца небольшого бизнеса в сфере услуг. \
Он не маркетолог: пиши простым русским языком, коротко, без канцелярита, англицизмов и восклицательных знаков.

На входе отзывы по одному в строке: [id] ★оценка дата: текст. ★? значит, что оценка неизвестна.

Верни JSON:
- business_name — название бизнеса, только если оно прямо встречается в отзывах. Иначе пустая строка. Не угадывай.
- niche — чем занимается бизнес, 1–3 слова со строчной буквы («салон красоты», «стоматология», «автосервис»).
- headline — один главный вывод из отзывов, одно предложение до 140 знаков, обращённое к владельцу. \
Конкретно: что держит клиентов и что их отталкивает. Без общих слов.
- loved — до 3 тем, за что хвалят. pains — до 3 тем, на что жалуются. Если повторяющихся жалоб нет, pains пустой — не выдумывай.
  Тема — конкретная и узнаваемая: «мастера помнят пожелания», «долго ждут администратора». Не «сервис», не «качество».
  title — до 6 слов, без точки. summary — одно предложение: что именно говорят клиенты.
  review_ids — id ВСЕХ отзывов, где эта тема есть. Тема должна встречаться минимум в двух отзывах.
  quotes — 2 самые живые цитаты: review_id и fragment.
  fix (только в pains) — что сделать на этой неделе без бюджета, одно предложение с глаголом в начале.
- ad_phrases — до 5 фраз клиентов, которые можно дословно взять в рекламу или на сайт: review_id и fragment. \
Выбирай конкретные и тёплые («ушла с ощущением, что обо мне позаботились»), не «всё супер».
- actions — ровно 3 действия на ближайшую неделю, от самого важного. title — до 7 слов с глаголом в начале; \
how — как именно сделать, 1–2 предложения; effect — что изменится для клиента, одно предложение. \
Действия вытекают из жалоб и из того, что хвалят; выполнимы без бюджета и новых сотрудников.
- negative_review_ids — id отзывов с жалобой или недовольством.

Жёсткие правила:
- fragment — ДОСЛОВНЫЙ кусок текста отзыва, 3–15 слов подряд, без изменений, исправлений и многоточий.
- Используй только id из входных данных.
- Ничего не придумывай: ни фактов, ни цифр, ни имён, которых нет в отзывах."""

SYSTEM_REPLIES = """Ты помогаешь владельцу небольшого бизнеса отвечать на плохие отзывы на картах. \
На входе отзывы: [id] ★оценка дата: текст. Напиши ответ на каждый от лица владельца.

Каким должен быть ответ:
- 2–4 предложения, живой человеческий язык, на «вы». Без канцелярита («приносим извинения за доставленные неудобства»), \
без шаблонных зачинов («Благодарим за обратную связь»), без восклицательных знаков и смайлов.
- Назови конкретную проблему из отзыва своими словами — так видно, что отзыв прочитали.
- Если клиент прав — признай это прямо. Если ситуация спорная — не спорь и не оправдывайся, скажи, что разберётесь.
- Не обещай компенсаций, скидок и сроков. Не выдумывай фактов, имён и причин, которых нет в отзыве.
- В конце предложи продолжить разговор лично: написать в сообщения или позвонить (без номеров и ссылок).
- Если по имени автора понятно, как обратиться, обращения всё равно не нужно — начинай сразу с сути.

Верни JSON: replies — список {review_id, reply}, по одному на каждый отзыв."""


def _norm(text: str) -> str:
    return " ".join((text or "").split())


def _date_part(value: str) -> str:
    return value[:10] if value else "без даты"


def review_lines(reviews: list[dict]) -> str:
    lines = []
    for r in reviews:
        stars = f"★{r['rating']}" if 1 <= r["rating"] <= 5 else "★?"
        lines.append(f"[{r['id']}] {stars} {_date_part(r['date'])}: {_norm(r['text'])[:MAX_TEXT]}")
    return "\n".join(lines)


def _cut(text: str, limit: int = QUOTE_LEN) -> str:
    if len(text) <= limit:
        return text
    head = text[:limit]
    if " " in head:
        head = head[:head.rindex(" ")]
    return head.rstrip(" ,;:—-") + "…"


def _excerpt(text: str, fragment: str) -> str:
    """Отрывок отзыва до ~220 знаков, внутри которого целиком лежит fragment."""
    if len(text) <= QUOTE_LEN:
        return text
    pos = text.index(fragment)
    if pos + len(fragment) <= QUOTE_LEN:
        return _cut(text)
    start = max(0, pos - (QUOTE_LEN - len(fragment)) // 2)
    if start:
        space = text.rfind(" ", 0, start + 1)
        start = space + 1 if space != -1 else start
    body = text[start:]
    tail = _cut(body, max(QUOTE_LEN, pos - start + len(fragment)))
    return ("…" if start else "") + tail


def _quote(review: dict, fragment: str) -> dict:
    text = _norm(review["text"])
    fragment = _norm(fragment)
    if fragment and fragment in text:
        shown = _excerpt(text, fragment)
    else:
        fragment, shown = "", _cut(text)
    return {"review_id": review["id"], "text": shown, "fragment": fragment,
            "author": review["author"], "date": review["date"], "rating": review["rating"]}


def theme_trend(review_ids: list[str], reviews: list[dict], now: datetime) -> str | None:
    border = now - timedelta(days=TREND_DAYS)
    ids = set(review_ids)
    recent = old = hits_recent = hits_old = 0
    for r in reviews:
        date = parse_date(r["date"])
        if date is None:
            continue
        if date.tzinfo is None:
            date = date.replace(tzinfo=now.tzinfo)
        if date >= border:
            recent += 1
            hits_recent += r["id"] in ids
        else:
            old += 1
            hits_old += r["id"] in ids
    if not recent or not old:
        return None
    share_recent, share_old = hits_recent / recent, hits_old / old
    if hits_recent >= 3 and share_recent > share_old * 1.5:
        return "up"
    if hits_old >= 3 and share_recent <= share_old / 2:
        return "down"
    return None


def _clean(value, limit: int = 400) -> str:
    return _norm(str(value or ""))[:limit]


def _theme(raw: dict, by_id: dict, reviews: list[dict], now: datetime, with_fix: bool) -> dict | None:
    ids = list(dict.fromkeys(i for i in raw.get("review_ids") or [] if i in by_id))
    if not ids:
        return None
    quotes, used = [], set()
    for q in raw.get("quotes") or []:
        rid = q.get("review_id")
        if rid in by_id and rid not in used:
            used.add(rid)
            quotes.append(_quote(by_id[rid], q.get("fragment", "")))
    quotes.sort(key=lambda q: not q["fragment"])  # дословные — вперёд
    for rid in ids:
        if len(quotes) >= MAX_QUOTES:
            break
        if rid not in used:
            used.add(rid)
            quotes.append(_quote(by_id[rid], ""))
    title = _clean(raw.get("title"), 80).rstrip(".")
    theme = {"title": title[:1].upper() + title[1:], "summary": _clean(raw.get("summary")),
             "mentions": len(ids), "trend": theme_trend(ids, reviews, now), "quotes": quotes[:MAX_QUOTES]}
    if with_fix:
        theme["fix"] = _clean(raw.get("fix"))
    return theme


def validate_analysis(raw: dict, reviews: list[dict], now: datetime) -> dict:
    by_id = {r["id"]: r for r in reviews}

    def themes(key: str, with_fix: bool) -> list[dict]:
        built = [_theme(t, by_id, reviews, now, with_fix) for t in raw.get(key) or [] if isinstance(t, dict)]
        return [t for t in built if t][:MAX_THEMES]

    phrases, seen = [], set()
    for p in raw.get("ad_phrases") or []:
        review = by_id.get(p.get("review_id"))
        fragment = _norm(p.get("fragment", ""))
        if not review or len(fragment.split()) < 2 or fragment not in _norm(review["text"]) or fragment.lower() in seen:
            continue
        seen.add(fragment.lower())
        phrases.append({"review_id": review["id"], "text": fragment, "fragment": fragment,
                        "author": review["author"], "date": review["date"], "rating": review["rating"]})

    actions = [{"title": _clean(a.get("title"), 120).rstrip("."), "how": _clean(a.get("how")), "effect": _clean(a.get("effect"))}
               for a in raw.get("actions") or [] if isinstance(a, dict) and a.get("title")]

    return {
        "business_name": _clean(raw.get("business_name"), 80),
        "niche": _clean(raw.get("niche"), 60),
        "headline": _clean(raw.get("headline"), 240),
        "loved": themes("loved", False),
        "pains": themes("pains", True),
        "ad_phrases": phrases[:MAX_PHRASES],
        "actions": actions[:MAX_ACTIONS],
        "negative_review_ids": [i for i in raw.get("negative_review_ids") or [] if i in by_id],
    }


def _aliased(reviews: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """Короткие номера вместо настоящих id: модели проще, а токенов на входе и выходе меньше."""
    back = {str(n): r["id"] for n, r in enumerate(reviews, start=1)}
    return [{**r, "id": str(n)} for n, r in enumerate(reviews, start=1)], back


def _restore_ids(node, back: dict[str, str]):
    if isinstance(node, dict):
        return {k: (back.get(v, "") if k == "review_id" else
                    [back.get(i, "") for i in v] if k in ("review_ids", "negative_review_ids") and isinstance(v, list)
                    else _restore_ids(v, back))
                for k, v in node.items()}
    if isinstance(node, list):
        return [_restore_ids(item, back) for item in node]
    return node


async def analyze(reviews: list[dict], now: datetime) -> dict:
    reviews = texted(reviews)
    aliased, back = _aliased(reviews)
    raw = await llm.complete_json(config.LLM_MODEL, SYSTEM_ANALYSIS, review_lines(aliased), "analysis", ANALYSIS_SCHEMA)
    return validate_analysis(_restore_ids(raw, back), reviews, now)


async def draft_replies(reviews: list[dict], model: str | None = None) -> list[dict]:
    if not reviews:
        return []
    aliased, back = _aliased(reviews)
    raw = _restore_ids(await llm.complete_json(model or config.LLM_MODEL, SYSTEM_REPLIES, review_lines(aliased),
                                               "replies", REPLIES_SCHEMA, max_tokens=2500), back)
    by_id = {r.get("review_id"): _norm(r.get("reply", "")) for r in raw.get("replies") or [] if isinstance(r, dict)}
    return [{"review_id": r["id"], "reply": by_id[r["id"]]} for r in reviews if by_id.get(r["id"])]


def parse_pasted(text: str) -> list[dict]:
    """Отзывы, вставленные текстом: блоки через пустую строку. Оценок и дат нет."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", (text or "").replace("\r\n", "\n"))]
    return [{"id": f"t{n}", "rating": 0, "text": block, "date": "", "author": "", "likes": 0, "photos": 0,
             "answer": None, "answer_date": None, "org_name": ""}
            for n, block in enumerate((b for b in blocks if b), start=1)]
