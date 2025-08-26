# syntax=docker/dockerfile:1

ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim AS python-base

# ---- general runtime env ----
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_CACHE_DIR=/.cache \
    PORT=9090 \
    WORKERS=1 \
    THREADS=8

WORKDIR /app

# ---- OS deps (GDAL + build tools) ----
# We install gdal-bin + libgdal-dev so we get `gdal-config` and headers.
# No version pinning: you'll get the latest from apt at build time.
RUN --mount=type=cache,target="/var/cache/apt",sharing=locked \
    --mount=type=cache,target="/var/lib/apt/lists",sharing=locked \
    set -eux; \
    apt-get update; \
    apt-get upgrade -y; \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        gdal-bin libgdal-dev \
        build-essential git ca-certificates \
        libgl1 libglib2.0-0 libsm6 libxext6 libxrender1; \
    rm -rf /var/lib/apt/lists/*

# Helpful env so pip builds (if needed) can find headers;
# also makes behavior stable across images.
ENV GDAL_CONFIG=/usr/bin/gdal-config \
    CPLUS_INCLUDE_PATH=/usr/include/gdal \
    C_INCLUDE_PATH=/usr/include/gdal

# ---- Python: base requirements first ----
COPY requirements-base.txt .
RUN --mount=type=cache,target=${PIP_CACHE_DIR},sharing=locked \
    pip install --upgrade pip setuptools wheel && \
    pip install --no-cache-dir -r requirements-base.txt
    
# ---- Install Python GDAL to match system GDAL (auto-detect version) ----
# This line reads the system GDAL C API version via gdal-config and installs
# the corresponding Python wheel, e.g. GDAL==3.8.*. No manual bumping needed.
RUN --mount=type=cache,target=${PIP_CACHE_DIR},sharing=locked \
    set -eux; \
    GDAL_VER="$(${GDAL_CONFIG} --version)"; \
    echo "Detected GDAL C library: ${GDAL_VER}"; \
    pip install --no-cache-dir "GDAL==${GDAL_VER}.*"

# ---- Project requirements (do NOT pin GDAL here) ----
# If your requirements.txt currently lists GDAL, remove it (the Dockerfile installs it).
COPY requirements.txt .
RUN --mount=type=cache,target=${PIP_CACHE_DIR},sharing=locked \
    pip install --no-cache-dir -r requirements.txt

# ---- Optional test requirements (driven by build arg) ----
ARG TEST_ENV
COPY requirements-test.txt .
RUN --mount=type=cache,target=${PIP_CACHE_DIR},sharing=locked \
    if [ "${TEST_ENV:-false}" = "true" ]; then \
      pip install --no-cache-dir -r requirements-test.txt; \
    fi

# ---- App code ----
COPY . .

EXPOSE 9090

# Gunicorn entrypoint (same as yours)
# If you prefer to force a specific model class, you can change _wsgi:app or
# set envs that your _wsgi module reads (MODEL_MODULE, MODEL_CLASS, etc).
CMD gunicorn --preload --bind :$PORT --workers $WORKERS --threads $THREADS --timeout 0 _wsgi:app
