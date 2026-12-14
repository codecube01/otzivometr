import httpx
import pytest

from app import twogis
from tests.conftest import run


def raw(id_, rating=5, text="ок", date="2026-12-01T10:00:00+07:00", hidden=False, answer=None):
    return {"id": id_, "rating": rating, "text": text, "date_created": date, "is_hidden": hidden,
            "user": {"first_name": "Анна"}, "likes_count": 1, "photos": [], "official_answer": answer}


def client_for(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("text,expected", [
    ("https://2gis.ru/moscow/firm/4504127908538375", "4504127908538375"),
    ("https://2gis.ru/spb/firm/70000001012345678/tab/reviews?m=30.3%2C59.9%2F16", "70000001012345678"),
    ("2gis.ru/novosibirsk/branches/141265769338187/firm/141265769338191", "141265769338191"),
    ("  4504127908538375 ", "4504127908538375"),
    ("https://yandex.ru/maps/org/123", None),
    ("", None),
])
def test_parse_branch_id(text, expected):
    assert run(twogis.parse_branch_id(text)) == expected


def test_fetch_follows_next_link_and_dedupes():
    def handler(request):
        if "page=2" in str(request.url):
            return httpx.Response(200, json={"meta": {}, "reviews": [raw("b"), raw("c"), raw("h", hidden=True)]})
        return httpx.Response(200, json={
            "meta": {"branch_rating": 4.6, "branch_reviews_count": 328, "next_link": "https://x.test/r?page=2"},
            "reviews": [raw("a"), raw("b")]})

    summary, reviews = run(twogis.fetch_reviews("1" * 10, client=client_for(handler)))
    assert summary == {"rating": 4.6, "total": 328}
    assert [r["id"] for r in reviews] == ["a", "b", "c"]


def test_fetch_stops_at_max_reviews():
    calls = []

    def handler(request):
        calls.append(1)
        n = len(calls)
        return httpx.Response(200, json={"meta": {"branch_rating": 5, "branch_reviews_count": 999,
                                                  "next_link": "https://x.test/r?page=next"},
                                         "reviews": [raw(f"{n}-1"), raw(f"{n}-2")]})

    _, reviews = run(twogis.fetch_reviews("1" * 10, max_reviews=3, client=client_for(handler)))
    assert len(reviews) == 3
    assert len(calls) == 2


def test_progress_callback_gets_summary_and_loaded_count():
    seen = []

    async def on_progress(summary, loaded):
        seen.append((summary["total"], loaded))

    handler = lambda request: httpx.Response(200, json={"meta": {"branch_rating": 4, "branch_reviews_count": 2},
                                                        "reviews": [raw("a"), raw("b")]})
    run(twogis.fetch_reviews("1" * 10, on_progress=on_progress, client=client_for(handler)))
    assert seen == [(2, 2)]


def test_normalize_official_answer():
    answer = {"text": " Спасибо ", "date_created": "2026-12-02T10:00:00+07:00", "org_name": "Салон Лотос"}
    handler = lambda request: httpx.Response(200, json={"meta": {}, "reviews": [raw("a", answer=answer), raw("b")]})
    _, (a, b) = run(twogis.fetch_reviews("1" * 10, client=client_for(handler)))
    assert (a["answer"], a["answer_date"], a["org_name"]) == ("Спасибо", "2026-12-02T10:00:00+07:00", "Салон Лотос")
    assert (b["answer"], b["answer_date"], b["org_name"]) == (None, None, "")
    assert a["author"] == "Анна" and a["rating"] == 5 and a["likes"] == 1


def test_404_is_not_found():
    handler = lambda request: httpx.Response(404, json={})
    with pytest.raises(twogis.TwoGisError) as exc:
        run(twogis.fetch_reviews("1" * 10, client=client_for(handler)))
    assert exc.value.code == "not_found"


def test_500_and_timeout_are_source_down():
    def boom(request):
        raise httpx.ConnectTimeout("t")

    for handler in (lambda request: httpx.Response(500), boom):
        with pytest.raises(twogis.TwoGisError) as exc:
            run(twogis.fetch_reviews("1" * 10, client=client_for(handler)))
        assert exc.value.code == "source_down"


def test_fetch_latest_asks_for_limit():
    urls = []

    def handler(request):
        urls.append(str(request.url))
        return httpx.Response(200, json={"meta": {"branch_rating": 4, "branch_reviews_count": 9}, "reviews": [raw("a")]})

    summary, reviews = run(twogis.fetch_latest("1" * 10, limit=20, client=client_for(handler)))
    assert "limit=20" in urls[0] and len(urls) == 1
    assert summary["total"] == 9 and reviews[0]["id"] == "a"


def test_parse_date_is_timezone_aware():
    assert twogis.parse_date("2026-12-10T21:10:05.213659+07:00").utcoffset() is not None
    assert twogis.parse_date("") is None


def test_empty_card_is_not_found():
    # 2ГИС на несуществующий id отвечает 200 с пустым списком
    handler = lambda request: httpx.Response(200, json={"meta": {"code": 200}, "reviews": []})
    with pytest.raises(twogis.TwoGisError) as exc:
        run(twogis.fetch_reviews("1" * 10, client=client_for(handler)))
    assert exc.value.code == "not_found"


def test_endless_next_link_with_duplicates_stops():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, json={"meta": {"branch_rating": 5, "branch_reviews_count": 999,
                                                  "next_link": "https://x.test/r?page=same"},
                                         "reviews": [raw("a"), raw("b")]})

    _, reviews = run(twogis.fetch_reviews("1" * 10, max_reviews=300, client=client_for(handler)))
    assert len(reviews) == 2 and len(calls) <= 12
