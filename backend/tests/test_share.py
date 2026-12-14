import pytest
from fastapi.testclient import TestClient

from app import db, share

INDEX = "<html><head><!--meta--></head><body><div id=\"root\"></div></body></html>"


def report(name="Лотос", rating=4.6, total=328, headline="Хвалят мастеров, ругают запись."):
    return {"status": "done", "data": {"branch_id": "1" * 10, "mode": "2gis",
                                       "stats": {"rating": rating, "total": total},
                                       "analysis": {"business_name": name, "headline": headline}}}


def test_meta_for_done_report_has_name_rating_headline():
    html = share.render_index(INDEX, report(), "abc12345")
    assert "<title>Лотос: рейтинг 4,6 · 328 отзывов — Отзывометр</title>" in html
    assert '<meta property="og:title" content="Лотос: рейтинг 4,6 · 328 отзывов">' in html
    assert '<meta property="og:description" content="Хвалят мастеров, ругают запись.">' in html
    assert '<meta property="og:url" content="http://localhost:8000/r/abc12345">' in html
    assert '<meta property="og:image" content="http://localhost:8000/og.png">' in html
    assert "<!--meta-->" not in html


def test_meta_escapes_quotes_and_angle_brackets():
    html = share.render_index(INDEX, report(name='Салон "A<B>"', headline='</title><script>x</script>'), "abc12345")
    assert "&quot;A&lt;B&gt;&quot;" in html
    assert "<script>x" not in html


def test_meta_for_missing_or_unfinished_report_is_generic():
    for rep in (None, {"status": "analyzing", "data": None}, {"status": "error", "data": None}):
        html = share.render_index(INDEX, rep, "abc12345" if rep else None)
        assert "<title>Отзывометр — разбор отзывов из 2ГИС</title>" in html
        assert 'property="og:description"' in html


def test_rating_uses_comma_decimal_and_name_falls_back():
    html = share.render_index(INDEX, report(name="", rating=5, total=1), "abc12345")
    assert "Карточка 2ГИС: рейтинг 5,0 · 1 отзыв" in html


def test_text_mode_report_has_no_rating_in_title():
    rep = {"status": "done", "data": {"branch_id": None, "mode": "text", "stats": None,
                                      "analysis": {"business_name": "", "headline": "Вывод."}}}
    assert "<title>Разбор отзывов — Отзывометр</title>" in share.render_index(INDEX, rep, "abc12345")


@pytest.fixture
def site(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(INDEX)
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (dist / "og.png").write_bytes(b"png")
    monkeypatch.setattr(share.config, "DIST_DIR", dist)
    db.init(tmp_path / "t.db")
    from app.main import app
    with TestClient(app) as client:
        yield client


def test_report_page_and_home_serve_index_with_meta(site):
    slug = db.create_report("1" * 10)
    db.update_report(slug, status="done", data=report()["data"])
    page = site.get(f"/r/{slug}")
    assert page.status_code == 200 and "Лотос: рейтинг 4,6" in page.text
    home = site.get("/")
    assert home.status_code == 200 and "Отзывометр — разбор отзывов из 2ГИС" in home.text
    assert site.get("/r/unknown1").status_code == 200       # страница сама покажет «такого разбора нет»


def test_static_files_and_unknown_paths(site):
    assert site.get("/assets/app.js").text == "console.log(1)"
    assert site.get("/og.png").content == b"png"
    assert site.get("/nope").status_code == 404
    assert site.get("/assets/../../etc/passwd").status_code == 404


def test_ensure_example_reuses_week_old_report_or_builds_new(tmp_path, monkeypatch):
    from app import main, pipeline
    from tests.conftest import run

    db.init(tmp_path / "t.db")
    started = []

    async def start_report(url, text, ip):
        started.append(url)
        return "newslug1"

    monkeypatch.setattr(pipeline, "start_report", start_report)
    monkeypatch.setattr(share.config, "EXAMPLE_BRANCH_ID", "7" * 12)
    run(share.ensure_example(main.state))
    assert main.state["example_slug"] == "newslug1" and started == ["7" * 12]

    slug = db.create_report("7" * 12)
    db.update_report(slug, status="done", data=report()["data"])
    run(share.ensure_example(main.state))
    assert main.state["example_slug"] == slug and len(started) == 1
