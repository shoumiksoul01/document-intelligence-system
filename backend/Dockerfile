# Bookworm has Tesseract 5.3. The 5.5 in newer releases drops whole Bangla lines from some pages.
FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-eng tesseract-ocr-ben poppler-utils libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
# Default is the lite install (no PyTorch). Build with --build-arg REQUIREMENTS=requirements-full.txt
# for Celery workers and local sentence-transformers embeddings.
ARG REQUIREMENTS=requirements.txt
COPY requirements*.txt ./
RUN if [ "$REQUIREMENTS" = "requirements-full.txt" ]; then \
        pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu; \
    fi \
    && pip install --no-cache-dir -r "$REQUIREMENTS"
COPY . .
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
# Hosts such as Render and Koyeb set PORT; locally it is 8000.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
