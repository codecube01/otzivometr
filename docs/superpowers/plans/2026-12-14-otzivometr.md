# Отзывометр Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Веб-сервис: ссылка на карточку 2ГИС → разбор отзывов ИИ на постоянной странице → мониторинг новых отзывов в Telegram.

**Architecture:** Один процесс FastAPI: отдаёт API и собранный React, хранит всё в SQLite, в фоновых задачах крутит long polling бота и ежечасную проверку отзывов. Цифры считает код, ИИ (OpenRouter, строгая JSON-схема) только группирует темы и пишет тексты; всё, что вернула модель, проверяется по исходным отзывам.

**Tech Stack:** Python 3.13, FastAPI, httpx, sqlite3 (stdlib), pytest; Vite + React 18, CSS руками, шрифты `@fontsource/golos-text` и `@fontsource/literata`; Docker, nginx на хосте.

**Spec:** `docs/superpowers/specs/2026-12-14-otzivometr-design.md`

## Global Constraints

- Секреты только в `.env` (уже в `.gitignore`); в коммитах, логах и сообщениях — ни ключа OpenRouter, ни токена бота.
- До 300 последних отзывов на карточку; текст отзыва в модель обрезается до 600 символов.
- Меньше 5 отзывов с текстом — отчёт не строится (`too_few`).
- Кэш отчёта по филиалу — 24 ч; лимиты — 6 новых отчётов в час с IP, 300 в сутки на сервис.
- Модели: `anthropic/claude-sonnet-5.5` (разбор), `anthropic/claude-haiku-5.5` (черновики в боте); `response_format: json_schema`, `strict: true`.
- Цитата показывается только если она дословная подстрока отзыва; иначе — начало отзыва до 220 символов.
- Проверка новых отзывов — раз в 60 минут, первая страница 20 отзывов.
- Весь текст интерфейса и бота — по-русски, без капса и восклицательных знаков; кнопка называет действие.
- Цвета: `#EEF1F4` фон, `#FFFFFF` поверхность, `#14213D` текст, `#1F8A5B` «любят», `#D7355B` «раздражает», `#F2A900` звёзды. Шрифты: Golos Text (интерфейс), Literata italic (только слова клиентов).
- Локальное окружение: `uv venv --python 3.13 backend/.venv` (системный Python 3.15 не использовать — под него может не быть колёс).
- Коммит после каждой задачи; `git push` — только в задаче 8.
- Если время поджимает — резать с конца списка «Приоритеты» спеки: сначала недельная сводка и короткие ссылки, затем текстовый режим. Задачи 1–5 и 7–8 обязательны; задача 6 сдаётся хотя бы в объёме «подписка + пример уведомления».

## Review Focus

1. Отзывы без текста, из одних эмодзи, длиннее 600 символов — не ломают статистику и промпт (Task 2, Task 3).
2. Модель вернула несуществующий `review_id` или недословный `fragment` — тема/цитата чинится или выбрасывается, отчёт строится (Task 3).
3. Спецсимволы `< > & "` в тексте отзыва и названии — экранированы в сообщениях Telegram и в OG-тегах `/r/{slug}` (Task 6, Task 7).
4. Два запроса на одну карточку подряд (двойной клик, два человека) — один отчёт, одна оплата модели: незавершённый отчёт по филиалу тоже переиспользуется (Task 4).
5. Сообщение бота длиннее 4096 символов (длинный отзыв + черновик) — обрезается, а не теряется с ошибкой 400 (Task 6).

---

### Task 1: Каркас и клиент 2ГИС

**Files:**
- Modify: `backend/app/config.py`, `backend/app/twogis.py` (черновики уже лежат в репозитории — привести к интерфейсу ниже)
- Create: `backend/requirements.txt` (есть), `backend/requirements-dev.txt` (`pytest`), `backend/tests/test_twogis.py`, `backend/pytest.ini` (`pythonpath = .`)

**Interfaces — Produces:**
- `Review = dict` с ключами `id:str, rating:int (0 если нет), text:str, date:str (ISO), author:str, likes:int, photos:int, answer:str|None, answer_date:str|None, org_name:str`
- `class TwoGisError(Exception)` с атрибутом `code: "not_found" | "source_down"`
- `async parse_branch_id(text: str) -> str | None`
- `async fetch_reviews(branch_id: str, max_reviews: int | None = None, on_progress=None, client: httpx.AsyncClient | None = None) -> tuple[dict, list[Review]]` — сводка `{"rating": float|None, "total": int}`, отзывы от новых к старым, без дублей и скрытых; `on_progress(summary, loaded:int)` — корутина
- `async fetch_latest(branch_id: str, limit: int = 20, client=None) -> tuple[dict, list[Review]]`
- `parse_date(value: str) -> datetime | None` (aware)

- [ ] **Step 1: Окружение.** `uv venv --python 3.13 backend/.venv && uv pip install -p backend/.venv -r backend/requirements.txt -r backend/requirements-dev.txt`
- [ ] **Step 2: Тесты** (`httpx.MockTransport`, без сети):

```python
@pytest.mark.parametrize("text,expected", [
    ("https://2gis.ru/moscow/firm/4504127908538375", "4504127908538375"),
    ("https://2gis.ru/spb/firm/70000001012345678/tab/reviews?m=30.3%2C59.9%2F16", "70000001012345678"),
    ("2gis.ru/novosibirsk/branches/141265769338187/firm/141265769338191", "141265769338191"),
    ("  4504127908538375 ", "4504127908538375"),
    ("https://yandex.ru/maps/org/123", None),
    ("", None),
])
def test_parse_branch_id(text, expected): ...

def test_fetch_follows_next_link_and_dedupes():   # 2 страницы по 2 отзыва, один id повторяется, один is_hidden
    summary, reviews = run(fetch_reviews("1"*10, client=client))
    assert summary == {"rating": 4.6, "total": 328}
    assert [r["id"] for r in reviews] == ["a", "b", "c"]

def test_fetch_stops_at_max_reviews():            # max_reviews=3 при бесконечном next_link
def test_normalize_official_answer():             # answer, answer_date, org_name заполнены; без ответа — None, None, ""
def test_404_is_not_found():   assert exc.value.code == "not_found"
def test_500_and_timeout_are_source_down():  assert exc.value.code == "source_down"
```

- [ ] **Step 3:** прогнать — падают. **Step 4:** довести `twogis.py` до интерфейса (в черновике нет `code`, `client`, `fetch_latest`). **Step 5:** `backend/.venv/bin/pytest backend/tests/test_twogis.py -q` — зелёные.
- [ ] **Step 6: Живая проверка.** Скрипт-однострочник: `fetch_reviews("4504127908538375", 120)` возвращает 120 отзывов и рейтинг.
- [ ] **Step 7: Commit** `feat: клиент отзывов 2ГИС`

### Task 2: Статистика

**Files:** Create `backend/app/stats.py`, `backend/tests/test_stats.py`

**Interfaces — Produces:**
- `compute_stats(reviews: list[Review], summary: dict, now: datetime) -> dict` с ключами:
  `rating, total, analyzed, with_text, period_from, period_to (ISO-даты или None), stars: {"1":n,…,"5":n}, months: [{"month":"2026-01","count":n,"avg":float|None}] ровно 12 записей, последняя — месяц now, negative_share: float 0..1 (доля ≤3★ среди оценённых), negative_unanswered: int, answered_share: float`
- `unanswered_negatives(reviews, limit=6) -> list[Review]` — rating 1..3, есть текст, `answer is None`, от новых к старым
- `texted(reviews) -> list[Review]` — отзывы с непустым текстом после strip

- [ ] **Step 1: Тесты:**

```python
def test_months_has_12_entries_ending_with_now_month()   # now=2026-12-14 → months[-1]["month"]=="2026-12", months[0]["month"]=="2026-01"
def test_month_without_reviews_has_count_0_avg_None()
def test_negative_share_ignores_unrated()                 # rating 0 не входит в знаменатель
def test_negative_unanswered_counts_only_without_answer()
def test_unanswered_negatives_skips_empty_text_and_limits_to_6()
def test_empty_reviews_returns_zeros_not_crash()          # reviews=[] → analyzed 0, negative_share 0.0, period_from None
def test_emoji_only_and_whitespace_text()                 # "   " не with_text; "🔥🔥" — with_text
```

- [ ] **Step 2–4:** красные → реализация → `pytest backend/tests/test_stats.py -q` зелёные. **Step 5: Commit** `feat: статистика по отзывам`

### Task 3: ИИ-разбор и проверка ответа модели

**Files:** Create `backend/app/llm.py`, `backend/app/analysis.py`, `backend/tests/test_analysis.py`

**Interfaces — Consumes:** `Review`, `texted`, `unanswered_negatives`.
**Produces:**
- `class LLMError(Exception)`; `async complete_json(model: str, system: str, user: str, schema_name: str, schema: dict, max_tokens: int = 6000) -> dict` — POST `{OPENROUTER_BASE_URL}/chat/completions`, `temperature 0.3`, таймаут 120 с, одна повторная попытка при сетевой ошибке/не-200/невалидном JSON
- `ANALYSIS_SCHEMA`, `REPLIES_SCHEMA` — по разделу «Разбор ИИ» спеки; все поля required, `additionalProperties: false`
- `review_lines(reviews) -> str` — строки `[id] ★N ГГГГ-ММ-ДД: текст`, текст в одну строку, ≤600 символов; для rating 0 — `★?`
- `validate_analysis(raw: dict, reviews: list[Review], now: datetime) -> dict` — результат:
  `{business_name, niche, headline, loved:[Theme], pains:[Theme], ad_phrases:[Quote], actions:[{title,how,effect}]}`,
  `Theme = {title, summary, fix (только pains), mentions:int, trend:"up"|"down"|None, quotes:[Quote]}`,
  `Quote = {review_id, text, fragment (подстрока text или ""), author, date, rating}`; максимум 3 темы, 2 цитаты на тему, 5 рекламных фраз, 3 действия
- `theme_trend(review_ids, reviews, now) -> "up"|"down"|None` — правило из спеки (90 дней, ×1,5 и ≥3 упоминаний / ÷2)
- `async analyze(reviews, now) -> dict` — `complete_json` + `validate_analysis`
- `async draft_replies(reviews: list[Review], model: str | None = None) -> list[{"review_id","reply"}]` — только для переданных id
- `parse_pasted(text: str) -> list[Review]` — блоки через пустую строку, id `t1…`, rating 0, date ""

- [ ] **Step 1: Тесты** (модель не вызывается, `complete_json` подменяется):

```python
def test_review_lines_truncates_to_600_and_flattens_newlines()
def test_validate_drops_unknown_review_ids_and_counts_mentions()   # ids ["a","zzz","b"] → mentions == 2
def test_validate_drops_theme_without_valid_reviews()
def test_fragment_must_be_verbatim_else_quote_falls_back()          # fragment "чего не было" → fragment == "", text — начало отзыва ≤220 симв. по границе слова
def test_fragment_matches_after_whitespace_normalization()          # в отзыве "очень  долго\nждали", fragment "очень долго ждали" → принят
def test_ad_phrase_not_verbatim_is_removed()
def test_limits_3_themes_2_quotes_5_phrases_3_actions()
def test_theme_trend_up_down_none()                                 # три фикстуры по правилу спеки
def test_parse_pasted_splits_on_blank_lines_and_skips_empty()
def test_analyze_retries_once_then_raises_LLMError()                # в llm: первый ответ 500, второй 200 → ок; оба 500 → LLMError
```

- [ ] **Step 2–4:** красные → реализация → зелёные.
- [ ] **Step 5: Промпты** (в `analysis.py`, константы `SYSTEM_ANALYSIS`, `SYSTEM_REPLIES`). Требования: писать для владельца малого бизнеса, без канцелярита и англицизмов; `headline` — одно предложение с главным выводом; темы — конкретные («долго ждут администратора»), не общие («сервис»); `fix` и `actions` выполнимы за неделю без бюджета; `fragment` — дословно из отзыва, 3–15 слов; ничего не придумывать; `business_name` — только если явно встречается в отзывах или ответах владельца. Для ответов — требования из спеки.
- [ ] **Step 6: Живая проверка.** Скрипт: 120 отзывов `4504127908538375` → `analyze` и `draft_replies` → напечатать JSON; глазами проверить, что темы осмысленные, цитаты дословные. Поправить промпт, если модель льёт воду.
- [ ] **Step 7: Commit** `feat: ИИ-разбор с проверкой цитат`

### Task 4: Хранилище, сборка отчёта, HTTP API

**Files:** Create `backend/app/db.py`, `backend/app/pipeline.py`, `backend/app/limits.py`, `backend/app/main.py`, `backend/tests/test_api.py`, `backend/tests/test_limits.py`

**Interfaces — Produces:**
- `db.py` (sqlite3, один коннект `check_same_thread=False` + `threading.Lock`, путь `DATA_DIR/otzivometr.db`, таблицы из спеки): `init()`, `create_report(branch_id: str|None) -> str` (slug — 8 символов `a-z0-9`), `get_report(slug) -> dict|None`, `update_report(slug, **fields)`, `find_reusable_report(branch_id, max_age_hours) -> dict|None` (status `done` моложе TTL **или** незавершённый моложе 10 минут), `count_reports_since(ts) -> int`, `subscribe(chat_id, branch_id)`, `unsubscribe(chat_id, branch_id)`, `subscriptions_of(chat_id) -> list[str]`, `subscribers_of(branch_id) -> list[int]`, `watched_branches() -> list[str]`, `get_branch(branch_id) -> dict|None`, `upsert_branch(branch_id, **fields)`
- `limits.py`: `class RateLimiter(limit: int, window_sec: int)` с `allow(key: str, now: float) -> bool`
- `pipeline.py`: `class ApiError(Exception)(code, status)`; `async start_report(url: str|None, text: str|None, ip: str) -> str`; `async build_report(slug, branch_id, text)` — фоновая задача: статусы `fetching → analyzing → done|error`, `progress = {found: bool, rating, total, loaded, stage}`; при `done` в `data` лежит `{branch_id, mode: "2gis"|"text", stats (None в text), analysis, replies: [{review: Quote, reply}], generated_at}`; название/рейтинг пишутся в `branches`
- `main.py`: `app` (lifespan: `db.init()`, запуск фоновых задач — пока пустой список), маршруты из раздела «API бэкенда» спеки кроме `/r/{slug}` (Task 7); IP — первый адрес из `X-Forwarded-For`, иначе `request.client.host`

- [ ] **Step 1: Тесты** (`fastapi.testclient`, `DATA_DIR` во временной папке, `twogis.fetch_reviews` / `analysis.analyze` / `analysis.draft_replies` подменены):

```python
def test_bad_link_returns_422_bad_link()
def test_report_lifecycle_reaches_done_with_expected_shape()   # ключи report: branch_id, mode, stats, analysis, replies, generated_at
def test_second_request_same_branch_reuses_slug()              # в т.ч. пока первый ещё не done → fetch_reviews вызван 1 раз
def test_too_few_reviews_sets_error_too_few_and_skips_llm()
def test_not_found_and_source_down_error_codes()
def test_llm_failure_sets_error_llm_failed()
def test_text_mode_builds_report_without_stats()
def test_rate_limit_7th_new_report_from_same_ip_is_429()
def test_cached_report_does_not_consume_limit()
def test_unknown_slug_is_404()
# test_limits.py
def test_rate_limiter_window_slides()
```

- [ ] **Step 2–4:** красные → реализация (анализ и черновики — `asyncio.gather`) → `pytest backend/tests -q` зелёные.
- [ ] **Step 5: Живая проверка.** `backend/.venv/bin/uvicorn app.main:app --app-dir backend --port 8000`; `curl -X POST localhost:8000/api/reports -d '{"url":"https://2gis.ru/moscow/firm/4504127908538375"}' -H 'content-type: application/json'`, затем опрос `GET /api/reports/<slug>` до `done`.
- [ ] **Step 6: Commit** `feat: сборка отчёта и API`

### Task 5: Интерфейс

**Files:** Create `frontend/package.json`, `frontend/vite.config.js` (proxy `/api` и `/r` → `localhost:8000` в dev), `frontend/index.html` (плейсхолдеры `<!--meta-->` в `<head>`), `frontend/src/main.jsx`, `App.jsx`, `api.js`, `styles.css`, `components/Landing.jsx`, `Sample.jsx`, `Progress.jsx`, `Report.jsx`, `Stars.jsx`, `MonthChart.jsx`, `Quote.jsx`, `CopyButton.jsx`

**Interfaces — Consumes:** `POST /api/reports`, `GET /api/reports/{slug}`, `GET /api/config`; форма `report` из Task 4, `analysis` из Task 3, `stats` из Task 2.

- [ ] **Step 1:** `npm create vite` не использовать — файлы руками; зависимости: `react`, `react-dom`, `vite`, `@vitejs/plugin-react`, `@fontsource/golos-text`, `@fontsource/literata`. Подключить только начертания: Golos 400/500/700 и Literata 400 italic, подмножества `cyrillic` и `latin`.
- [ ] **Step 2: Навигация.** `App.jsx`: `/` → `Landing`, `/r/:slug` → опрос раз в секунду → `Progress` либо `Report`; переходы через `history.pushState`, обработка `popstate`. Остановка опроса при `done`/`error` и при уходе со страницы.
- [ ] **Step 3: Landing** по спеке: поле, кнопка «Разобрать отзывы», «Посмотреть на примере» (скрыта, если `example_slug` пуст), образец `Sample` с анимацией маркера (CSS `background-size`, отключается в `prefers-reduced-motion`), три пункта «что будет в разборе». Ошибка `bad_link` — под полем, с предложением вставить отзывы текстом (раскрывает `textarea`); 429 — «Слишком много разборов за час, попробуйте позже».
- [ ] **Step 4: Progress** — строки фактов из `progress`, по мере появления.
- [ ] **Step 5: Report** — блоки и правила скрытия из таблицы спеки. `Quote` подсвечивает `fragment` маркером цвета темы (зелёный/малиновый), остальной текст — Literata italic; подпись «Имя, 3 декабря 2026, ★★★★☆». `MonthChart` — SVG-столбики средней оценки за 12 месяцев, высота от 1 до 5, пустой месяц — пунктирная засечка, под столбиком число отзывов. Ошибки отчёта: `not_found`, `source_down` — текст + форма «вставить отзывы текстом»; `too_few` — «Отзывов пока слишком мало для разбора»; `llm_failed` — кнопка «Попробовать ещё раз».
- [ ] **Step 6: Кнопки.** «Скопировать ответ» → «Скопировано» на 2 с (`navigator.clipboard`, запасной путь — выделение текста); «Скопировать ссылку на разбор»; «Следить за новыми отзывами в Telegram» → `https://t.me/${bot_username}?start=${branch_id}` (скрыта в текстовом режиме).
- [ ] **Step 7: Проверка в браузере** (dev-сервер + бэкенд): пройти ввод → прогресс → отчёт на реальной карточке; скриншоты на 1440 и 390 px; пройти Tab'ом — фокус виден; проверить контраст малинового и зелёного текста на белом (≥4,5:1, при необходимости затемнить оттенок для текста, оставив исходный для маркера). Поправить найденное.
- [ ] **Step 8:** `npm run build` без ошибок; бэкенд отдаёт `frontend/dist` на `/`. **Commit** `feat: интерфейс`

### Task 6: Telegram-бот и мониторинг

**Files:** Create `backend/app/telegram.py`, `backend/app/bot.py`, `backend/app/monitor.py`, `backend/tests/test_monitor.py`, `backend/tests/test_bot.py`; Modify `backend/app/main.py` (запуск `bot.poll_loop()` и `monitor.loop()` в lifespan, только если задан `TELEGRAM_BOT_TOKEN`)

**Interfaces — Consumes:** `db.*`, `twogis.fetch_latest`, `analysis.draft_replies`, `pipeline.start_report`.
**Produces:**
- `telegram.py`: `async call(method: str, **params) -> dict`; `class Blocked(Exception)` (403); `async send(chat_id: int, html: str, buttons: list[list[dict]] | None = None)` — режет до 4096 символов с «…», не разрывая HTML-тег; `async bot_username() -> str` (кэш `getMe`)
- `monitor.py`: `find_new(reviews, last_date: str|None) -> list[Review]` (старые → новые; `last_date None` → `[]`); `format_review(review, name: str, draft: str|None = None, example: bool = False) -> str` (HTML, всё пользовательское через `html.escape`); `format_bulk(reviews, name) -> str` (если новых > 5); `digest_due(now: datetime, last_digest_at: str|None) -> bool` (понедельник, ≥10:00 МСК, не в эту неделю); `async check_branch(branch_id)`; `async loop()`
- `bot.py`: `async handle_update(update: dict)`; `async poll_loop()` (getUpdates, `timeout=30`, offset в памяти, ошибки сети — пауза 5 с и дальше)

- [ ] **Step 1: Тесты** (`telegram.call`, `twogis`, `analysis` подменены, БД во временной папке):

```python
def test_find_new_returns_only_later_than_last_date_oldest_first()
def test_find_new_handles_mixed_timezones()                 # +07:00 против +03:00 — сравнение по моменту времени
def test_format_review_escapes_html()                       # текст '<b>"A&B"</b>' → в результате '&lt;b&gt;'
def test_format_review_example_has_label()                  # example=True → строка начинается с «Пример уведомления»
def test_send_truncates_to_4096()
def test_digest_due_monday_after_10_msk_once_per_week()
def test_check_branch_notifies_subscribers_and_advances_last_date()
def test_check_branch_drafts_reply_only_for_low_rating_without_answer()
def test_check_branch_more_than_5_new_sends_one_bulk_message()
def test_blocked_user_is_unsubscribed()
def test_start_with_branch_subscribes_and_sets_baseline()   # last_review_date = дата самого свежего отзыва
def test_start_without_payload_asks_for_link()
def test_message_with_2gis_link_subscribes_and_sends_report_link()
def test_callback_example_sends_latest_negative_as_example()
def test_callback_stop_unsubscribes()
```

- [ ] **Step 2–4:** красные → реализация → зелёные. Тексты сообщений — из раздела «Telegram-бот» спеки; callback_data: `ex:<branch_id>`, `stop:<branch_id>`; кнопка «Открыть разбор» — `url`, ведёт на `PUBLIC_URL/r/<slug>` (если отчёта нет — `start_report` с ip `bot:<chat_id>`).
- [ ] **Step 5: Живая проверка.** Запустить сервис локально, вручную сдвинуть `branches.last_review_date` на месяц назад и вызвать `check_branch` для подписки тестового чата — уведомление пришло, черновик есть у негативного. Если нет тестового чата — записать в отчёте, что проверка с живым Telegram ждёт владельца, и приложить вывод `format_review` для реального отзыва.
- [ ] **Step 6: Commit** `feat: бот и мониторинг новых отзывов`

### Task 7: Превью ссылки, пример, сборка, README

**Files:** Modify `backend/app/main.py`; Create `backend/app/share.py`, `backend/tests/test_share.py`, `frontend/public/og.png`, `frontend/public/favicon.svg`, `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`, `README.md`

**Interfaces — Produces:** `share.render_index(index_html: str, report: dict|None, slug: str|None) -> str` — подставляет вместо `<!--meta-->` `<title>`, `description`, `og:title`, `og:description`, `og:image` (`PUBLIC_URL/og.png`), `og:url`; для готового отчёта заголовок «{Название или "Карточка 2ГИС"}: рейтинг 4,6 · 328 отзывов», описание — `headline`; иначе — общие тексты сервиса. `ensure_example()` — корутина для lifespan.

- [ ] **Step 1: Тесты:**

```python
def test_meta_for_done_report_has_name_rating_headline()
def test_meta_escapes_quotes_and_angle_brackets()      # название 'Салон "A<B>"' → &quot; &lt;
def test_meta_for_missing_or_unfinished_report_is_generic()
def test_rating_uses_comma_decimal()                   # 4.6 → «4,6»
```

- [ ] **Step 2–3:** реализация; маршрут `GET /r/{slug}` и `/` отдают `render_index(...)`; `pytest backend/tests -q` зелёные.
- [ ] **Step 4: Пример.** Подобрать филиал крупной сети (100+ отзывов, заметный негатив), id — в `.env` как `EXAMPLE_BRANCH_ID`; `ensure_example()` при старте строит отчёт, если нет готового моложе 7 дней; `/api/config` отдаёт его slug.
- [ ] **Step 5: og.png** 1200×630 — вёрстка в фирменных цветах (название, строка «Что клиенты говорят о вашем бизнесе», образец с маркером), снимок headless Chrome; favicon — звезда с маркером.
- [ ] **Step 6: Docker.** `Dockerfile`: стадия `node:22-alpine` → `npm ci && npm run build`; рантайм `python:3.13-slim`, непривилегированный пользователь, `uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips '*'`, `HEALTHCHECK` на `/api/health`. `docker-compose.yml` по спеке. Проверка: `docker compose up --build -d`, `curl localhost:3005/api/health` → 200, открыть `/` и `/r/<пример>`.
- [ ] **Step 7: README** — что это, как запустить локально и в Docker, архитектура в 10 строк, честный раздел «Ограничения» (неофициальный API 2ГИС, название из отзывов).
- [ ] **Step 8:** проверить, что в индексе git нет секретов: `git grep -nE 'sk-or-|[0-9]{9,}:AA' $(git ls-files)` — пусто. **Commit** `feat: превью, пример, docker, readme`

### Task 8: Выкладка

**Files:** Create `deploy/nginx.conf` (vhost-образец)

- [ ] **Step 1:** `git push origin main`.
- [ ] **Step 2: Сервер** (ничего существующего не менять): `git clone` в отдельный каталог; `.env` — ключ OpenRouter и токен бота вписываются без вывода на экран, `PUBLIC_URL=https://<домен>`, `EXAMPLE_BRANCH_ID`; `docker compose up -d --build`; `curl 127.0.0.1:3005/api/health`.
- [ ] **Step 3: Домен.** Требует владельца: DNS-запись для поддомена (запросить в самом начале работ — у неё своя задержка). После неё: vhost nginx по образцу `deploy/nginx.conf`, `nginx -t`, сертификат certbot, reload. **Перед изменением nginx — подтверждение владельца.**
- [ ] **Step 4: Приёмка на проде:** три реальные карточки разных ниш, карточка без негатива, несуществующий id, текстовый режим, пример с главной, превью ссылки в Telegram, подписка в боте и пример уведомления. Результаты — списком, с тем, что не прошло.
