import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_env_file() -> None:
    """Локальный запуск без docker: подхватываем .env из корня репозитория."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_env_file()

OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
# Разбор — модель посильнее, черновики ответов в мониторинге — быстрая и дешёвая.
LLM_MODEL = os.environ.get("LLM_MODEL", "anthropic/claude-sonnet-5.5")
LLM_MODEL_FAST = os.environ.get("LLM_MODEL_FAST", "anthropic/claude-haiku-5.5")

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "http://localhost:8000").rstrip("/")

DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data"))
DIST_DIR = Path(os.environ.get("DIST_DIR", ROOT / "frontend" / "dist"))

# Ключ веб-клиента 2ГИС для публичного API отзывов (тот же, что использует 2gis.ru).
TWOGIS_REVIEWS_KEY = os.environ.get("TWOGIS_REVIEWS_KEY", "6e7e1929-4ea9-4a5d-8c05-d601860389bd")

MAX_REVIEWS = int(os.environ.get("MAX_REVIEWS", "300"))
REPORT_TTL_HOURS = int(os.environ.get("REPORT_TTL_HOURS", "24"))
MONITOR_INTERVAL_MIN = int(os.environ.get("MONITOR_INTERVAL_MIN", "60"))
REPORTS_PER_IP_PER_HOUR = int(os.environ.get("REPORTS_PER_IP_PER_HOUR", "6"))
REPORTS_PER_DAY = int(os.environ.get("REPORTS_PER_DAY", "300"))
# Сколько всего обращений к ИИ разрешено за всё время. Попадает в базу при первом запуске, дальше меняется там.
LLM_CALLS_LIMIT = int(os.environ.get("LLM_CALLS_LIMIT", "1000"))
EXAMPLE_BRANCH_ID = os.environ.get("EXAMPLE_BRANCH_ID", "")
