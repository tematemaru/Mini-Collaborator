import os
import tempfile

# Тестовая БД во временной директории — не трогаем рабочую callbacks.db.
# Переменная выставывается до импорта app, так как config читает её при импорте,
# а load_dotenv не переопределяет уже заданные переменные окружения.
_TEST_DIR = tempfile.mkdtemp(prefix="mini-collaborator-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TEST_DIR, 'test.db')}"

# DNS-сервер в тестах не нужен: проверяем его напрямую на свободном порту.
os.environ["DNS_ENABLED"] = "False"
