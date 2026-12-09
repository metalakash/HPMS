"""FastAPI application factory and entry point."""
from fastapi import FastAPI, Depends, HTTPException, status, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from slowapi import Limiter
from slowapi.util import get_remote_address
import asyncio
import logging
import os
from typing import Optional
from datetime import datetime

from sqlalchemy import text

from .config import settings
from .database import get_db, engine, close_db
from .middleware.security import IPAllowlistMiddleware, RedactTokenInLogs, apply_security_headers, parse_networks

logger = logging.getLogger(__name__)
for _server_logger in ("uvicorn.error", "uvicorn.access"):
    logging.getLogger(_server_logger).addFilter(RedactTokenInLogs())

# Rate limiter
limiter = Limiter(key_func=get_remote_address)

# Language detection middleware (Phase 4 Task 5)
from backend.app.i18n.middleware import LanguageDetectionMiddleware

from backend.app.security import startup_checks

# Production refuses default or weak signing keys (security/startup_checks.py)
startup_checks.enforce(settings)

app = FastAPI(
    title="SBL HPMS",
    description="Hydropower Project Management Solution",
    version="0.1.0",
    # The interactive docs map every endpoint; off in production (API_DOCS_ENABLED)
    docs_url="/docs" if settings.API_DOCS_ENABLED else None,
    redoc_url="/redoc" if settings.API_DOCS_ENABLED else None,
    openapi_url="/openapi.json" if settings.API_DOCS_ENABLED else None,
)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    """An unexpected failure: log it in full, tell the caller only a reference to quote (no internal detail)."""
    from fastapi.responses import JSONResponse
    import uuid as _uuid

    reference = _uuid.uuid4().hex[:12]
    logger.exception("Unhandled error %s on %s %s", reference, request.method, request.url.path)
    return JSONResponse(status_code=500, content={
        "detail": f"Something went wrong on our side. If it continues, quote reference {reference}."})

# Middleware - Security headers (CSP, nosniff, no-store on API responses, ...)
@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    apply_security_headers(response.headers, request.url.path)
    return response


# Middleware - Field-level read rights (RFP FUNC A.1): confidential fields are null for roles without read rights
@app.middleware("http")
async def withhold_confidential_fields(request: Request, call_next):
    from fastapi.responses import Response as PlainResponse
    from backend.app.security.auth_middleware import TokenManager
    from backend.app.security.read_policy import EXEMPT_PATHS, redact_body, withheld_for

    response = await call_next(request)
    if request.url.path.startswith(EXEMPT_PATHS):
        return response
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer ") or "application/json" not in response.headers.get("content-type", ""):
        return response
    payload = TokenManager.verify_token(auth.split(" ", 1)[1].strip())
    hidden = withheld_for(payload.get("roles", [])) if payload else frozenset()
    if not hidden:
        return response
    body = b"".join([chunk async for chunk in response.body_iterator])
    body, found = redact_body(body, hidden)
    headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
    if found:
        headers["X-Fields-Withheld"] = ",".join(sorted(found))
    return PlainResponse(content=body, status_code=response.status_code, headers=headers,
                         media_type=response.media_type)


# Middleware - Audit read/export operations
@app.middleware("http")
async def audit_read_operations(request: Request, call_next):
    """Log read/export operations to audit_log_reads table."""
    response = await call_next(request)

    # Capture export/view endpoints for audit logging (Phase 2 implementation)
    if request.method == "GET" and ("export" in request.url.path or "download" in request.url.path):
        user_id = request.headers.get("X-User-ID", "anonymous")
        export_format = request.query_params.get("format", "JSON")
        # TODO: Log to AuditLogRead table with entity_type, entity_id, export_format, record_count

    return response

# Language detection middleware (Phase 4 Task 5)
app.add_middleware(LanguageDetectionMiddleware)

# CORS - Internal intranet only (to be configured per SBL infra)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost",
        "http://localhost:3000",  # React old dev server
        "http://localhost:5173",  # Vite dev server (Phase 6 frontend)
        "http://127.0.0.1:5173",
        "http://localhost:8080",  # Alternative dev port
        "https://hpms-web.vercel.app",  # Vercel-hosted frontend
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Read by the web app: which fields were withheld for the user's role, and a download's checksum
    expose_headers=["X-Fields-Withheld", "X-Content-SHA256"],
)

# Trusted hosts
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[
        "localhost",
        "127.0.0.1",
        "hpms.sbl.local",
        "hpms-api.onrender.com",  # Render-hosted backend
        "*.onrender.com",  # TEMP DEMO: Render-hosted backend
        *[h.strip() for h in os.getenv("EXTRA_ALLOWED_HOSTS", "").split(",") if h.strip()],
    ],  # DEV ONLY
)

# IP allow-list for admin / service consoles (no-op while ADMIN_IP_ALLOWLIST is empty).
# Added last so it is the outermost middleware and rejects before anything else runs.
app.add_middleware(
    IPAllowlistMiddleware,
    networks=parse_networks(settings.ADMIN_IP_ALLOWLIST),
    protected_prefixes=[p.strip() for p in settings.ADMIN_PROTECTED_PREFIXES.split(",") if p.strip()],
    trusted_proxy_hops=settings.TRUSTED_PROXY_HOPS,
)

# Rate limiting
app.state.limiter = limiter

# Background tasks (alert scan, scheduled reports, loan sync) started in startup_event
alert_task = None
report_task = None
sync_task = None

# Register API routes
from backend.app.api.routes_auth import router as auth_router
from backend.app.api.routes_projects import router as projects_router
from backend.app.api.routes_loans import router as loans_router
from backend.app.api.routes_reports import router as reports_router
from backend.app.api.routes_mfa import router as mfa_router
from backend.app.api.routes_graphql import router as graphql_router
from backend.app.api.routes_ws import router as ws_router
from backend.app.api.routes_i18n import router as i18n_router
from backend.app.api.routes_compliance import router as compliance_router
from backend.app.api.routes_covenants import router as covenants_router
from backend.app.api.routes_portfolio import router as portfolio_router
from backend.app.api.routes_analytics import router as analytics_router
from backend.app.api.routes_admin import router as admin_router
from backend.app.api.routes_risk import router as risk_router
from backend.app.api.routes_documents import router as documents_router
import backend.app.security.db_row_security  # noqa: F401  (registers the per-transaction listener)
from backend.app.api.routes_project_plans import router as project_plans_router
from backend.app.api.routes_cbs_sync import router as cbs_router
from backend.app.api.routes_report_builder import router as report_builder_router
from backend.app.api.routes_report_schedules import router as report_schedules_router
from backend.app.api.routes_regulatory import router as regulatory_router
from backend.app.api.routes_audit_admin import router as audit_admin_router
from backend.app.api.routes_mutations import router as mutations_router
from backend.app.api.routes_field_schema import projects_router as profile_router, router as field_schema_router
from backend.app.api.routes_sources import router as sources_router

# Auth routes (no auth required)
app.include_router(auth_router)

# Protected routes (require JWT token)
app.include_router(projects_router)
app.include_router(loans_router)
app.include_router(reports_router)
app.include_router(mfa_router)
app.include_router(graphql_router)
app.include_router(ws_router)
app.include_router(i18n_router)
app.include_router(compliance_router)
app.include_router(covenants_router)
app.include_router(portfolio_router)
app.include_router(analytics_router)
app.include_router(cbs_router)
app.include_router(report_builder_router)
app.include_router(report_schedules_router)
app.include_router(regulatory_router)
app.include_router(audit_admin_router)
app.include_router(mutations_router)
app.include_router(field_schema_router)
app.include_router(profile_router)
app.include_router(sources_router)

# Admin routes (require ADMIN role)
app.include_router(admin_router)
app.include_router(risk_router)
app.include_router(documents_router)
app.include_router(project_plans_router)

# Health check. Also under /api/v1, the only prefix the hosted frontend proxies, so the sign-in page can wake a
# sleeping free-plan server while someone types their password.
@app.get("/health", tags=["monitoring"])
@app.get("/api/v1/health", tags=["monitoring"], include_in_schema=False)
async def health_check():
    """System health check endpoint."""
    return {
        "status": "healthy",
        "version": "0.1.0",
        "debug": settings.DEBUG,
    }

# Ready check (includes DB)
@app.get("/ready", tags=["monitoring"])
async def ready_check(db=Depends(get_db)):
    """Readiness check: the database answers and its schema is the one this build expects.

    ``schema_revision`` is what the database is migrated to and ``expected_revision`` is the
    newest migration in this build; when they differ the status is "schema_behind", because
    endpoints that use newer tables will fail.
    """
    try:
        await db.execute(text("SELECT 1"))
    except Exception as e:
        logger.error(f"Readiness check failed: {e}")
        raise HTTPException(status_code=503, detail="Database unavailable")

    expected = _expected_revision()
    try:
        current = (await db.execute(text("SELECT version_num FROM alembic_version"))).scalar()
    except Exception:
        await db.rollback()
        current = None  # a database that was never migrated has no alembic_version table
    matches = expected is None or current == expected
    return {"status": "ready" if matches else "schema_behind",
            "schema_revision": current, "expected_revision": expected}


def _expected_revision() -> Optional[str]:
    """The head of the migrations shipped with this build; None if they are not on disk."""
    global _head_revision
    if _head_revision is None:
        try:
            from pathlib import Path
            from alembic.config import Config
            from alembic.script import ScriptDirectory
            root = Path(__file__).resolve().parents[2]
            config = Config(str(root / "alembic.ini"))
            config.set_main_option("script_location", str(root / "alembic"))
            _head_revision = ScriptDirectory.from_config(config).get_current_head() or ""
        except Exception as e:
            logger.warning(f"Could not read the migration head: {e}")
            _head_revision = ""
    return _head_revision or None


_head_revision: Optional[str] = None

# Startup/shutdown events
@app.on_event("startup")
async def startup_event():
    """Initialize on startup."""
    logger.info("SBL HPMS Starting up")
    # Schema is owned by Alembic (`alembic upgrade head`); never create_all here,
    # which would bypass migrations and turn database views into tables.
    # A DB outage should not stop the process: /ready reports it and requests fail with 503.
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        logger.info("Database reachable")
    except Exception as e:
        logger.error(f"Database not reachable at startup: {e}")

    # Daily alert scan (expiry/slippage alerts, automatic risks, email digest)
    try:
        import asyncio
        from backend.app.database import async_session_maker
        from backend.app.services.alert_daemon import daily_loop
        from backend.app.services.email_service import get_email_service
        global alert_task
        alert_task = asyncio.create_task(daily_loop(async_session_maker, get_email_service()))
        logger.info("Daily alert scan scheduled")

        from backend.app.services.report_daemon import report_loop
        global report_task
        report_task = asyncio.create_task(report_loop(async_session_maker, get_email_service()))
        logger.info("Scheduled report delivery started")
    except Exception as e:
        logger.error(f"Failed to schedule daily alert scan: {e}", exc_info=True)

    # Scheduled loan exposure sync (Phase 8.3.1): asyncio task, no external scheduler
    try:
        from backend.app.database import async_session_maker
        from backend.app.services.background_sync_executor import sync_loop
        from backend.app.services.email_service import get_email_service
        global sync_task
        sync_task = asyncio.create_task(sync_loop(async_session_maker, get_email_service()))
        logger.info("Loan exposure sync scheduler started")
    except Exception as e:
        logger.error(f"Failed to start loan sync scheduler: {e}", exc_info=True)

@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    logger.info("SBL HPMS Shutting down")
    if alert_task:
        alert_task.cancel()
    if report_task:
        report_task.cancel()
    if sync_task:
        sync_task.cancel()

    await close_db()

# API Routes (Phase 2):
# - /api/v1/projects (GET list, GET detail, POST create, PATCH update)
# - /api/v1/projects/{id}/loan-accounts (GET linked accounts)
# - /api/v1/loan-accounts (GET list, GET detail, POST sync trigger)
# - /api/v1/approvals (Phase 2.5)
# - /api/v1/audit-logs (Phase 2.5)
# - /api/v1/documents (Phase 2.5)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app.main:app", host="0.0.0.0", port=8000, reload=True)
