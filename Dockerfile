# PriorAuth Intelligence: one image for the review UI and the evaluation.
# No secrets are baked in: pass GEMINI_API_KEY etc. at run time (docker compose reads .env).
# Python 3.12 to match .python-version and requires-python in pyproject.toml.
# CI passes the same official image from the AWS ECR Public mirror
# (public.ecr.aws/docker/library/python:3.12-slim): Docker Hub rate-limits pulls from shared runners.
ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}

# uv: use the image's Python (never download one), compile .pyc at install for a faster
# start, copy files instead of linking, and keep no download cache in the image.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1

# Tesseract for OCR of scanned faxes and photographed insurance cards.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

# Same uv version as CI (.github/workflows/ci.yml).
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /bin/uv

WORKDIR /app

# server = runtime (intake/OCR, policy search, risk model, agent graph); agents adds the
# Streamlit UI; eval is faker, the one data-extra package the eval imports.
# Not the data extra: augraphy pulls in the GUI opencv-python, which needs libGL, which
# this slim image doesn't have, so `import cv2` fails.
# Dependencies first, exact versions from uv.lock (cached layer), then the project itself.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-install-project --extra server --extra agents --extra eval

COPY . .
RUN uv sync --locked --extra server --extra agents --extra eval

# The venv's python, streamlit, pytest first on PATH (docker-compose commands rely on this).
ENV PATH="/app/.venv/bin:$PATH"

# The Streamlit review screen. The eval service in docker-compose.yml overrides the command.
EXPOSE 8501
CMD ["streamlit", "run", "src/priorauth/ui/app.py", "--server.address", "0.0.0.0", "--server.port", "8501"]
