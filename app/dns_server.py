"""Встроенный UDP DNS-сервер: отвечает на запросы и записывает их в журнал
коллбэков с методом "DNS", поэтому HTTP- и DNS-взаимодействия группируются
под одним токеном."""

import asyncio
import json
import uuid

from dnslib import AAAA, QTYPE, RCODE, RR, TXT, A, DNSRecord

from app.database import SessionLocal
from app.models import Callback


def extract_token(name: str) -> str:
    """Токен из имени запроса: первая метка, являющаяся UUID, иначе первая метка.

    `<token>.collab.local` -> token
    `data123.<token>.collab.local` -> token (данные в поддомене)
    `www.example.com` -> "www" (токен, как и в HTTP, не проверяется)
    """
    labels = name.rstrip(".").split(".")
    for label in labels:
        try:
            return str(uuid.UUID(label))
        except ValueError:
            continue
    return labels[0] if labels and labels[0] else "unknown"


def build_reply(request: DNSRecord, local_ip: str, domain: str) -> DNSRecord:
    """Ответ для имён под `domain`: A -> LOCAL_IP, AAAA -> ::1, TXT -> заглушка;
    остальные типы — NOERROR без записей; имена вне домена — NXDOMAIN."""
    reply = request.reply()
    qname = request.q.qname
    name = str(qname).rstrip(".")
    if name != domain and not name.endswith("." + domain):
        reply.header.rcode = RCODE.NXDOMAIN
        return reply
    if request.q.qtype == QTYPE.A:
        reply.add_answer(RR(qname, QTYPE.A, rdata=A(local_ip), ttl=30))
    elif request.q.qtype == QTYPE.AAAA:
        reply.add_answer(RR(qname, QTYPE.AAAA, rdata=AAAA("::1"), ttl=30))
    elif request.q.qtype == QTYPE.TXT:
        reply.add_answer(RR(qname, QTYPE.TXT, rdata=TXT("mini-collaborator"), ttl=30))
    return reply


class DNSProtocol(asyncio.DatagramProtocol):
    """Разбирает датаграммы, сохраняет запрос в БД и шлёт ответ."""

    def __init__(self, local_ip: str, domain: str):
        self.local_ip = local_ip
        self.domain = domain
        self.transport = None
        self._tasks = set()  # ссылки на задачи: без них их может собрать GC до завершения

    def connection_made(self, transport):
        self.transport = transport

    def connection_lost(self, exc):
        self.transport = None

    def datagram_received(self, data, addr):
        task = asyncio.get_running_loop().create_task(self._handle(data, addr))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _handle(self, data, addr):
        try:
            request = DNSRecord.parse(data)
        except Exception:
            return  # мусорный пакет — нечего ни разбирать, ни отвечать

        name = str(request.q.qname)
        qtype = QTYPE[request.q.qtype]
        token = extract_token(name)

        try:
            await asyncio.to_thread(self._save, token, addr[0], name, qtype)
        except Exception as e:
            print(f"[ERROR] Сохранение DNS-запроса: {e}")

        if self.transport is None or self.transport.is_closing():
            return  # транспорт закрыли, пока шла запись в БД, — отвечать некуда
        reply = build_reply(request, self.local_ip, self.domain)
        self.transport.sendto(reply.pack(), addr)

    @staticmethod
    def _save(token: str, ip: str, name: str, qtype: str):
        db = SessionLocal()
        try:
            db.add(Callback(
                token=token,
                ip=ip,
                method="DNS",
                headers=json.dumps({"transport": "udp"}),
                query=json.dumps({"name": name, "qtype": qtype}),
                body="",
            ))
            db.commit()
        finally:
            db.close()


async def start_dns_server(local_ip: str, domain: str, port: int, host: str):
    """Поднимает UDP-сервер и возвращает транспорт. Бросает OSError, если
    порт занят или нет прав (например, <1024 без root)."""
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: DNSProtocol(local_ip, domain),
        local_addr=(host, port),
    )
    return transport
