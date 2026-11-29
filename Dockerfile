# Internship Application Tracker: container image.
#
# Build:  docker build -t internship-tracker .
# Run:    docker run -d --name tracker -p 8000:8000 -v tracker-data:/data internship-tracker
# Open:   http://localhost:8000

# Slim Debian-based Python image: much smaller than the full image, and it
# keeps the standard glibc, so packages install from prebuilt wheels.
FROM python:3.12-slim

# PYTHONDONTWRITEBYTECODE: no .pyc files in the image.
# PYTHONUNBUFFERED: print logs immediately, so `docker logs` shows them live.
# DATABASE_PATH: where the app keeps its SQLite file (read by app/config.py).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABASE_PATH=/data/applications.db

WORKDIR /app

# Run as a normal user, not root. If the app were ever compromised, the
# attacker would not control the whole container. The user owns /data only.
RUN useradd --system --uid 10001 --no-create-home appuser \
    && mkdir /data \
    && chown appuser /data

# Copy ONLY requirements first. Docker caches each step (layer). As long as
# requirements.txt is unchanged, the slow pip install is reused when only
# application code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Application code (tests, docs and other files are excluded by .dockerignore).
COPY app ./app

USER appuser

# /data holds the SQLite file. Mount a volume here, or data is lost when the
# container is removed.
VOLUME /data

EXPOSE 8000

# Docker marks the container "healthy" or "unhealthy" using the /health route.
# Python is used instead of curl because the slim image does not include curl.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=2)"]

# 0.0.0.0 = listen on all interfaces. Inside a container, 127.0.0.1 would be
# unreachable from outside. The exec (JSON) form makes uvicorn PID 1, so it
# receives SIGTERM on `docker stop` and shuts down cleanly.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
