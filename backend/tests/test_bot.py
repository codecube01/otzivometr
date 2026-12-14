import pytest

from app import analysis, bot, db, pipeline, telegram, twogis
from tests.conftest import run
from tests.test_monitor import BRANCH, rv, world  # noqa: F401


def msg(text, chat=7):
    return {"update_id": 1, "message": {"chat": {"id": chat}, "text": text}}


def click(data, chat=7):
    return {"update_id": 2, "callback_query": {"id": "cb", "data": data, "message": {"chat": {"id": chat}}}}


@pytest.fixture
def started(world, monkeypatch):  # noqa: F811
    world["reviews"] = [rv("new", 5, date="2026-12-05T10:00:00+07:00"),
                        rv("bad", 2, "Ждали мастера сорок минут, никто не извинился", date="2026-12-03T10:00:00+07:00"),
                        rv("old", 5, date="2026-12-01T10:00:00+07:00")]
    world["reports"] = []

    async def start_report(url, text, ip):
        world["reports"].append((url, ip))
        return "abc12345"

    monkeypatch.setattr(pipeline, "start_report", start_report)
    monkeypatch.setattr(bot.config, "PUBLIC_URL", "https://otz.example")
    return world


def buttons(message):
    return [b for row in message["reply_markup"]["inline_keyboard"] for b in row]


def test_start_with_branch_subscribes_and_sets_baseline(started):
    run(bot.handle_update(msg(f"/start {BRANCH}")))
    assert db.subscriptions_of(7) == [BRANCH]
    assert db.get_branch(BRANCH)["last_review_date"] == "2026-12-05T10:00:00+07:00"
    sent = started["sent"][0]
    assert "Слежу за" in sent["text"] and "4,6" in sent["text"] and "328 отзывов" in sent["text"]
    assert [b["text"] for b in buttons(sent)] == ["Показать пример уведомления", "Открыть разбор", "Перестать следить"]
    assert buttons(sent)[0]["callback_data"] == f"ex:{BRANCH}"
    assert buttons(sent)[1]["url"] == "https://otz.example/r/abc12345"
    assert started["reports"] == [(BRANCH, "bot:7")]


def test_start_uses_known_name_and_keeps_existing_baseline(started):
    db.upsert_branch(BRANCH, name="Лотос", last_review_date="2026-12-01T10:00:00+07:00")
    db.subscribe(99, BRANCH)  # за карточкой уже следит другой человек
    run(bot.handle_update(msg(f"/start {BRANCH}")))
    assert "«Лотос»" in started["sent"][0]["text"]
    assert db.get_branch(BRANCH)["last_review_date"] == "2026-12-01T10:00:00+07:00"  # у других подписчиков ничего не теряется


def test_start_without_payload_asks_for_link(started):
    run(bot.handle_update(msg("/start")))
    assert "ссылку на карточку" in started["sent"][0]["text"] and db.subscriptions_of(7) == []


def test_message_with_2gis_link_subscribes_and_sends_report_link(started):
    run(bot.handle_update(msg(f"вот https://2gis.ru/moscow/firm/{BRANCH}/tab/reviews")))
    assert db.subscriptions_of(7) == [BRANCH]
    assert "https://otz.example/r/abc12345" in str(started["sent"][0]["reply_markup"])


def test_unknown_text_gets_hint(started):
    run(bot.handle_update(msg("привет")))
    assert "ссылку на карточку" in started["sent"][0]["text"]


def test_missing_card_is_reported_and_not_subscribed(started, monkeypatch):
    async def missing(branch_id, limit=20, client=None):
        raise twogis.TwoGisError("not_found")

    monkeypatch.setattr(twogis, "fetch_latest", missing)
    run(bot.handle_update(msg(f"/start {BRANCH}")))
    assert db.subscriptions_of(7) == [] and "Не нашли" in started["sent"][0]["text"]


def test_callback_example_sends_latest_negative_as_example(started):
    run(bot.handle_update(click(f"ex:{BRANCH}")))
    text = started["sent"][0]["text"]
    assert text.startswith("Пример уведомления") and "сорок минут" in text and "Как можно ответить" in text


def test_callback_example_without_negatives_uses_latest(started):
    started["reviews"] = [rv("new", 5, "Всё супер, приду ещё", date="2026-12-05T10:00:00+07:00")]
    run(bot.handle_update(click(f"ex:{BRANCH}")))
    assert "Всё супер" in started["sent"][0]["text"] and "Как можно ответить" not in started["sent"][0]["text"]


def test_callback_stop_unsubscribes(started):
    db.subscribe(7, BRANCH)
    run(bot.handle_update(click(f"stop:{BRANCH}")))
    assert db.subscriptions_of(7) == [] and "Больше не слежу" in started["sent"][0]["text"]


def test_list_and_stop_commands(started):
    run(bot.handle_update(msg("/list")))
    assert "пока ни за чем не слежу" in started["sent"][-1]["text"].lower()
    db.subscribe(7, BRANCH)
    db.upsert_branch(BRANCH, name="Лотос")
    run(bot.handle_update(msg("/list")))
    assert "Лотос" in started["sent"][-1]["text"]
    run(bot.handle_update(msg("/stop")))
    assert db.subscriptions_of(7) == []


def test_broken_update_does_not_raise(started):
    run(bot.handle_update({"update_id": 5}))
    run(bot.handle_update({"update_id": 6, "message": {"chat": {"id": 7}}}))  # стикер, фото — без текста


# --- финальное ревью ---

def test_resubscribe_after_everyone_left_resets_baseline(started):
    # подписались, отписались, вернулись через неделю: старые отзывы не должны прийти как новые
    db.upsert_branch(BRANCH, last_review_date="2026-11-01T10:00:00+07:00")
    assert db.subscribers_of(BRANCH) == []
    run(bot.handle_update(msg(f"/start {BRANCH}")))
    assert db.get_branch(BRANCH)["last_review_date"] == "2026-12-05T10:00:00+07:00"


def test_poll_loop_survives_unexpected_errors(monkeypatch):
    import asyncio
    calls = []

    async def call(method, **params):
        calls.append(method)
        if len(calls) == 1:
            raise RuntimeError("неожиданная ошибка")
        if len(calls) == 2:
            return [{"update_id": 1}]
        raise asyncio.CancelledError()

    async def no_sleep(seconds):
        return None

    monkeypatch.setattr(telegram, "call", call)
    monkeypatch.setattr(bot.asyncio, "sleep", no_sleep)
    with pytest.raises(asyncio.CancelledError):
        run(bot.poll_loop())
    assert len(calls) == 3
