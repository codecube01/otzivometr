import time

import pytest
from fastapi.testclient import TestClient

from app import analysis, db, limits, llm, pipeline, twogis
from app.main import app

URL = "https://2gis.ru/moscow/firm/4504127908538375"


def rv(id_, rating=5, text="Очень понравилось, мастер внимательный", answer=None):
    return {"id": id_, "rating": rating, "text": text, "date": "2026-12-01T10:00:00+07:00", "author": "Анна",
            "likes": 0, "photos": 0, "answer": answer, "answer_date": None, "org_name": ""}


ANALYSIS = {"business_name": "Лотос", "niche": "салон красоты", "headline": "Вывод.", "loved": [], "pains": [],
            "ad_phrases": [], "actions": [], "negative_review_ids": ["t2"]}


@pytest.fixture
def api(tmp_path, monkeypatch):
    db.init(tmp_path / "t.db")
    monkeypatch.setattr(pipeline, "ip_limiter", limits.RateLimiter(6, 3600))
    calls = {"fetch": 0, "analyze": 0, "replies": []}
    reviews = [rv(f"r{i}") for i in range(6)] + [rv("bad", 1, "Ждали мастера сорок минут, никто не извинился")]

    async def fetch(branch_id, max_reviews=None, on_progress=None, client=None):
        calls["fetch"] += 1
        if on_progress:
            await on_progress({"rating": 4.6, "total": 328}, len(reviews))
        return {"rating": 4.6, "total": 328}, reviews

    async def analyze(revs, now):
        calls["analyze"] += 1
        return dict(ANALYSIS)

    async def replies(revs, model=None):
        calls["replies"].append([r["id"] for r in revs])
        return [{"review_id": r["id"], "reply": "Простите, разберёмся."} for r in revs]

    monkeypatch.setattr(twogis, "fetch_reviews", fetch)
    monkeypatch.setattr(analysis, "analyze", analyze)
    monkeypatch.setattr(analysis, "draft_replies", replies)
    with TestClient(app) as client:
        client.calls, client.reviews = calls, reviews
        yield client


def wait(client, slug):
    for _ in range(200):
        body = client.get(f"/api/reports/{slug}").json()
        if body["status"] in ("done", "error"):
            return body
        time.sleep(0.01)
    raise AssertionError("report did not finish")


def create(client, ip="1.1.1.1", **body):
    return client.post("/api/reports", json=body or {"url": URL}, headers={"x-forwarded-for": ip})


def test_bad_link_returns_422_bad_link(api):
    resp = create(api, url="https://yandex.ru/maps/org/1")
    assert resp.status_code == 422 and resp.json()["detail"] == "bad_link"


def test_report_lifecycle_reaches_done_with_expected_shape(api):
    slug = create(api).json()["slug"]
    body = wait(api, slug)
    assert body["status"] == "done"
    assert body["progress"]["found"] is True and body["progress"]["total"] == 328
    report = body["report"]
    assert set(report) == {"branch_id", "mode", "stats", "analysis", "replies", "generated_at"}
    assert (report["branch_id"], report["mode"]) == ("4504127908538375", "2gis")
    assert report["stats"]["rating"] == 4.6 and report["analysis"]["niche"] == "салон красоты"
    assert report["replies"] == [{"review": {"review_id": "bad", "text": "Ждали мастера сорок минут, никто не извинился",
                                             "fragment": "", "author": "Анна", "date": "2026-12-01T10:00:00+07:00",
                                             "rating": 1}, "reply": "Простите, разберёмся."}]
    assert db.get_branch("4504127908538375")["name"] == "Лотос"


def test_second_request_same_branch_reuses_slug(api):
    first = create(api).json()["slug"]
    second = create(api, ip="2.2.2.2").json()["slug"]   # первый ещё может быть не готов
    assert first == second
    wait(api, first)
    assert create(api).json()["slug"] == first
    assert api.calls["fetch"] == 1


def test_too_few_reviews_sets_error_too_few_and_skips_llm(api):
    del api.reviews[4:]
    body = wait(api, create(api).json()["slug"])
    assert (body["status"], body["error"]) == ("error", "too_few")
    assert api.calls["analyze"] == 0


def test_not_found_and_source_down_error_codes(api, monkeypatch):
    for code in ("not_found", "source_down"):
        async def fetch(*args, _code=code, **kwargs):
            raise twogis.TwoGisError(_code)

        monkeypatch.setattr(twogis, "fetch_reviews", fetch)
        body = wait(api, create(api).json()["slug"])
        assert (body["status"], body["error"]) == ("error", code)


def test_llm_failure_sets_error_llm_failed(api, monkeypatch):
    async def analyze(revs, now):
        raise llm.LLMError("boom")

    monkeypatch.setattr(analysis, "analyze", analyze)
    body = wait(api, create(api).json()["slug"])
    assert (body["status"], body["error"]) == ("error", "llm_failed")


def test_failed_report_is_not_reused(api, monkeypatch):
    async def analyze(revs, now):
        raise llm.LLMError("boom")

    monkeypatch.setattr(analysis, "analyze", analyze)
    first = create(api).json()["slug"]
    wait(api, first)
    assert create(api).json()["slug"] != first


def test_text_mode_builds_report_without_stats(api):
    text = "\n\n".join([f"Отзыв номер {i}, всё понравилось" for i in range(5)] + ["Ждали мастера сорок минут, никто не извинился"])
    body = wait(api, create(api, text=text).json()["slug"])
    report = body["report"]
    assert (report["mode"], report["stats"], report["branch_id"]) == ("text", None, None)
    assert api.calls["fetch"] == 0
    assert api.calls["replies"] == [["t2"]]          # negative_review_ids из разбора


def test_text_too_short_is_422(api):
    assert create(api, text="коротко").status_code == 422


def test_rate_limit_7th_new_report_from_same_ip_is_429(api):
    for i in range(6):
        assert create(api, url=f"https://2gis.ru/moscow/firm/45041279085383{i:02d}").status_code == 200
    resp = create(api, url="https://2gis.ru/moscow/firm/4504127908538399")
    assert resp.status_code == 429 and resp.json()["detail"] == "rate_limited"
    assert create(api, ip="9.9.9.9", url="https://2gis.ru/moscow/firm/4504127908538399").status_code == 200


def test_cached_report_does_not_consume_limit(api):
    slug = create(api).json()["slug"]
    wait(api, slug)
    for _ in range(10):
        assert create(api).json()["slug"] == slug


def test_daily_cap_returns_429(api, monkeypatch):
    monkeypatch.setattr(pipeline.config, "REPORTS_PER_DAY", 1)
    assert create(api).status_code == 200
    assert create(api, ip="3.3.3.3", url="https://2gis.ru/moscow/firm/4504127908538301").status_code == 429


def test_unknown_slug_is_404(api):
    assert api.get("/api/reports/nope1234").status_code == 404


def test_health_and_config(api):
    assert api.get("/api/health").json() == {"ok": True}
    assert set(api.get("/api/config").json()) == {"bot_username", "example_slug", "checks_left"}


def test_reports_interrupted_by_restart_become_errors(tmp_path):
    # процесс перезапустили посреди сборки: отчёт не должен вечно висеть в «читаем отзывы»
    db.init(tmp_path / "t.db")
    stuck = db.create_report("4504127908538375")
    done = db.create_report("4504127908538376")
    db.update_report(done, status="done", data={})
    with TestClient(app) as client:
        assert client.get(f"/api/reports/{stuck}").json() == {"status": "error", "progress": {}, "error": "internal"}
        assert client.get(f"/api/reports/{done}").json()["status"] == "done"


# --- финальное ревью ---

def test_pasted_text_is_capped_to_max_reviews(api, monkeypatch):
    seen = {}

    async def analyze(revs, now):
        seen["n"] = len(revs)
        return dict(ANALYSIS, negative_review_ids=[])

    monkeypatch.setattr(analysis, "analyze", analyze)
    monkeypatch.setattr(pipeline.config, "MAX_REVIEWS", 10)
    text = "\n\n".join(f"Отзыв номер {i}, всё понравилось" for i in range(50))
    assert wait(api, create(api, text=text).json()["slug"])["status"] == "done"
    assert seen["n"] == 10


def test_oversized_request_fields_are_rejected(api):
    assert create(api, text="я" * 200_001).status_code == 422
    assert create(api, url="https://2gis.ru/moscow/firm/4504127908538375" + "a" * 2100).status_code == 422


def test_rate_limit_uses_proxy_real_ip_not_client_supplied_header(api):
    # nginx дописывает настоящий адрес в X-Real-IP; первый элемент X-Forwarded-For может прислать сам клиент
    for i in range(6):
        resp = api.post("/api/reports", json={"url": f"https://2gis.ru/moscow/firm/45041279085384{i:02d}"},
                        headers={"x-real-ip": "5.5.5.5", "x-forwarded-for": f"9.9.9.{i}, 5.5.5.5"})
        assert resp.status_code == 200
    resp = api.post("/api/reports", json={"url": "https://2gis.ru/moscow/firm/4504127908538499"},
                    headers={"x-real-ip": "5.5.5.5", "x-forwarded-for": "1.2.3.4, 5.5.5.5"})
    assert resp.status_code == 429


def test_config_hides_failed_example(api):
    from app import main
    bad = db.create_report("7" * 12)
    db.update_report(bad, status="error", error="llm_failed")
    main.state["example_slug"] = bad
    assert api.get("/api/config").json()["example_slug"] == ""
    good = db.create_report("7" * 12)
    db.update_report(good, status="done", data={})
    main.state["example_slug"] = good
    assert api.get("/api/config").json()["example_slug"] == good
    main.state["example_slug"] = ""
