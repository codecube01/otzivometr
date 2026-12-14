from datetime import datetime, timezone

from app.stats import compute_stats, texted, unanswered_negatives

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def rv(id_, rating=5, text="хорошо", date="2026-12-01T10:00:00+07:00", answer=None):
    return {"id": id_, "rating": rating, "text": text, "date": date, "author": "А", "likes": 0,
            "photos": 0, "answer": answer, "answer_date": None, "org_name": ""}


def test_months_has_12_entries_ending_with_now_month():
    months = compute_stats([rv("a")], {"rating": 5, "total": 1}, NOW)["months"]
    assert len(months) == 12
    assert months[0]["month"] == "2026-01" and months[-1]["month"] == "2026-12"


def test_month_without_reviews_has_count_0_avg_none():
    months = compute_stats([rv("a", 4), rv("b", 2)], {"rating": 3, "total": 2}, NOW)["months"]
    assert months[-1] == {"month": "2026-12", "count": 2, "avg": 3.0}
    assert months[-2] == {"month": "2026-11", "count": 0, "avg": None}


def test_reviews_older_than_12_months_are_not_in_months():
    stats = compute_stats([rv("a", date="2024-05-01T10:00:00+07:00")], {"rating": 5, "total": 1}, NOW)
    assert sum(m["count"] for m in stats["months"]) == 0
    assert stats["analyzed"] == 1


def test_negative_share_ignores_unrated():
    stats = compute_stats([rv("a", 5), rv("b", 1), rv("c", 0)], {"rating": 3, "total": 3}, NOW)
    assert stats["negative_share"] == 0.5
    assert stats["stars"] == {"1": 1, "2": 0, "3": 0, "4": 0, "5": 1}


def test_negative_unanswered_counts_only_without_answer():
    reviews = [rv("a", 1), rv("b", 3, answer="Извините"), rv("c", 2), rv("d", 5)]
    stats = compute_stats(reviews, {"rating": 3, "total": 4}, NOW)
    assert stats["negative_unanswered"] == 2
    assert stats["answered_share"] == 0.25


def test_unanswered_negatives_skips_empty_text_and_limits_to_6():
    reviews = [rv(f"n{i}", 2, text="Очень долго ждали своей очереди", date=f"2026-11-{i + 1:02d}T10:00:00+07:00") for i in range(8)]
    reviews += [rv("empty", 1, text="  "), rv("answered", 1, answer="да"), rv("good", 5)]
    picked = unanswered_negatives(reviews)
    assert len(picked) == 6
    assert picked[0]["id"] == "n7"  # от новых к старым
    assert "empty" not in [r["id"] for r in picked]


def test_empty_reviews_returns_zeros_not_crash():
    stats = compute_stats([], {"rating": None, "total": 0}, NOW)
    assert stats["analyzed"] == 0 and stats["with_text"] == 0
    assert stats["negative_share"] == 0.0 and stats["answered_share"] == 0.0
    assert stats["period_from"] is None and stats["period_to"] is None


def test_emoji_only_and_whitespace_text():
    assert [r["id"] for r in texted([rv("a", text="   "), rv("b", text="🔥🔥"), rv("c", text="")])] == ["b"]


def test_period_and_summary_passthrough():
    reviews = [rv("a", date="2026-12-10T10:00:00+07:00"), rv("b", date="2026-03-02T23:30:00+07:00")]
    stats = compute_stats(reviews, {"rating": 4.6, "total": 328}, NOW)
    assert (stats["rating"], stats["total"], stats["analyzed"]) == (4.6, 328, 2)
    assert (stats["period_from"], stats["period_to"]) == ("2026-03-02", "2026-12-10")


def test_broken_date_does_not_crash():
    stats = compute_stats([rv("a", date="")], {"rating": 5, "total": 1}, NOW)
    assert stats["analyzed"] == 1 and stats["period_from"] is None


def test_unanswered_negatives_skips_one_word_reviews():
    # на «Ужас» содержательный ответ не написать — такие отзывы в черновики не идут
    picked = unanswered_negatives([rv("short", 1, text="Ужас"), rv("long", 1, text="Ждали мастера сорок минут, никто не извинился")])
    assert [r["id"] for r in picked] == ["long"]
