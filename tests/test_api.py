import json
import uuid
from datetime import timedelta

from fastapi.testclient import TestClient

from app import __version__, config
from app.database import SessionLocal
from app.main import app, cleanup_once
from app.models import Callback, utcnow


def test_root():
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == "Mini Collaborator"
        assert data["version"] == __version__  # версия одна на весь сервис
        assert data["server_ip"] == config.Config.LOCAL_IP


def test_generate():
    with TestClient(app) as client:
        response = client.get("/generate")
        assert response.status_code == 200
        data = response.json()
        uuid.UUID(data["token"])  # валидный UUID, иначе будет исключение
        assert data["callback_url"].endswith(f"/c/{data['token']}")
        assert data["dns"] == f"{data['token']}.collab.local"


def test_collect_logs_stats_and_tokens():
    with TestClient(app) as client:
        token = client.get("/generate").json()["token"]

        r = client.post(f"/c/{token}?source=demo", json={"order": 42})
        assert r.status_code == 200
        assert r.json()["status"] == "received"

        r = client.put(f"/c/{token}", content="plain text")
        assert r.status_code == 200

        # токен попадает в список только после первого коллбэка
        assert token in client.get("/tokens").json()["tokens"]

        logs = client.get(f"/logs/{token}").json()
        assert len(logs) == 2
        assert logs[0]["method"] == "PUT"  # новые записи сверху
        assert logs[1]["method"] == "POST"
        assert logs[1]["query"] == {"source": "demo"}
        assert json.loads(logs[1]["body"]) == {"order": 42}
        assert logs[1]["headers"]["content-type"] == "application/json"

        stats = client.get(f"/stats/{token}").json()
        assert stats["total"] == 2
        assert stats["unique_ips"] >= 1
        assert stats["methods"] == {"POST": 1, "PUT": 1}
        assert stats["first_request"] <= stats["last_request"]
        assert len(stats["recent"]) == 2
        assert stats["recent"][0]["method"] == "PUT"  # самые свежие сверху


def test_stats_unknown_token_returns_404():
    with TestClient(app) as client:
        response = client.get("/stats/does-not-exist")
        assert response.status_code == 404
        assert response.json() == {"error": "Token not found"}


def test_logs_unknown_token_returns_empty_list():
    with TestClient(app) as client:
        response = client.get("/logs/does-not-exist")
        assert response.status_code == 200
        assert response.json() == []


def test_token_is_not_validated():
    with TestClient(app) as client:
        r = client.get("/c/arbitrary-string")
        assert r.status_code == 200
        assert r.json()["token"] == "arbitrary-string"


def test_config_strips_inline_comments(monkeypatch):
    # docker --env-file не вырезает ' # ...' из значения, конфиг должен чистить сам
    monkeypatch.setenv("TEST_VALUE", "3600  # секунд")
    assert config._get("TEST_VALUE", "0") == "3600"

    # значение без комментария не искажается
    monkeypatch.setenv("TEST_VALUE", "8000")
    assert config._get("TEST_VALUE", "0") == "8000"

    # незаданная переменная -> значение по умолчанию
    monkeypatch.delenv("TEST_VALUE", raising=False)
    assert config._get("TEST_VALUE", "0") == "0"


def test_delete_logs():
    with TestClient(app) as client:
        token = client.get("/generate").json()["token"]
        client.post(f"/c/{token}")

        r = client.delete(f"/logs/{token}")
        assert r.status_code == 200
        assert r.json() == {"deleted": 1, "token": token}

        # повторное удаление — не ошибка
        r = client.delete(f"/logs/{token}")
        assert r.status_code == 200
        assert r.json()["deleted"] == 0


def test_cleanup_removes_only_outdated_records(monkeypatch):
    monkeypatch.setattr(config.Config, "CLEANUP_HOURS", 24)
    old_token, fresh_token = str(uuid.uuid4()), str(uuid.uuid4())

    db = SessionLocal()
    try:
        db.add(Callback(
            token=old_token,
            ip="10.0.0.1",
            method="POST",
            headers="{}",
            query="{}",
            body="",
            created_at=utcnow() - timedelta(hours=25),  # старше срока хранения
        ))
        db.add(Callback(
            token=fresh_token,
            ip="10.0.0.1",
            method="DNS",
            headers="{}",
            query="{}",
            body="",
        ))
        db.commit()

        def stored(token):
            return db.query(Callback).filter(Callback.token == token).count()

        assert cleanup_once(db) == 1
        db.commit()
        assert stored(old_token) == 0
        assert stored(fresh_token) == 1

        # устаревших записей больше нет — повторная очистка ничего не удаляет
        assert cleanup_once(db) == 0
    finally:
        db.close()
