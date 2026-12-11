FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install uv, then install the project and its pinned runtime dependencies.
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /uvx /bin/
COPY pyproject.toml README.md LICENSE.md ./
COPY job_classifier ./job_classifier
COPY job_ingestor ./job_ingestor
COPY job_agent ./job_agent
COPY linkedin_job_filter ./linkedin_job_filter
COPY manage.py ./

RUN uv pip install --system . \
    && useradd --create-home --uid 10001 appuser \
    && mkdir -p /data \
    && chown -R appuser:appuser /app /data

USER appuser

EXPOSE 8000

CMD ["gunicorn", "linkedin_job_filter.wsgi:application", "--bind=0.0.0.0:8000", "--workers=2", "--timeout=120"]
