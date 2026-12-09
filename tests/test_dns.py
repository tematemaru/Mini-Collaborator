import asyncio
import json
import socket
import uuid

from dnslib import QTYPE, RCODE, DNSQuestion, DNSRecord
from fastapi.testclient import TestClient

from app import config
from app.database import SessionLocal
from app.dns_server import build_reply, extract_token, start_dns_server
from app.main import app
from app.models import Callback


def make_query(name, qtype=QTYPE.A):
    return DNSRecord(q=DNSQuestion(name, qtype))


def test_extract_token_uuid():
    token = str(uuid.uuid4())
    # канонический вид — как в /generate
    assert extract_token(f"{token}.collab.local") == token
    # данные в поддомене перед токеном тоже группируются под токен
    assert extract_token(f"data123.{token}.collab.local") == token
    # uppercase-UUID приводится к каноническому виду
    assert extract_token(f"{token.upper()}.collab.local") == token


def test_extract_token_fallback():
    # без UUID-метки группируем по первой метке — токен не проверяется
    assert extract_token("www.example.com") == "www"
    assert extract_token("collab.local") == "collab"


def test_reply_a_for_our_domain():
    reply = build_reply(make_query("token.collab.local"), "10.0.0.1", "collab.local")
    assert QTYPE[reply.rr[0].rtype] == "A"
    assert str(reply.rr[0].rdata) == "10.0.0.1"


def test_reply_txt_and_aaaa():
    reply = build_reply(make_query("t.collab.local", QTYPE.TXT), "10.0.0.1", "collab.local")
    assert "mini-collaborator" in str(reply.rr[0].rdata)

    reply = build_reply(make_query("t.collab.local", QTYPE.AAAA), "10.0.0.1", "collab.local")
    assert str(reply.rr[0].rdata) == "::1"


def test_reply_other_types_noerror_without_records():
    reply = build_reply(make_query("t.collab.local", QTYPE.MX), "10.0.0.1", "collab.local")
    assert reply.header.rcode != RCODE.NXDOMAIN
    assert not reply.rr


def test_reply_nxdomain_outside_domain():
    for name in ("www.google.com", "xevilcollab.local"):
        reply = build_reply(make_query(name), "10.0.0.1", "collab.local")
        assert reply.header.rcode == RCODE.NXDOMAIN
        assert not reply.rr


def test_dns_server_records_query_and_answers():
    async def scenario():
        # порт 0 -> свободный ephemeral-порт, прав root не требуется
        transport = await start_dns_server("127.0.0.1", "collab.local", 0, "127.0.0.1")
        port = transport.get_extra_info("sockname")[1]
        token = str(uuid.uuid4())
        try:
            q = DNSRecord(q=DNSQuestion(f"{token}.collab.local", QTYPE.A))
            # send блокирующий — выносим из потока цикла, иначе сервер не ответит
            raw = await asyncio.to_thread(q.send, "127.0.0.1", timeout=3, port=port)
            reply = DNSRecord.parse(raw)
            assert str(reply.rr[0].rdata) == "127.0.0.1"
            return token
        finally:
            transport.close()

    token = asyncio.run(scenario())

    # ответ пришёл после сохранения, значит запись уже в БД
    db = SessionLocal()
    try:
        row = db.query(Callback).filter(
            Callback.token == token, Callback.method == "DNS"
        ).one()
        assert row.ip == "127.0.0.1"
        assert json.loads(row.query)["qtype"] == "A"
        assert json.loads(row.query)["name"] == f"{token}.collab.local."
        assert json.loads(row.headers) == {"transport": "udp"}
        assert row.body == ""
    finally:
        db.close()


def test_app_keeps_working_http_only_when_dns_port_is_taken(monkeypatch, capsys):
    # держим UDP-порт занятым — так же, как его держит системный резолвер на 53
    blocker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    blocker.bind(("0.0.0.0", 0))
    monkeypatch.setattr(config.Config, "DNS_ENABLED", True)
    monkeypatch.setattr(config.Config, "DNS_PORT", blocker.getsockname()[1])

    try:
        with TestClient(app) as client:
            response = client.get("/")
            assert response.status_code == 200
            assert response.json()["status"] == "ok"

        # сервис не упал, а предупредил и продолжил работу без DNS
        assert "продолжает работу без DNS" in capsys.readouterr().out
    finally:
        blocker.close()
