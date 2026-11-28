FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000
EXPOSE 53/udp

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]