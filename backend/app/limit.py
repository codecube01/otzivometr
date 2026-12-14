"""Лимит обращений к ИИ из командной строки.

    python -m app.limit          показать, сколько потрачено и сколько осталось
    python -m app.limit 500      поставить новый лимит (за всё время)
"""
import sys

from . import db


def main(argv: list[str]) -> None:
    db.init()
    if argv:
        db.set_llm_limit(int(argv[0]))
    usage = db.llm_usage()
    print(f"обращений к ИИ: {usage['used']} из {usage['limit']}, осталось {usage['left']}")


if __name__ == "__main__":
    main(sys.argv[1:])
