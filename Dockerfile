FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# RAG extras (sentence-transformers, qdrant) are not installed: search falls back to keyword mode.
ENV GAMEWEAVER_HOST=0.0.0.0 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "python migrate.py && python app.py"]
