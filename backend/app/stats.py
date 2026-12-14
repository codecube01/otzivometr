"""Цифры отчёта. Всё здесь считает код — модель к этим числам не прикасается."""
from datetime import datetime

from .twogis import parse_date

NEGATIVE_MAX = 3
MIN_REPLY_TEXT = 25  # короче — отвечать не на что


def texted(reviews: list[dict]) -> list[dict]:
    return [r for r in reviews if r["text"].strip()]


def _is_negative(review: dict) -> bool:
    return 1 <= review["rating"] <= NEGATIVE_MAX


def unanswered_negatives(reviews: list[dict], limit: int = 6) -> list[dict]:
    picked = [r for r in reviews if _is_negative(r) and len(r["text"].strip()) >= MIN_REPLY_TEXT and r["answer"] is None]
    picked.sort(key=lambda r: r["date"], reverse=True)
    return picked[:limit]


def _last_12_months(now: datetime) -> list[str]:
    months = []
    year, month = now.year, now.month
    for _ in range(12):
        months.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return months[::-1]


def compute_stats(reviews: list[dict], summary: dict, now: datetime) -> dict:
    rated = [r for r in reviews if 1 <= r["rating"] <= 5]
    stars = {str(n): 0 for n in range(1, 6)}
    for r in rated:
        stars[str(r["rating"])] += 1

    buckets: dict[str, list[int]] = {m: [] for m in _last_12_months(now)}
    dates = []
    for r in reviews:
        date = parse_date(r["date"])
        if date is None:
            continue
        dates.append(date)
        key = f"{date.year:04d}-{date.month:02d}"
        if key in buckets and 1 <= r["rating"] <= 5:
            buckets[key].append(r["rating"])
    months = [
        {"month": m, "count": len(v), "avg": round(sum(v) / len(v), 2) if v else None}
        for m, v in buckets.items()
    ]

    negatives = [r for r in rated if _is_negative(r)]
    return {
        "rating": summary.get("rating"),
        "total": summary.get("total") or 0,
        "analyzed": len(reviews),
        "with_text": len(texted(reviews)),
        "period_from": min(dates).date().isoformat() if dates else None,
        "period_to": max(dates).date().isoformat() if dates else None,
        "stars": stars,
        "months": months,
        "negative_share": round(len(negatives) / len(rated), 3) if rated else 0.0,
        "negative_unanswered": sum(1 for r in negatives if r["answer"] is None),
        "answered_share": round(sum(1 for r in reviews if r["answer"] is not None) / len(reviews), 3) if reviews else 0.0,
    }
