import asyncio
import json
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import timedelta

from fastapi import Depends, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import __version__
from app.config import Config
from app.database import Base, SessionLocal, engine, get_db
from app.dns_server import start_dns_server
from app.models import Callback, utcnow

# Создаем таблицы
Base.metadata.create_all(bind=engine)


def cleanup_once(db: Session) -> int:
    """Удаляет записи старше CLEANUP_HOURS и возвращает число удалённых."""
    cutoff = utcnow() - timedelta(hours=Config.CLEANUP_HOURS)
    return db.query(Callback).filter(Callback.created_at < cutoff).delete()


async def cleanup_old_callbacks():
    """Автоматическая очистка старых записей"""
    while True:
        await asyncio.sleep(Config.CLEANUP_INTERVAL)
        db = SessionLocal()
        try:
            deleted = cleanup_once(db)
            db.commit()
            if Config.DEBUG and deleted:
                print(f"[CLEANUP] Удалено {deleted} старых записей")
        except Exception as e:
            print(f"[ERROR] Очистка БД: {e}")
        finally:
            db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Запуск фоновых задач и DNS-сервера при старте, корректная остановка при выключении"""
    task = asyncio.create_task(cleanup_old_callbacks())
    dns_transport = None
    if Config.DNS_ENABLED:
        try:
            dns_transport = await start_dns_server(
                local_ip=Config.LOCAL_IP,
                domain=Config.DNS_DOMAIN,
                port=Config.DNS_PORT,
                host=Config.HOST,
            )
            print(f"[DNS] Слушает {Config.HOST}:{Config.DNS_PORT}/udp, домен {Config.DNS_DOMAIN}")
        except OSError as e:
            print(f"[DNS] Не удалось запустить DNS-сервер (порт {Config.DNS_PORT}/udp): {e}")
            print("[DNS] Сервис продолжает работу без DNS. Порты ниже 1024 требуют "
                  "прав root — попробуйте DNS_PORT=1053")
    yield
    task.cancel()
    if dns_transport is not None:
        dns_transport.close()
    with suppress(asyncio.CancelledError):
        await task


app = FastAPI(
    title="Mini Collaborator",
    version=__version__,
    debug=Config.DEBUG,
    lifespan=lifespan,
)


@app.get("/")
def root():
    return {
        "status": "ok",
        "service": "Mini Collaborator",
        "version": __version__,
        "server_ip": Config.LOCAL_IP
    }


@app.get("/generate")
def generate_token():
    token = str(uuid.uuid4())
    return {
        "token": token,
        "callback_url": f"http://{Config.LOCAL_IP}:{Config.PORT}/c/{token}",
        "dns": f"{token}.{Config.DNS_DOMAIN}",  # имя для встроенного DNS-сервера
        "created_at": utcnow().isoformat()
    }


@app.api_route("/c/{token}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def collect(token: str, request: Request, db: Session = Depends(get_db)):
    try:
        body = await request.body()

        callback = Callback(
            token=token,
            ip=request.client.host if request.client else "unknown",
            method=request.method,
            headers=json.dumps(dict(request.headers)),
            query=json.dumps(dict(request.query_params)),
            body=body.decode(errors="ignore")
        )

        db.add(callback)
        await run_in_threadpool(db.commit)

        return {
            "status": "received",
            "token": token,
            "timestamp": utcnow().isoformat()
        }
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@app.get("/logs/{token}")
def get_logs(token: str, db: Session = Depends(get_db)):
    rows = (
        db.query(Callback)
        .filter(Callback.token == token)
        .order_by(Callback.created_at.desc())
        .all()
    )

    return [
        {
            "id": row.id,
            "ip": row.ip,
            "method": row.method,
            "headers": json.loads(row.headers),
            "query": json.loads(row.query),
            "body": row.body,
            "created_at": row.created_at.isoformat()
        }
        for row in rows
    ]


@app.get("/tokens")
def list_tokens(db: Session = Depends(get_db)):
    rows = db.query(Callback.token).distinct().all()
    return {"tokens": [row[0] for row in rows]}


@app.get("/stats/{token}")
def get_stats(token: str, db: Session = Depends(get_db)):
    total = db.query(func.count(Callback.id)).filter(Callback.token == token).scalar()

    if not total:
        return JSONResponse(status_code=404, content={"error": "Token not found"})

    unique_ips = (
        db.query(func.count(func.distinct(Callback.ip)))
        .filter(Callback.token == token)
        .scalar()
    )
    methods = dict(
        db.query(Callback.method, func.count(Callback.id))
        .filter(Callback.token == token)
        .group_by(Callback.method)
        .all()
    )
    first_request = (
        db.query(func.min(Callback.created_at))
        .filter(Callback.token == token)
        .scalar()
    )
    last_request = (
        db.query(func.max(Callback.created_at))
        .filter(Callback.token == token)
        .scalar()
    )
    recent_rows = (
        db.query(Callback)
        .filter(Callback.token == token)
        .order_by(Callback.created_at.desc())
        .limit(10)
        .all()
    )

    return {
        "total": total,
        "unique_ips": unique_ips,
        "methods": methods,
        "first_request": first_request.isoformat(),
        "last_request": last_request.isoformat(),
        "recent": [
            {
                "time": r.created_at.isoformat(),
                "method": r.method,
                "ip": r.ip
            }
            for r in recent_rows
        ]
    }


@app.delete("/logs/{token}")
def delete_logs(token: str, db: Session = Depends(get_db)):
    deleted = db.query(Callback).filter(Callback.token == token).delete()
    db.commit()
    return {"deleted": deleted, "token": token}
