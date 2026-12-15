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

# uv installs the dependencies much faster than pip, with the same resolution.
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv

WORKDIR /app

# Install dependencies first (cached layer), then the rest of the repo.
COPY pyproject.toml README.md ./
COPY src ./src
# server = runtime (intake/OCR, policy search, risk model, agent graph); agents adds the
# Streamlit UI; faker is the one data-extra package the eval imports (generator.scenarios).
# Not the data extra: augraphy pulls in the GUI opencv-python, which needs libGL, which
# this slim image doesn't have, so `import cv2` fails.
RUN uv pip install --system --no-cache -e ".[server,agents]" "faker>=25"

COPY . .

# The Streamlit app (src/priorauth/ui/app.py) is written on another branch; until it lands
# this CMD exits. The eval service in docker-compose.yml overrides the command and works now.
EXPOSE 8501
CMD ["streamlit", "run", "src/priorauth/ui/app.py", "--server.address", "0.0.0.0", "--server.port", "8501"]
