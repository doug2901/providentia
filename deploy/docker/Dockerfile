# Multi-target Dockerfile para o Providentia (12-Factor / K8s-ready)
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN groupadd --gid 10001 appgroup \
    && useradd --uid 10001 --gid appgroup --shell /usr/sbin/nologin --create-home appuser

COPY pyproject.toml ./
COPY src ./src

# --- API (FastAPI) ---
FROM base AS api
RUN pip install --no-cache-dir ".[api]" \
    && chown -R appuser:appgroup /app
USER appuser
EXPOSE 8000
CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]

# --- UI (Streamlit) ---
FROM base AS ui
RUN pip install --no-cache-dir ".[ui]" \
    && chown -R appuser:appgroup /app
USER appuser
EXPOSE 8501
CMD ["streamlit", "run", "src/ui/app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true", "--browser.gatherUsageStats=false"]

# --- ETL (Job / CronJob) ---
FROM base AS etl
RUN pip install --no-cache-dir ".[etl]" \
    && chown -R appuser:appgroup /app
USER appuser
ENTRYPOINT ["python", "-m", "src.etl.runner"]
CMD ["--job", "health"]

# --- Dev / Tests (container de QA sem instalar nada no host) ---
FROM base AS dev
RUN pip install --no-cache-dir ".[api,ui,etl,dev]" \
    && chown -R appuser:appgroup /app
USER appuser
CMD ["pytest"]
