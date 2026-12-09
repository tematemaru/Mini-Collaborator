# Mini Collaborator

A small HTTP + DNS service that receives callbacks from third-party systems and stores everything they send: HTTP requests (headers, query string, body, client IP, method) and DNS lookups (queried name, record type, client IP), each with a UTC timestamp.

Give a client a token, hand it the callback URL or the DNS name that belongs to that token, and every HTTP request or DNS lookup it makes is recorded and grouped under the token.

## Features

- **Token issuing** — `GET /generate` returns a UUID4 token together with a ready-to-use callback URL
- **Callback capture** — `GET`/`POST`/`PUT`/`DELETE`/`PATCH` on `/c/{token}` are all recorded, including headers, query parameters and raw body
- **DNS capture** — the built-in UDP DNS server records every query that arrives: name, record type, client IP; entries land in the same journal with method `DNS`
- **Log inspection** — read the full journal for a token (HTTP and DNS together), newest first
- **Statistics** — total count, unique client IPs, per-method breakdown, time range and a short recent list
- **Automatic cleanup** — a background task deletes records older than a configurable age

> Русский: сервис принимает коллбэки от внешних систем по токену и сохраняет всё, что они прислали: HTTP-запросы (заголовки, query, тело, IP, метод и время) и DNS-запросы (имя, тип записи, IP и время). Выдаёте клиенту токен, отдаёте ему ссылку для коллбэка или DNS-имя — всё пришедшее собирается под этим токеном.

## Quick Start

### Linux / macOS

```bash
python3 -m venv venv
source venv/bin/activate
```

### Windows

```bat
python -m venv venv
venv\Scripts\activate
```

### Both platforms

```bash
pip install -r requirements.txt
cp .env.sample .env
python run.py
```

The service listens on `http://<HOST>:<PORT>` — `0.0.0.0:8000` by default. Check that it is up:

```bash
curl http://127.0.0.1:8000/
```

> Русский: создайте виртуальное окружение, активируйте его, установите зависимости, скопируйте `.env.sample` в `.env` и запустите сервис. Проверка готовности — запрос `curl http://127.0.0.1:8000/`. Перед первым использованием задайте в `.env` реальный `LOCAL_IP`, иначе в выданных ссылках будет `127.0.0.1` и внешние клиенты до вас не дотянутся.

## Docker

```bash
docker build -t mini-collaborator .
docker run -p 8000:8000 -p 1053:53/udp --env-file .env mini-collaborator
```

The image is built from `Dockerfile` (`python:3.14-slim`), exposes `8000` and `53/udp`, and starts with `python run.py` — the same entry point as a local run, so `HOST`, `PORT` and `DEBUG` from the env file apply inside the container unchanged. Change `PORT` in `.env` and the `-p` mapping accordingly (`-p 8000:9000` for `PORT=9000`). The DNS server binds `53/udp` inside the container without issues (containers run as root); the host's own `53` is usually taken by the system resolver, hence the `1053:53/udp` mapping above.

Because the database is a SQLite file (`callbacks.db`) kept inside the container, its data is lost when the container is removed. Mount a host directory to keep it:

```bash
docker run -p 8000:8000 -p 1053:53/udp --env-file .env -v "$(pwd)/data:/app/data" \
  -e DATABASE_URL=sqlite:////app/data/callbacks.db mini-collaborator
```

> Русский: сборка образа и запуск контейнера с пробросом портов 8000 (HTTP) и 1053→53/udp (DNS) и передачей `.env`. Контейнер запускается той же командой `python run.py`, что и локальный запуск, поэтому `HOST`, `PORT` и `DEBUG` из `.env` действуют и внутри него — меняете `PORT`, меняйте и проброс порта в `-p`. Внутри контейнера DNS-сервер слушает 53/udp от root, поэтому привязка проходит всегда; на хосте порт 53 обычно занят системным резолвером, поэтому наружу пробрасываем 1053. Учтите, что SQLite-база лежит внутри контейнера и удаляется вместе с ним — монтируйте директорию и переопределяйте `DATABASE_URL`, если коллбэки должны переживать пересоздание контейнера.

## Environment Variables

Copy `.env.sample` to `.env` and adjust. Values are read from the process environment (a `.env` file is loaded on startup) and every variable has a default, so the service starts with an empty `.env`.

| Variable | Type | Default | Meaning |
|---|---|---|---|
| `HOST` | string | `0.0.0.0` | Address uvicorn binds to |
| `PORT` | int | `8000` | Port uvicorn listens on |
| `LOCAL_IP` | string | `127.0.0.1` | IP substituted into `callback_url` and `server_ip` |
| `DATABASE_URL` | string | `sqlite:///callbacks.db` | SQLAlchemy connection URL |
| `CLEANUP_HOURS` | int | `24` | Maximum record age in hours; older records are deleted |
| `CLEANUP_INTERVAL` | int | `3600` | Seconds between cleanup passes |
| `DNS_ENABLED` | bool | `True` | Enables the built-in UDP DNS server |
| `DNS_PORT` | int | `53` | UDP port for the DNS server; ports below 1024 require root |
| `DNS_DOMAIN` | string | `collab.local` | Domain served and recorded by the DNS server; also used in `GET /generate` |
| `DEBUG` | bool | `False` | `true` enables auto-reload, debug logging and SQL echo |

Notes:

- If a variable is not set, the default above is used — the service does not fail to start.
- Inline comments (`KEY=value  # comment`) are stripped from values at startup, so the same `.env` works both locally (python-dotenv) and with `docker run --env-file`, which does not strip them itself.
- `PORT`, `CLEANUP_HOURS`, `CLEANUP_INTERVAL` and `DNS_PORT` are converted to integers; a non-numeric value makes startup fail.
- The DNS server binds `DNS_PORT`/udp at startup. Ports below 1024 need root; on a bind failure the service logs a warning and keeps running HTTP-only — set `DNS_PORT=1053` for unprivileged runs.
- `DEBUG` is true only when its value lowercases to `true`.
- **`LOCAL_IP` matters most.** It is what gets substituted into the `callback_url` returned by `GET /generate` and into `server_ip` at `/`. Leave it at `127.0.0.1` and callbacks sent from another machine will not reach you. Set it to the machine's real address on the local network, for example `192.168.1.100`.

> Русский: все десять переменных перечислены в таблице со значениями по умолчанию — они совпадают с `app/config.py`. Переменные необязательны: незаданное значение заменяется значением по умолчанию, а числовые переменные (`PORT`, `CLEANUP_HOURS`, `CLEANUP_INTERVAL`, `DNS_PORT`) приводит к целому числу, и некорректное значение приведёт к падению на старте. Инлайн-комментарии в значениях (`KEY=value  # comment`) вырезаются при чтении, поэтому один файл `.env` одинаково работает и локально через python-dotenv, и через `docker run --env-file`, который сам их не понимает. Отдельно отмечена `LOCAL_IP` — она подставляется в `callback_url` из `GET /generate`, поэтому вместо `127.0.0.1` нужно указать реальный адрес машины в локальной сети, иначе внешние клиенты не смогут достучаться. DNS-сервер слушает `DNS_PORT`/udp: порты ниже 1024 требуют прав root, при ошибке привязки сервис пишет предупреждение и работает дальше только с HTTP.

## API Reference

All endpoints are unauthenticated.

### `GET /`

Health and status.

Response `200`:

```json
{
  "status": "ok",
  "service": "Mini Collaborator",
  "version": "2.1.0",
  "server_ip": "192.168.1.100"
}
```

```bash
curl http://127.0.0.1:8000/
```

> Русский: диагностический эндпоинт без аутентификации. Возвращает признак работоспособности `status`, название сервиса, версию и значение `LOCAL_IP` в поле `server_ip`.

### `GET /generate`

Issues a fresh token. A new one is generated on every call; the token itself is **not** written to the database, so it shows up in `GET /tokens` only after at least one callback arrives.

Response `200`:

```json
{
  "token": "f8122962-e378-4fb3-9de0-11ff65c4678b",
  "callback_url": "http://192.168.1.100:8000/c/f8122962-e378-4fb3-9de0-11ff65c4678b",
  "dns": "f8122962-e378-4fb3-9de0-11ff65c4678b.collab.local",
  "created_at": "2026-10-01T18:15:54.117287"
}
```

| Field | Meaning |
|---|---|
| `token` | UUID4 identifier used to group callbacks |
| `callback_url` | Full URL to hand to the third party; built from `LOCAL_IP` and `PORT` |
| `dns` | DNS name for the third party, served by the built-in DNS server; any `<anything>.<dns>` lookup is recorded under the token too |
| `created_at` | ISO 8601 timestamp, UTC |

```bash
curl http://127.0.0.1:8000/generate
```

> Русский: каждый вызов выдаёт новый уникальный токен UUID4. Готовый `callback_url` собирается из `LOCAL_IP` и `PORT`, а не из адреса, по которому пришёл запрос. Поле `dns` — имя `<token>.<DNS_DOMAIN>` для встроенного DNS-сервера: отдайте его клиенту, и его DNS-запросы будут записываться под этим токеном (см. «DNS Capture»). Токен не сохраняется в базе: он появится в `GET /tokens` только после первого коллбэка или DNS-запроса.

### `/c/{token}`

Callback receiver. Accepts `GET`, `POST`, `PUT`, `DELETE` and `PATCH`.

Stored per request: the token, client IP (`"unknown"` if unavailable), HTTP method, all request headers as a JSON object, all query parameters as a JSON object, the body decoded as a string with errors ignored, and a UTC creation timestamp.

The token is **not validated** — any string is accepted and recorded, whether or not `GET /generate` ever issued it.

Response `200`:

```json
{
  "status": "received",
  "token": "f8122962-e378-4fb3-9de0-11ff65c4678b",
  "timestamp": "2026-10-01T18:16:58.468614"
}
```

On a failure while reading the body or saving to the database the service responds with HTTP **500** and a JSON object with the error message:

```json
{"error": "database is locked"}
```

> Русский: принимает пять методов — `GET`, `POST`, `PUT`, `DELETE`, `PATCH`. Сохраняет IP клиента, метод, все заголовки, все query-параметры, тело (ошибки декодирования игнорируются) и время. Токен **не проверяется** — принимается любая строка, даже если `GET /generate` её никогда не выдавал. При сбое чтения тела или записи в базу сервис отвечает HTTP **500** с объектом вида `{"error": "..."}`.

```bash
curl -s -X POST "http://127.0.0.1:8000/c/$TOKEN?source=demo" \
  -H "Content-Type: application/json" \
  -d '{"order": 42, "amount": 19.99}'
```

### DNS Capture

Besides HTTP callbacks the service runs a UDP DNS server in the same process (`DNS_PORT`), so you can catch clients that resolve the token's name — including lookups made before an HTTP callback, or instead of it.

Every parsed query is stored as a journal entry with method `DNS`, the client IP, and a `query` object holding the `name` and the record `qtype`. It appears in `GET /logs/{token}` next to HTTP records and counts in `GET /stats/{token}` — the `methods` breakdown gains `"DNS"` — so `/tokens`, `DELETE /logs/{token}` and automatic cleanup apply to DNS entries as well.

Token grouping: the token is the **first label of the queried name that parses as a UUID**; if there is none, the first label is used. `data123.<token>.collab.local` groups under the token, `www.example.com` groups under `www`. Like HTTP paths, the token is not validated.

Answers for any name under `DNS_DOMAIN` (subdomains included):

| Query type | Response |
|---|---|
| `A` | `LOCAL_IP` |
| `AAAA` | `::1` |
| `TXT` | `"mini-collaborator"` |
| other types | NOERROR, no records |
| names outside `DNS_DOMAIN` | NXDOMAIN |

Every query is recorded regardless of the answer.

Port `53` needs root; a bind failure is not fatal — the service logs a warning and continues HTTP-only. For unprivileged runs set `DNS_PORT=1053`:

```bash
DNS_PORT=1053 python run.py

# Ask the built-in server directly (-p matches DNS_PORT)
dig @127.0.0.1 -p 1053 "$TOKEN.collab.local"
dig @127.0.0.1 -p 1053 TXT "$TOKEN.collab.local"

# Then check the journal — the DNS entry sits next to HTTP ones
curl -s "http://127.0.0.1:8000/logs/$TOKEN" | python3 -m json.tool
```

> Русский: помимо HTTP-коллбэков сервис поднимает UDP DNS-сервер в том же процессе (`DNS_PORT`) и записывает каждый разобранный запрос — имя, тип записи, IP клиента и время — с методом `DNS`. Такие записи попадают в общий журнал `/logs/{token}` и статистику `/stats/{token}` (в `methods` появится `"DNS"`), поэтому `/tokens`, удаление и автоочистка работают с ними одинаково. Токен — первая метка имени, являющаяся UUID; если её нет — первая метка (`data123.<token>.collab.local` группируется под токеном). Ответы для имён под `DNS_DOMAIN`: `A` → `LOCAL_IP`, `AAAA` → `::1`, `TXT` → заглушка; прочие типы — NOERROR без записей, имена вне домена — NXDOMAIN; записывается всё независимо от ответа. Порт ниже 1024 требует root, при ошибке привязки сервис продолжает работу только с HTTP — для запуска без прав задайте `DNS_PORT=1053`.

### `GET /tokens`

Distinct tokens that already have at least one stored callback.

Response `200`:

```json
{"tokens": ["f8122962-e378-4fb3-9de0-11ff65c4678b", "1c9f0b7a-2d3e-4f5a-8b6c-7d8e9f0a1b2c"]}
```

Returns an empty list on an empty database — no error.

```bash
curl http://127.0.0.1:8000/tokens
```

> Русский: список уникальных токенов, по которым уже есть хотя бы одна запись коллбэка. Каждый токен присутствует один раз, даже если записей много. На пустой базе — пустой список, а не ошибка.

### `GET /logs/{token}`

Journal for one token, newest first.

Response `200` — an array sorted by `created_at` descending:

```json
[
  {
    "id": 6,
    "ip": "127.0.0.1",
    "method": "POST",
    "headers": {"host": "127.0.0.1:8000", "content-type": "application/json"},
    "query": {"source": "demo"},
    "body": "{\"order\": 42, \"amount\": 19.99}",
    "created_at": "2026-10-01T18:16:58.530591"
  }
]
```

`headers` and `query` come back as JSON objects, not as strings containing JSON. For an unknown token the response is `200` with an empty array — not `404`.

```bash
curl "http://127.0.0.1:8000/logs/$TOKEN"
```

> Русский: журнал по одному токену, отсортированный по времени от новых к старым. Поля `headers` и `query` возвращаются как готовые JSON-объекты, а не как строки с JSON внутри. Для неизвестного токена ответ — **200 с пустым массивом**, а не 404.

### `GET /stats/{token}`

Aggregated statistics for one token.

Response `200`:

```json
{
  "total": 3,
  "unique_ips": 1,
  "methods": {"POST": 2, "PUT": 1},
  "first_request": "2026-10-01T18:17:02.885718",
  "last_request": "2026-10-01T18:17:02.918125",
  "recent": [
    {"time": "2026-10-01T18:17:02.885718", "method": "POST", "ip": "127.0.0.1"}
  ]
}
```

| Field | Meaning |
|---|---|
| `total` | Number of stored callbacks for the token |
| `unique_ips` | Number of distinct client IPs |
| `methods` | Callback count per method; DNS lookups count as `DNS` |
| `first_request` / `last_request` | Oldest and newest callback, ISO 8601 UTC |
| `recent` | Up to 10 newest entries with `time`, `method`, `ip` |

When the token has no records the service responds with HTTP **404**:

```json
{"error": "Token not found"}
```

`recent` holds up to 10 newest callbacks for the token, sorted by `created_at` descending.

```bash
curl "http://127.0.0.1:8000/stats/$TOKEN"
```

> Русский: агрегаты по токену — общее число записей, количество уникальных IP, распределение по HTTP-методам, границы по времени и список `recent` из 10 самых свежих коллбэков (от новых к старым). При отсутствии записей сервис отвечает HTTP **404** с телом `{"error": "Token not found"}`.

### `DELETE /logs/{token}`

Deletes every stored callback for the token. Records belonging to other tokens are left untouched.

Response `200`:

```json
{"deleted": 3, "token": "f8122962-e378-4fb3-9de0-11ff65c4678b"}
```

Returns `deleted: 0` when there was nothing to remove — no error.

```bash
curl -s -X DELETE "http://127.0.0.1:8000/logs/$TOKEN"
```

> Русский: удаляет все записи по указанному токену и возвращает их количество в поле `deleted`. Записи других токенов не затрагиваются. Если удалять было нечего, приходит `deleted: 0` без ошибки.

## Usage Examples

The full flow: get a token, send it a callback, inspect what came back, then clean up. The token from step 1 is reused throughout.

```bash
# 1. Issue a token and remember it
TOKEN=$(curl -s http://127.0.0.1:8000/generate | python3 -c "import sys,json; print(json.load(sys.stdin)['token'])")
echo "$TOKEN"

# 2. Send a callback to the URL that belongs to it
curl -s -X POST "http://127.0.0.1:8000/c/$TOKEN?source=demo" \
  -H "Content-Type: application/json" \
  -d '{"order": 42, "amount": 19.99}'

# 3. A different method is captured the same way
curl -s -X PUT "http://127.0.0.1:8000/c/$TOKEN" -d 'plain text body'

# 4. Read the journal, newest first
curl -s "http://127.0.0.1:8000/logs/$TOKEN" | python3 -m json.tool

# 5. Aggregate statistics
curl -s "http://127.0.0.1:8000/stats/$TOKEN" | python3 -m json.tool

# 6. The token is now listed
curl -s http://127.0.0.1:8000/tokens

# 7. Clean up
curl -s -X DELETE "http://127.0.0.1:8000/logs/$TOKEN"
```

Pointing a third-party service at the URL is the same thing from its side — it just posts to `callback_url` from `GET /generate`:

```bash
curl -s -X POST "http://192.168.1.100:8000/c/$TOKEN" -d 'anything they send'
```

> Русский: сквозной сценарий — токен из `GET /generate` сохраняется в shell-переменную `TOKEN` и переиспользуется во всех следующих командах. Переменная экспортируется как обычный результат `curl`, поэтому все примеры копируются и выполняются подряд без правок. Внешний сервис при этом просто отправляет запрос на `callback_url` — специальная интеграция не требуется.

## Development

Tests and the linter need the dev requirements on top of the runtime ones:

```bash
pip install -r requirements-dev.txt
pytest
ruff check .
```

`requirements-dev.txt` includes `requirements.txt` and adds `pytest`, `httpx2` and `ruff`; the Docker image installs the runtime list only. CI (`.github/workflows/ci.yml`) runs the same two commands on every push and pull request.

> Русский: для работы с кодом поставьте `requirements-dev.txt` — он включает рантайм-зависимости и добавляет `pytest`, `httpx2` и `ruff`; в Docker-образ ставится только рантайм-список. Тесты запускаются командой `pytest`, линтер — `ruff check .` (`ruff check --fix .` правит автоматически). Те же две команды выполняет CI на каждый push и pull request.

## Project Structure

| Path | Purpose |
|---|---|
| `run.py` | Entry point — starts uvicorn from `HOST`, `PORT`, `DEBUG` |
| `app/main.py` | FastAPI application: all routes and the background cleanup task |
| `app/dns_server.py` | Built-in UDP DNS server: answers queries, stores them as `DNS` records |
| `app/config.py` | Reads every setting from the environment with defaults |
| `app/models.py` | SQLAlchemy `Callback` model and table mapping |
| `app/database.py` | Engine, session factory and the `get_db` dependency |
| `requirements.txt` | Pinned runtime dependencies — the only list the Docker image installs |
| `requirements-dev.txt` | Runtime dependencies plus `pytest`, `httpx2` and `ruff` |
| `ruff.toml` | Linter configuration |
| `pytest.ini` | Test runner configuration — puts the repo root on `sys.path`, so plain `pytest` works |
| `tests/` | Tests — HTTP endpoints, DNS capture and records cleanup; pytest + FastAPI TestClient |
| `.github/workflows/ci.yml` | CI: `ruff` and `pytest` on every push and pull request |
| `.env.sample` | Template for `.env` — copy it and adjust |
| `Dockerfile` | Image definition, `python:3.14-slim`, exposes `8000` and `53/udp` |

Table `callbacks` is created automatically at startup if it does not exist yet.

> Русский: точка входа — `run.py`, вся логика и маршруты — в `app/main.py`, встроенный UDP DNS-сервер — в `app/dns_server.py`, настройки — в `app/config.py`, модель `Callback` — в `app/models.py`, движок и сессии — в `app/database.py`. Таблица `callbacks` создаётся автоматически при старте, если её ещё нет. Тесты лежат в `tests/` (HTTP и очистка — в `test_api.py`, DNS — в `test_dns.py`), запускаются командой `pytest`; для них нужен `requirements-dev.txt`, а не только рантайм-список.

## Troubleshooting

**Port 8000 is already in use**

The process refuses to start or logs an address-in-use error. Free the port or move the service: set `PORT=8080` in `.env` and use the new port in the examples. Find the current holder with `lsof -i :8000`.

**Callbacks do not arrive — check `LOCAL_IP`**

`GET /generate` builds `callback_url` from `LOCAL_IP`, not from the address the request came in on. If `LOCAL_IP` is still `127.0.0.1`, a client on another machine receives a URL pointing at itself. Set `LOCAL_IP` to the machine's real network address and restart the service.

**Data disappears after recreating the container**

`callbacks.db` lives inside the container filesystem, so `docker rm` takes the data with it. Mount a host directory and point `DATABASE_URL` at it — see the Docker section above.

**A freshly issued token is missing from `GET /tokens`**

Expected behaviour: `GET /generate` does not persist the token. It appears only once at least one callback has been recorded for it. Send a request to `/c/<token>` and re-check.

**The DNS server did not start**

The log shows a warning about binding `DNS_PORT`. Ports below 1024 need root, so an unprivileged run cannot take `53`. Set `DNS_PORT=1053` (and in Docker map `-p 1053:53/udp`). The service keeps working HTTP-only either way.

**DNS queries do not group under the token**

Grouping uses the first label of the queried name that parses as a UUID. A name without a UUID label is recorded under its first label instead — check `GET /tokens` for that label, or query the exact `<token>.<DNS_DOMAIN>` name.

**Records vanish earlier than expected**

The cleanup task deletes anything older than `CLEANUP_HOURS`. Raise it to keep history longer, and remember that a record is only removed on the next pass after it expires — the task runs every `CLEANUP_INTERVAL` seconds.

**`pytest` or `ruff` is not found**

The runtime dependency list is enough to start the service but ships no test tooling. Install the dev list — it includes the runtime one: `pip install -r requirements-dev.txt`.

> Русский: разобран типовой набор проблем — занятый порт, незаданный `LOCAL_IP`, потеря SQLite-базы при пересоздании контейнера, отсутствие токена в списке до первого коллбэка, незапустившийся DNS-сервер (порт ниже 1024 требует root — используйте `DNS_PORT=1053`), DNS-запросы вне токена (группировка идёт по первой метке-UUID) и отсутствие `pytest`/`ruff` (нужен `requirements-dev.txt`). Для каждой указано конкретное действие.
