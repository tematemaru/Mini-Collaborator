FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000
EXPOSE 53/udp

# Точка входа та же, что и локально: HOST, PORT и DEBUG из окружения
# (в том числе из --env-file) применяются и в контейнере.
CMD ["python", "run.py"]