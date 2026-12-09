"""FastAPI routes for analytics and reporting endpoints.

Implements:
- GET /api/v1/analytics/portfolio — portfolio-level metrics
- GET /api/v1/analytics/portfolio/breakdown — exposure by pipeline status and province, largest exposures
- GET /api/v1/analytics/position — headline figures with status, coverage and definitions
- GET /api/v1/analytics/project/{id} — per-project analytics
"""

import logging
from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from decimal import Decimal

from backend.app.utils.provinces import province_name
from backend.app.database import get_db
from backend.app.models.project import Project
from backend.app.models.financial import LoanAccount
from backend.app.security.auth_middleware import CurrentUser, get_current_user
from backend.app.security.rls_service import RLSService
from backend.app.schemas.common import ApiResponse, ResponseMeta, AuditMetadata
from backend.app.models.project import PipelineStatus
from backend.app.services import portfolio_position
from backend.app.schemas.analytics import (
    ExposureGroup,
    PortfolioBreakdownResponse,
    PortfolioPositionResponse,
    PortfolioMetricsResponse,
    ProjectAnalyticsResponse,
    ProjectExposure,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


def _get_audit_metadata(user_id: str = "anonymous", action: str = "read") -> AuditMetadata:
    """Create audit metadata for response."""
    return AuditMetadata(
        user_id=user_id,
        action=action,
        timestamp=datetime.utcnow().isoformat(),
    )


def _get_response_meta() -> ResponseMeta:
    """Create response metadata."""
    return ResponseMeta(
        timestamp=datetime.utcnow().isoformat(),
        version="0.1.0",
    )


@router.get("/portfolio", response_model=ApiResponse[PortfolioMetricsResponse])
async def get_portfolio_metrics(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[PortfolioMetricsResponse]:
    """Get portfolio-level analytics.

    Returns aggregated metrics across all projects the user can view.
    Admins/auditors see all; makers see only their owned projects; guests see empty.
    """

    # Get authorized project IDs
    authorized_ids = await RLSService.get_authorized_project_ids(db, current_user)

    if not authorized_ids:
        # No authorized projects - return zeros
        return ApiResponse(
            data=PortfolioMetricsResponse(
                total_projects=0,
                active_projects=0,
                total_capacity_mw=Decimal("0"),
                average_interest_rate=None,
                total_sanctioned_amount=Decimal("0"),
                total_disbursed_amount=Decimal("0"),
                total_outstanding_principal=Decimal("0"),
            ),
            meta=_get_response_meta(),
            audit=_get_audit_metadata(user_id=current_user.username, action="read_portfolio_metrics"),
        )

    # Query authorized projects
    # The bank's own projects only: catalog records carry no exposure and would swamp the totals
    project_query = select(Project).where(Project.id.in_(authorized_ids), Project.is_bank_financed.is_(True))
    result = await db.execute(project_query)
    projects = result.scalars().all()

    total_projects = len(projects)
    active_projects = sum(
        1 for p in projects
        if p.pipeline_status in ("under_construction", "under_operation")
    )
    total_capacity_mw = sum((p.installed_capacity_mw or Decimal("0")) for p in projects)

    # Query loan account metrics for authorized projects
    loan_query = select(
        func.count(LoanAccount.id).label("count"),
        func.sum(LoanAccount.interest_rate_pct).label("total_rate"),
        func.sum(LoanAccount.sanctioned_amount).label("total_sanctioned"),
        func.sum(LoanAccount.disbursed_amount).label("total_disbursed"),
        func.sum(LoanAccount.outstanding_principal).label("total_outstanding"),
    ).where(LoanAccount.project_id.in_(authorized_ids))

    result = await db.execute(loan_query)
    row = result.one()

    loan_count = row.count or 0
    total_rate = row.total_rate or Decimal("0")
    avg_rate = (total_rate / loan_count) if loan_count > 0 else None

    metrics = PortfolioMetricsResponse(
        total_projects=total_projects,
        active_projects=active_projects,
        total_capacity_mw=total_capacity_mw,
        average_interest_rate=avg_rate,
        total_sanctioned_amount=row.total_sanctioned or Decimal("0"),
        total_disbursed_amount=row.total_disbursed or Decimal("0"),
        total_outstanding_principal=row.total_outstanding or Decimal("0"),
    )

    return ApiResponse(
        data=metrics,
        meta=_get_response_meta(),
        audit=_get_audit_metadata(user_id=current_user.username, action="read_portfolio_metrics"),
    )


TOP_EXPOSURES = 10
STATUS_ORDER = [s.value for s in PipelineStatus]


def _npr(value) -> Decimal:
    """Rupees to the paisa: the FX conversion leaves more places than an amount has."""
    return Decimal(value).quantize(Decimal("0.01"))


def _group(key: Optional[str], rows: list) -> ExposureGroup:
    return ExposureGroup(
        key=key,
        projects=len(rows),
        capacity_mw=sum((Decimal(r.capacity) for r in rows), Decimal("0")),
        sanctioned_amount=_npr(sum((r.sanctioned for r in rows), Decimal("0"))),
        disbursed_amount=_npr(sum((r.disbursed for r in rows), Decimal("0"))),
        outstanding_principal=_npr(sum((r.outstanding for r in rows), Decimal("0"))),
    )


@router.get("/portfolio/breakdown", response_model=ApiResponse[PortfolioBreakdownResponse])
async def get_portfolio_breakdown(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[PortfolioBreakdownResponse]:
    """The bank's portfolio split by pipeline status and by province, with the largest exposures.

    Covers the bank-financed projects the viewer may see (catalog records carry no exposure).
    Amounts are converted to NPR at each account's stored rate, so a foreign-currency facility
    adds up with the rest. A project with no loan account still counts, with zero exposure.
    """
    authorized_ids = await RLSService.get_authorized_project_ids(db, current_user)

    to_npr = func.coalesce(LoanAccount.fx_rate_to_npr, Decimal("1"))
    loans = (
        select(
            LoanAccount.project_id.label("project_id"),
            func.sum(LoanAccount.sanctioned_amount * to_npr).label("sanctioned"),
            func.sum(func.coalesce(LoanAccount.disbursed_amount, 0) * to_npr).label("disbursed"),
            func.sum(func.coalesce(LoanAccount.outstanding_principal, 0) * to_npr).label("outstanding"),
        )
        .group_by(LoanAccount.project_id)
        .subquery()
    )
    query = (
        select(
            Project.id,
            Project.project_code,
            Project.name_en,
            Project.name_np,
            Project.province,
            Project.pipeline_status,
            func.coalesce(Project.installed_capacity_mw, 0).label("capacity"),
            func.coalesce(loans.c.sanctioned, 0).label("sanctioned"),
            func.coalesce(loans.c.disbursed, 0).label("disbursed"),
            func.coalesce(loans.c.outstanding, 0).label("outstanding"),
        )
        .outerjoin(loans, loans.c.project_id == Project.id)
        .where(Project.id.in_(authorized_ids), Project.is_bank_financed.is_(True))
    )
    rows = (await db.execute(query)).all() if authorized_ids else []

    by_status = []
    for status in STATUS_ORDER + sorted({r.pipeline_status for r in rows} - set(STATUS_ORDER)):
        members = [r for r in rows if r.pipeline_status == status]
        if members:
            by_status.append(_group(status, members))

    # Numbered and named spellings of one province count together, under its name
    named = {r.id: province_name(r.province) for r in rows}
    provinces = sorted({p for p in named.values() if p})
    by_province = sorted(
        (_group(p, [r for r in rows if named[r.id] == p]) for p in provinces),
        key=lambda g: (-g.outstanding_principal, g.key),
    )
    unrecorded = [r for r in rows if not named[r.id]]
    if unrecorded:
        by_province.append(_group(None, unrecorded))

    largest = sorted((r for r in rows if r.outstanding > 0), key=lambda r: (-r.outstanding, r.project_code))
    top_exposures = [
        ProjectExposure(
            project_id=str(r.id),
            project_code=r.project_code,
            name_en=r.name_en,
            name_np=r.name_np,
            pipeline_status=r.pipeline_status,
            installed_capacity_mw=Decimal(r.capacity),
            sanctioned_amount=_npr(r.sanctioned),
            disbursed_amount=_npr(r.disbursed),
            outstanding_principal=_npr(r.outstanding),
        )
        for r in largest[:TOP_EXPOSURES]
    ]

    return ApiResponse(
        data=PortfolioBreakdownResponse(
            totals=_group(None, rows),
            by_status=by_status,
            by_province=by_province,
            top_exposures=top_exposures,
        ),
        meta=_get_response_meta(),
        audit=_get_audit_metadata(user_id=current_user.username, action="read_portfolio_breakdown"),
    )


@router.get("/position", response_model=ApiResponse[PortfolioPositionResponse])
async def get_portfolio_position(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[PortfolioPositionResponse]:
    """The portfolio's position in five headline figures: exposure, non-performing loans, covenant
    breaches, construction delay and concentration.

    Each figure has a red/amber/green status from the bank's thresholds (Settings), how many projects
    and how much exposure it covers, and its definition. Scoped to the bank-financed projects the
    viewer may see.
    """
    authorized_ids = await RLSService.get_authorized_project_ids(db, current_user)
    data = await portfolio_position.load(db, authorized_ids or [])
    return ApiResponse(
        data=PortfolioPositionResponse(**data),
        meta=_get_response_meta(),
        audit=_get_audit_metadata(user_id=current_user.username, action="read_portfolio_position"),
    )


@router.get("/project/{project_id}", response_model=ApiResponse[ProjectAnalyticsResponse])
async def get_project_analytics(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[ProjectAnalyticsResponse]:
    """Get per-project analytics with financial metrics.

    Returns detailed metrics for a single project if the user has view access.
    404 if not found or not authorized (RLS).
    """

    # Parse UUID; malformed IDs are 404
    try:
        pid = UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

    # Load project
    result = await db.execute(select(Project).where(Project.id == pid))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

    # Check RLS
    if not await RLSService.can_view_project(db, current_user, pid):
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

    # Get loan account metrics for this project
    loan_query = select(
        func.count(LoanAccount.id).label("count"),
        func.sum(LoanAccount.sanctioned_amount).label("total_sanctioned"),
        func.sum(LoanAccount.disbursed_amount).label("total_disbursed"),
        func.sum(LoanAccount.outstanding_principal).label("total_outstanding"),
    ).where(LoanAccount.project_id == pid)

    result = await db.execute(loan_query)
    row = result.one()

    analytics = ProjectAnalyticsResponse(
        project_id=str(project.id),
        project_code=project.project_code,
        name_en=project.name_en,
        name_np=project.name_np,
        installed_capacity_mw=project.installed_capacity_mw or Decimal("0"),
        pipeline_status=project.pipeline_status,
        project_stage=project.project_stage,
        province=province_name(project.province),
        total_sanctioned_amount=row.total_sanctioned or Decimal("0"),
        total_disbursed_amount=row.total_disbursed or Decimal("0"),
        total_outstanding_principal=row.total_outstanding or Decimal("0"),
        loan_account_count=row.count or 0,
        created_at=project.created_at.isoformat() if project.created_at else None,
        updated_at=project.updated_at.isoformat() if project.updated_at else None,
    )

    return ApiResponse(
        data=analytics,
        meta=_get_response_meta(),
        audit=_get_audit_metadata(user_id=current_user.username, action="read_project_analytics"),
    )
