# syntax=docker/dockerfile:1
# MiroFish - imagen de producción (un solo servicio: Flask + SPA compilada)

# ---------- Stage 1: compilar el frontend (Vue + Vite) ----------
FROM node:20-slim AS frontend
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./frontend/
RUN npm ci --prefix frontend --no-audit --no-fund
COPY frontend ./frontend
COPY locales ./locales
# API en el mismo origen: rutas relativas
ENV VITE_API_BASE_URL=""
RUN cd frontend && npm run build

# ---------- Stage 2: backend Python + gunicorn ----------
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/backend/.venv \
    FLASK_ENV=production \
    PORT=5001

RUN apt-get update \
  && apt-get install -y --no-install-recommends libgomp1 ca-certificates \
  && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /uvx /bin/

WORKDIR /app/backend

# Dependencias primero (cache de capas)
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Código del backend y frontend compilado
COPY backend/ ./
RUN uv sync --frozen --no-dev
COPY locales /app/locales
COPY --from=frontend /app/frontend/dist /app/frontend/dist

ENV PATH="/app/backend/.venv/bin:$PATH"

# Datos persistentes (proyectos, simulaciones, reportes y auth.db):
# montar un volumen de Railway en /app/backend/uploads
# (Railway no permite la instrucción VOLUME en el Dockerfile).
RUN mkdir -p /app/backend/uploads /app/backend/logs

EXPOSE 5001

# 1 worker + threads: MiroFish guarda estado de tareas/simulaciones en memoria y usa SQLite local.
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-5001} --workers 1 --threads 8 --timeout 300 --graceful-timeout 30 --access-logfile - --error-logfile - 'app:create_app()'"]
