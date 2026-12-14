from datetime import datetime, timezone

import httpx
import pytest

from app import analysis, llm
from tests.conftest import run

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def rv(id_, text, rating=5, date="2026-12-01T10:00:00+07:00"):
    return {"id": id_, "rating": rating, "text": text, "date": date, "author": "Анна", "likes": 0,
            "photos": 0, "answer": None, "answer_date": None, "org_name": ""}


def theme(ids, quotes=(), **extra):
    return {"title": "Тема", "summary": "Суть", "review_ids": list(ids),
            "quotes": [{"review_id": i, "fragment": f} for i, f in quotes], **extra}


def raw(**over):
    base = {"business_name": "", "niche": "салон красоты", "headline": "Вывод.", "loved": [], "pains": [],
            "ad_phrases": [], "actions": [], "negative_review_ids": []}
    return {**base, **over}


REVIEWS = [rv("a", "Мастер Ольга просто чудо, очень  аккуратно\nработает"), rv("b", "Долго ждали администратора", 2),
           rv("c", "Уютно и чисто")]


def test_review_lines_truncates_to_600_and_flattens_newlines():
    lines = analysis.review_lines([rv("a", "раз\nдва " + "я" * 700, 4), rv("b", "без оценки", 0)])
    first, second = lines.split("\n")
    assert first.startswith("[a] ★4 2026-12-01: раз два ")
    assert len(first) <= len("[a] ★4 2026-12-01: ") + 600
    assert second == "[b] ★? 2026-12-01: без оценки"


def test_validate_drops_unknown_review_ids_and_counts_mentions():
    out = analysis.validate_analysis(raw(loved=[theme(["a", "zzz", "c", "a"])]), REVIEWS, NOW)
    assert out["loved"][0]["mentions"] == 2


def test_validate_drops_theme_without_valid_reviews():
    out = analysis.validate_analysis(raw(pains=[theme(["nope"], fix="Сделать")]), REVIEWS, NOW)
    assert out["pains"] == []


def test_fragment_must_be_verbatim_else_quote_falls_back():
    long = rv("long", "слово " * 80)
    out = analysis.validate_analysis(raw(loved=[theme(["long"], [("long", "чего не было")])]), [long], NOW)
    quote = out["loved"][0]["quotes"][0]
    assert quote["fragment"] == ""
    assert quote["text"].startswith("слово слово") and len(quote["text"]) <= 221
    assert not quote["text"].rstrip("…").endswith("сло")  # обрезано по границе слова


def test_fragment_matches_after_whitespace_normalization():
    out = analysis.validate_analysis(raw(loved=[theme(["a"], [("a", "очень аккуратно работает")])]), REVIEWS, NOW)
    quote = out["loved"][0]["quotes"][0]
    assert quote["fragment"] == "очень аккуратно работает"
    assert quote["fragment"] in quote["text"]
    assert (quote["author"], quote["rating"], quote["date"]) == ("Анна", 5, "2026-12-01T10:00:00+07:00")


def test_long_review_quote_keeps_fragment_inside_excerpt():
    text = "начало " * 60 + "администратор нагрубила при записи " + "конец " * 60
    out = analysis.validate_analysis(raw(pains=[theme(["x"], [("x", "администратор нагрубила при записи")], fix="f")]),
                                     [rv("x", text, 1)], NOW)
    quote = out["pains"][0]["quotes"][0]
    assert quote["fragment"] in quote["text"] and len(quote["text"]) <= 260


def test_theme_without_valid_quotes_gets_quote_from_its_reviews():
    out = analysis.validate_analysis(raw(loved=[theme(["c"], [("zzz", "что-то")])]), REVIEWS, NOW)
    assert out["loved"][0]["quotes"][0]["review_id"] == "c"


def test_ad_phrase_not_verbatim_is_removed():
    out = analysis.validate_analysis(raw(ad_phrases=[{"review_id": "c", "fragment": "Уютно и чисто"},
                                                     {"review_id": "c", "fragment": "лучший салон города"},
                                                     {"review_id": "zzz", "fragment": "Уютно и чисто"}]), REVIEWS, NOW)
    assert [p["fragment"] for p in out["ad_phrases"]] == ["Уютно и чисто"]


def test_limits_3_themes_2_quotes_5_phrases_3_actions():
    many = [rv(f"r{i}", f"текст номер {i} про сервис") for i in range(8)]
    ids = [r["id"] for r in many]
    out = analysis.validate_analysis(raw(
        loved=[theme(ids, [(i, f"номер {n}") for n, i in enumerate(ids)]) for _ in range(5)],
        ad_phrases=[{"review_id": i, "fragment": f"текст номер {n}"} for n, i in enumerate(ids)],
        actions=[{"title": "t", "how": "h", "effect": "e"}] * 6), many, NOW)
    assert len(out["loved"]) == 3 and len(out["loved"][0]["quotes"]) == 2
    assert len(out["ad_phrases"]) == 5 and len(out["actions"]) == 3


def _dated(n_recent, n_old, hits_recent, hits_old):
    reviews = [rv(f"n{i}", "т", date="2026-11-20T10:00:00+07:00") for i in range(n_recent)]
    reviews += [rv(f"o{i}", "т", date="2026-03-20T10:00:00+07:00") for i in range(n_old)]
    return reviews, [f"n{i}" for i in range(hits_recent)] + [f"o{i}" for i in range(hits_old)]


def test_theme_trend_up_down_none():
    reviews, ids = _dated(10, 40, 4, 4)       # 40% против 10%
    assert analysis.theme_trend(ids, reviews, NOW) == "up"
    reviews, ids = _dated(10, 40, 2, 1)       # выросло, но упоминаний меньше трёх
    assert analysis.theme_trend(ids, reviews, NOW) is None
    reviews, ids = _dated(20, 20, 1, 8)       # 5% против 40%
    assert analysis.theme_trend(ids, reviews, NOW) == "down"
    reviews, ids = _dated(20, 20, 5, 5)
    assert analysis.theme_trend(ids, reviews, NOW) is None
    assert analysis.theme_trend(["t1"], [rv("t1", "т", date="")], NOW) is None  # текстовый режим без дат


def test_parse_pasted_splits_on_blank_lines_and_skips_empty():
    reviews = analysis.parse_pasted("Первый отзыв\nвторая строка\n\n\n  \n\nВторой отзыв\r\n\r\nТретий")
    assert [(r["id"], r["text"], r["rating"]) for r in reviews] == [
        ("t1", "Первый отзыв\nвторая строка", 0), ("t2", "Второй отзыв", 0), ("t3", "Третий", 0)]


def _llm_client(responses):
    calls = []

    def handler(request):
        calls.append(request)
        return responses[min(len(calls), len(responses)) - 1]

    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), calls


def _ok(payload='{"x": 1}'):
    return httpx.Response(200, json={"choices": [{"message": {"content": payload}}]})


def test_complete_json_retries_once_then_succeeds(monkeypatch):
    monkeypatch.setattr(llm, "RETRY_DELAY", 0)
    client, calls = _llm_client([httpx.Response(500), _ok()])
    assert run(llm.complete_json("m", "s", "u", "n", {}, client=client)) == {"x": 1}
    assert len(calls) == 2


def test_complete_json_raises_after_two_failures(monkeypatch):
    monkeypatch.setattr(llm, "RETRY_DELAY", 0)
    for bad in (httpx.Response(500), _ok("не json")):
        client, calls = _llm_client([bad, bad])
        with pytest.raises(llm.LLMError):
            run(llm.complete_json("m", "s", "u", "n", {}, client=client))
        assert len(calls) == 2


def test_complete_json_sends_strict_schema_and_key():
    client, calls = _llm_client([_ok()])
    run(llm.complete_json("vendor/model", "sys", "usr", "analysis", {"type": "object"}, client=client))
    body = __import__("json").loads(calls[0].content)
    assert body["model"] == "vendor/model"
    assert body["response_format"]["json_schema"] == {"name": "analysis", "strict": True, "schema": {"type": "object"}}
    assert calls[0].headers["authorization"] == "Bearer test-key"


def test_draft_replies_keeps_only_requested_ids(monkeypatch):
    async def fake(*args, **kwargs):
        return {"replies": [{"review_id": "1", "reply": " Простите. "}, {"review_id": "zzz", "reply": "x"}]}

    monkeypatch.setattr(llm, "complete_json", fake)
    assert run(analysis.draft_replies([REVIEWS[1]])) == [{"review_id": "b", "reply": "Простите."}]
    assert run(analysis.draft_replies([])) == []


def test_analyze_sends_only_texted_reviews(monkeypatch):
    seen = {}

    async def fake(model, system, user, *args, **kwargs):
        seen["user"] = user
        return raw(loved=[theme(["1", "3"], [("3", "Уютно и чисто")])], negative_review_ids=["2"])

    monkeypatch.setattr(llm, "complete_json", fake)
    out = run(analysis.analyze([rv("empty", "   ")] + REVIEWS, NOW))
    # в модель уходят короткие номера вместо девятизначных id — и на входе, и на выходе меньше токенов
    assert seen["user"].split("\n")[0].startswith("[1] ") and "[a]" not in seen["user"] and len(seen["user"].split("\n")) == 3
    assert out["loved"][0]["mentions"] == 2
    assert out["loved"][0]["quotes"][0]["review_id"] == "c"
    assert out["negative_review_ids"] == ["b"]


def test_complete_json_limits_reasoning_so_answer_fits():
    client, calls = _llm_client([_ok()])
    run(llm.complete_json("m", "s", "u", "n", {}, client=client))
    body = __import__("json").loads(calls[0].content)
    assert body["reasoning"] == {"effort": "low"}   # отключить совсем эта модель не даёт (HTTP 400)
    assert body["max_tokens"] == 12000


def test_truncated_answer_is_llm_error(monkeypatch):
    monkeypatch.setattr(llm, "RETRY_DELAY", 0)
    cut = httpx.Response(200, json={"choices": [{"finish_reason": "length", "message": {"content": '{"x": 1}'}}]})
    client, _ = _llm_client([cut, cut])
    with pytest.raises(llm.LLMError):
        run(llm.complete_json("m", "s", "u", "n", {}, client=client))


def test_theme_title_starts_with_capital_letter():
    out = analysis.validate_analysis(raw(loved=[{**theme(["a"]), "title": "тренеры внимательны."}]), REVIEWS, NOW)
    assert out["loved"][0]["title"] == "Тренеры внимательны"
