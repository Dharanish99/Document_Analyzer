FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Runtime libraries needed by OpenCV and PaddlePaddle on Debian slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt pyproject.toml ./
COPY src ./src
RUN pip install --upgrade pip \
    && pip install -r requirements.txt \
    && pip install --no-deps -e .

COPY app.py .env.example README.md ./
COPY scripts ./scripts
COPY docs ./docs
RUN mkdir -p storage

EXPOSE 8000

CMD ["uvicorn", "document_analyzer.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
