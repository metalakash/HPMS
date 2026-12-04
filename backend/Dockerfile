FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

# Copy application code (setuptools needs backend/ present to resolve packages)
COPY . .

# Install Python dependencies (the base image's pip has advisories of its own)
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -e .

# Create non-root user
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# && not ;  a failed migration fails the deploy, and the platform keeps the previous version running.
# The field registry catalog loads after the migrations; it touches only the registry tables.
CMD alembic upgrade head && python -m backend.scripts.seed_field_registry && uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}
