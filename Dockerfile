FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BRIDGE_HOST=0.0.0.0 \
    BRIDGE_PORT=8000

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY research/ ./research/
COPY api/ ./api/
COPY frontend/bridge.py frontend/bridge_worker.py ./frontend/

EXPOSE 8000

CMD ["python", "-B", "frontend/bridge.py"]
