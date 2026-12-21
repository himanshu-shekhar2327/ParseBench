# ParseBench as one container: the FastAPI backend serves the built frontend.
# Listens on $PORT (Google Cloud Run sets 8080), or on 7860 when PORT is unset
# (a Hugging Face Docker Space). Runs anywhere Docker does:
#   docker build -t parsebench .
#   docker run -p 7860:7860 parsebench        -> http://localhost:7860
# Only the local parsers (LiteParse, Docling) work unless you pass cloud keys
# with -e; see "Deploy" in README.md before you do that on a public server.

# ---- 1. Build the frontend -------------------------------------------------
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2. Backend and parsers ------------------------------------------------
FROM python:3.10-slim-bookworm

# LibreOffice lets LiteParse read DOCX, XLSX and PPTX; the GL and GLib
# libraries are what OpenCV (used by Docling's OCR) loads at import time.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libreoffice-writer-nogui libreoffice-calc-nogui libreoffice-impress-nogui \
        libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# The CPU build of PyTorch first: the default wheels bundle CUDA (gigabytes
# that a CPU-only Space never uses).
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
        --extra-index-url https://download.pytorch.org/whl/cpu

# Hugging Face runs the container as user id 1000.
RUN useradd --create-home --uid 1000 user
USER user
ENV HOME=/home/user \
    PYTHONUNBUFFERED=1
WORKDIR /home/user/app

COPY --chown=user backend/ backend/
COPY --chown=user parsers/ parsers/
COPY --chown=user results/ results/
COPY --chown=user scripts/warm_up_parsers.py scripts/

# Download the OCR data and layout models now, into the image, instead of on
# the first visitor's parse. Fails the build if a local parser cannot run.
RUN python scripts/warm_up_parsers.py

COPY --chown=user --from=frontend /app/frontend/dist frontend/dist

# A public demo by default: uploads are shared with every visitor and deleted
# 24 hours after their last run. PARSEBENCH_PASSWORD locks it with a password.
ENV PARSEBENCH_FRONTEND_DIR=/home/user/app/frontend/dist \
    PARSEBENCH_DATA_DIR=/home/user/data \
    PARSEBENCH_PUBLIC_DEMO=1 \
    PARSEBENCH_KEEP_HOURS=24

EXPOSE 7860
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port \"${PORT:-7860}\""]
