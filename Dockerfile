# PriorAuth Intelligence: one image for the review UI and the evaluation.
# No secrets are baked in: pass GEMINI_API_KEY etc. at run time (docker compose reads .env).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Tesseract for OCR of scanned faxes and photographed insurance cards.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies first (cached layer), then the rest of the repo.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install -e ".[data,agents,ml]"

COPY . .

# The Streamlit app (src/priorauth/ui/app.py) is written on another branch; until it lands
# this CMD exits. The eval service in docker-compose.yml overrides the command and works now.
EXPOSE 8501
CMD ["streamlit", "run", "src/priorauth/ui/app.py", "--server.address", "0.0.0.0", "--server.port", "8501"]
