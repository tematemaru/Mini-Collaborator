import os

from dotenv import load_dotenv

load_dotenv()

def _get(name, default):
    """os.getenv с чисткой инлайн-комментария '  # ...' из значения.

    docker --env-file, в отличие от python-dotenv, не вырезает комментарий
    и передаёт значение целиком — чистим сами, чтобы один и тот же .env
    работал и локально, и в контейнере.
    """
    value = os.getenv(name)
    if value is None:
        return default
    return value.split(" #", 1)[0].strip()

class Config:
    HOST = _get("HOST", "0.0.0.0")
    PORT = int(_get("PORT", "8000"))
    LOCAL_IP = _get("LOCAL_IP", "127.0.0.1")
    DATABASE_URL = _get("DATABASE_URL", "sqlite:///callbacks.db")
    CLEANUP_HOURS = int(_get("CLEANUP_HOURS", "24"))
    CLEANUP_INTERVAL = int(_get("CLEANUP_INTERVAL", "3600"))
    DEBUG = _get("DEBUG", "False").lower() == "true"

    # Встроенный UDP DNS-сервер
    DNS_ENABLED = _get("DNS_ENABLED", "True").lower() == "true"
    DNS_PORT = int(_get("DNS_PORT", "53"))
    DNS_DOMAIN = _get("DNS_DOMAIN", "collab.local")
