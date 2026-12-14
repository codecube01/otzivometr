from datetime import datetime, timezone

import pytest

from app import analysis, db, llm, monitor, telegram, twogis
from tests.conftest import run

BRANCH = "4504127908538375"


def rv(id_, rating=5, text="Очень понравилось, мастер внимательный", date="2026-12-01T10:00:00+07:00", answer=None, author="Анна"):
    return {"id": id_, "rating": rating, "text": text, "date": date, "author": author, "likes": 0,
            "photos": 0, "answer": answer, "answer_date": None, "org_name": ""}


@pytest.fixture
def world(tmp_path, monkeypatch):
    db.init(tmp_path / "t.db")
    state = {"sent": [], "reviews": [], "summary": {"rating": 4.6, "total": 328}, "blocked": set(), "drafted": []}

    async def call(method, **params):
        if method == "sendMessage":
            if params["chat_id"] in state["blocked"]:
                raise telegram.Blocked()
            state["sent"].append(params)
        return {}

    async def fetch_latest(branch_id, limit=20, client=None):
        return state["summary"], state["reviews"]

    async def draft_replies(reviews, model=None):
        state["drafted"].append([r["id"] for r in reviews])
        return [{"review_id": r["id"], "reply": "Простите, разберёмся."} for r in reviews]

    monkeypatch.setattr(telegram, "call", call)
    monkeypatch.setattr(twogis, "fetch_latest", fetch_latest)
    monkeypatch.setattr(analysis, "draft_replies", draft_replies)
    return state


def test_find_new_returns_only_later_than_last_date_oldest_first():
    reviews = [rv("c", date="2026-12-03T10:00:00+07:00"), rv("b", date="2026-12-02T10:00:00+07:00"),
               rv("a", date="2026-12-01T10:00:00+07:00")]
    assert [r["id"] for r in monitor.find_new(reviews, "2026-12-01T10:00:00+07:00")] == ["b", "c"]
    assert monitor.find_new(reviews, None) == []


def test_find_new_handles_mixed_timezones():
    # 10:00 +07:00 — это 06:00 по Москве, то есть раньше, чем 07:00 +03:00
    reviews = [rv("a", date="2026-12-01T10:00:00+07:00")]
    assert monitor.find_new(reviews, "2026-12-01T07:00:00+03:00") == []
    assert len(monitor.find_new(reviews, "2026-12-01T05:00:00+03:00")) == 1


def test_format_review_escapes_html():
    text = monitor.format_review(rv("a", 2, '<b>"A&B"</b>', author="<i>Вася</i>"), 'Салон "<Лотос>"')
    assert "&lt;b&gt;" in text and "A&amp;B" in text
    assert "<b>\"A" not in text and "<i>Вася" not in text and "&lt;Лотос&gt;" in text


def test_format_review_example_has_label():
    assert monitor.format_review(rv("a"), "Лотос", example=True).startswith("Пример уведомления")
    assert not monitor.format_review(rv("a"), "Лотос").startswith("Пример")


def test_format_review_includes_stars_and_draft():
    text = monitor.format_review(rv("a", 2), "Лотос", draft="Простите <нас>")
    assert "★★☆☆☆" in text and "Как можно ответить" in text and "Простите &lt;нас&gt;" in text


def test_truncate_keeps_under_4096_and_closes_tags():
    html = "<b>Новый отзыв</b>\n<blockquote>" + "я" * 5000 + "</blockquote>"
    cut = telegram.truncate(html)
    assert len(cut) <= 4096 and cut.endswith("…</blockquote>")
    cut = telegram.truncate("я" * 4090 + "&amp;&amp;")
    assert len(cut) <= 4096 and not cut.rstrip("…").endswith("&") and "&am…" not in cut
    assert telegram.truncate("коротко") == "коротко"


def test_send_truncates_to_4096(world):
    run(telegram.send(1, "я" * 6000))
    assert len(world["sent"][0]["text"]) <= 4096 and world["sent"][0]["parse_mode"] == "HTML"


def test_digest_due_monday_after_10_msk_once_per_week():
    monday_0930 = datetime(2026, 12, 14, 6, 30, tzinfo=timezone.utc)   # 09:30 МСК
    monday_1005 = datetime(2026, 12, 14, 7, 5, tzinfo=timezone.utc)    # 10:05 МСК
    tuesday = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
    assert not monitor.digest_due(monday_0930, None)
    assert monitor.digest_due(monday_1005, None)
    assert monitor.digest_due(monday_1005, "2026-12-07T07:10:00+00:00")
    assert not monitor.digest_due(monday_1005, "2026-12-14T07:01:00+00:00")
    assert not monitor.digest_due(tuesday, None)


def test_check_branch_notifies_subscribers_and_advances_last_date(world):
    db.subscribe(1, BRANCH)
    db.subscribe(2, BRANCH)
    db.upsert_branch(BRANCH, name="Лотос", last_review_date="2026-12-01T10:00:00+07:00")
    world["reviews"] = [rv("new", date="2026-12-05T10:00:00+07:00"), rv("old", date="2026-12-01T10:00:00+07:00")]
    assert run(monitor.check_branch(BRANCH)) == 1
    assert sorted(m["chat_id"] for m in world["sent"]) == [1, 2]
    assert "Лотос" in world["sent"][0]["text"] and "Новый отзыв" in world["sent"][0]["text"]
    branch = db.get_branch(BRANCH)
    assert branch["last_review_date"] == "2026-12-05T10:00:00+07:00"
    assert (branch["rating"], branch["total"]) == (4.6, 328)
    world["sent"].clear()
    assert run(monitor.check_branch(BRANCH)) == 0 and world["sent"] == []


def test_check_branch_drafts_reply_only_for_low_rating_without_answer(world):
    db.subscribe(1, BRANCH)
    db.upsert_branch(BRANCH, last_review_date="2026-12-01T00:00:00+07:00")
    bad = "Ждали мастера сорок минут, никто не извинился"
    world["reviews"] = [rv("good", 5, date="2026-12-04T10:00:00+07:00"),
                        rv("answered", 1, bad, date="2026-12-03T10:00:00+07:00", answer="Извините"),
                        rv("bad", 2, bad, date="2026-12-02T10:00:00+07:00")]
    run(monitor.check_branch(BRANCH))
    assert world["drafted"] == [["bad"]]
    assert ["Как можно ответить" in m["text"] for m in world["sent"]] == [True, False, False]  # от старых к новым


def test_check_branch_survives_llm_failure(world, monkeypatch):
    async def boom(reviews, model=None):
        raise llm.LLMError("x")

    monkeypatch.setattr(analysis, "draft_replies", boom)
    db.subscribe(1, BRANCH)
    db.upsert_branch(BRANCH, last_review_date="2026-12-01T00:00:00+07:00")
    world["reviews"] = [rv("bad", 1, "Ждали мастера сорок минут, никто не извинился", date="2026-12-02T10:00:00+07:00")]
    run(monitor.check_branch(BRANCH))
    assert len(world["sent"]) == 1 and "Как можно ответить" not in world["sent"][0]["text"]


def test_check_branch_more_than_5_new_sends_one_bulk_message(world):
    db.subscribe(1, BRANCH)
    db.upsert_branch(BRANCH, last_review_date="2026-12-01T00:00:00+07:00")
    world["reviews"] = [rv(f"n{i}", date=f"2026-12-{i + 2:02d}T10:00:00+07:00") for i in range(6)]
    run(monitor.check_branch(BRANCH))
    assert len(world["sent"]) == 1 and "6 новых отзывов" in world["sent"][0]["text"]


def test_blocked_user_is_unsubscribed(world):
    db.subscribe(1, BRANCH)
    db.subscribe(2, BRANCH)
    world["blocked"].add(1)
    db.upsert_branch(BRANCH, last_review_date="2026-12-01T00:00:00+07:00")
    world["reviews"] = [rv("new", date="2026-12-05T10:00:00+07:00")]
    run(monitor.check_branch(BRANCH))
    assert db.subscribers_of(BRANCH) == [2]
    assert [m["chat_id"] for m in world["sent"]] == [2]


def test_first_check_without_baseline_sets_it_silently(world):
    db.subscribe(1, BRANCH)
    world["reviews"] = [rv("a", date="2026-12-05T10:00:00+07:00")]
    assert run(monitor.check_branch(BRANCH)) == 0 and world["sent"] == []
    assert db.get_branch(BRANCH)["last_review_date"] == "2026-12-05T10:00:00+07:00"


def test_digest_counts_week_and_unanswered_negatives():
    now = datetime(2026, 12, 14, 7, 5, tzinfo=timezone.utc)
    reviews = [rv("a", 5, date="2026-12-12T10:00:00+07:00"), rv("b", 1, date="2026-12-10T10:00:00+07:00"),
               rv("old", 1, date="2026-11-20T10:00:00+07:00")]
    text = monitor.format_digest(reviews, "Лотос", {"rating": 4.6, "total": 328}, now)
    assert "2 новых отзыва" in text and "3,0" in text and "без ответа: 1" in text
    assert monitor.format_digest([reviews[2]], "Лотос", {"rating": 4.6, "total": 328}, now) is None
