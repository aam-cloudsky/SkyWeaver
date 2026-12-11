# SkyWeaver: the backend, serving the built frontend at the same address.
#
#   docker build -t skyweaver .
#   docker run --rm -p 8000:8000 skyweaver
#
# With the service of Loom, use docker-compose.yml.
FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# No address is given at build time: the page uses the address it is served from.
RUN npm run build

FROM python:3.12-slim
# git: the dependency on Reed is a repository. The geospatial wheels bring
# their own libraries.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY examples ./examples
COPY data ./data
COPY --from=frontend /frontend/dist /app/static
ENV SKYWEAVER_STATIC_DIR=/app/static HOST=0.0.0.0 PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=60s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["python", "examples/droneport_experiment/run_server.py"]
