# Sonus 2 server image. Used by Fly.io (fly deploy) and any other Docker host.
# It ships the prebuilt web interface in frontend/dist; after editing the UI,
# run `npm run build` in frontend/ before deploying.

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOST=0.0.0.0 \
    PORT=8080 \
    DATA_DIR=/data
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ backend/
COPY frontend/dist frontend/dist
RUN useradd --create-home --uid 1000 sonus && mkdir -p /data
COPY deploy/entrypoint.sh /entrypoint.sh
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health')"
# The entrypoint makes the data disk writable, then runs Sonus as an unprivileged user.
# One worker: the background sync runs inside the app and SQLite expects a single writer process.
ENTRYPOINT ["sh", "/entrypoint.sh"]
