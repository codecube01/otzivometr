"""Мелкие помощники для русских текстов."""

REVIEWS = ("отзыв", "отзыва", "отзывов")


def plural(n: int, forms: tuple[str, str, str]) -> str:
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


def reviews_count(n: int) -> str:
    return f"{n} {plural(n, REVIEWS)}"


def rating(value) -> str:
    if value is None:
        return "—"
    return f"{float(value):.1f}".replace(".", ",")
