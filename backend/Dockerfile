FROM python:3.12-slim

# print() i logi od razu widoczne w docker compose logs
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# kod aplikacji razem z app/sql/transakcje.sql
COPY app/ ./app/

# katalog na skany PDF (w compose montowany jest tu wolumen uploads)
RUN mkdir -p /app/uploads

EXPOSE 8000

# app.main:app = obiekt "app" w pliku app/main.py
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
