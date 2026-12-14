"""Пожизненный лимит обращений к ИИ: хранится в базе, меняется без перезапуска."""
import httpx
import pytest

from app import analysis, db, llm, pipeline
from tests.conftest import run
from tests.test_api import api, create, wait  # noqa: F401 — фикстура и помощники


def _ok():
    return httpx.Response(200, json={"choices": [{"message": {"content": '{"x": 1}'}}]})


def _client(responses):
    calls = []

    def handler(request):
        calls.append(request)
        return responses[min(len(calls), len(responses)) - 1]

    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), calls


def test_new_database_gets_limit_from_config_and_counts_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(db.config, "LLM_CALLS_LIMIT", 3)
    db.init(tmp_path / "b.db")
    assert db.llm_usage() == {"used": 0, "limit": 3, "left": 3}
    assert [db.take_llm_call() for _ in range(4)] == [True, True, True, False]
    assert db.llm_usage() == {"used": 3, "limit": 3, "left": 0}


def test_limit_and_counter_survive_restart_and_config_change(tmp_path, monkeypatch):
    monkeypatch.setattr(db.config, "LLM_CALLS_LIMIT", 3)
    db.init(tmp_path / "b.db")
    db.take_llm_call()
    db.set_llm_limit(10)
    monkeypatch.setattr(db.config, "LLM_CALLS_LIMIT", 999)   # после первого запуска главное — значение в базе
    db.init(tmp_path / "b.db")
    assert db.llm_usage() == {"used": 1, "limit": 10, "left": 9}


def test_complete_json_spends_one_call_even_with_retry(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "RETRY_DELAY", 0)
    db.init(tmp_path / "b.db")
    client, calls = _client([httpx.Response(500), _ok()])
    run(llm.complete_json("m", "s", "u", "n", {}, client=client))
    assert len(calls) == 2 and db.llm_usage()["used"] == 1


def test_complete_json_refuses_without_request_when_limit_is_spent(tmp_path):
    db.init(tmp_path / "b.db")
    db.set_llm_limit(0)
    client, calls = _client([_ok()])
    with pytest.raises(llm.LLMLimitError):
        run(llm.complete_json("m", "s", "u", "n", {}, client=client))
    assert calls == []


def test_new_report_is_refused_with_ai_limit_but_cached_one_is_served(api):
    slug = create(api).json()["slug"]
    wait(api, slug)
    db.set_llm_limit(1)   # на разбор нужно два обращения: темы и черновики ответов
    resp = create(api, url="https://2gis.ru/moscow/firm/4504127908538399")
    assert (resp.status_code, resp.json()["detail"]) == (503, "ai_limit")
    assert create(api).json()["slug"] == slug


def test_limit_hit_in_the_middle_of_report_gives_ai_limit_error(api, monkeypatch):
    async def analyze(revs, now):
        raise llm.LLMLimitError("лимит")

    monkeypatch.setattr(analysis, "analyze", analyze)
    body = wait(api, create(api).json()["slug"])
    assert (body["status"], body["error"]) == ("error", "ai_limit")


def test_config_reports_how_many_free_checks_are_left(api):
    db.set_llm_limit(7)   # семь обращений — три полных разбора, четвёртый не соберётся
    assert api.get("/api/config").json()["checks_left"] == 3
    wait(api, create(api).json()["slug"])   # ИИ в тесте подменён, счётчик не тратится
    db.take_llm_call(); db.take_llm_call()
    assert api.get("/api/config").json()["checks_left"] == 2
