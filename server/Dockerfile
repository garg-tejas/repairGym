# Build from the repository root: docker build -f server/Dockerfile -t repairgym .
FROM python:3.11-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY server ./server
COPY results/repair/tasks.jsonl results/repair/evidence.json ./results/repair/
RUN pip install --no-cache-dir ".[openenv]"

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
# The keys are given at run time (docker run -e E2B_API_KEY); none are built into the image.
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8000"]
