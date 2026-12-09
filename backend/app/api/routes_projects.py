"""FastAPI routes for project management endpoints.

Implements:
- GET /api/v1/projects — list with filters
- GET /api/v1/projects/{id} — detail with COD history
- POST /api/v1/projects — create new
- PATCH /api/v1/projects/{id} — update
- GET /api/v1/projects/{id}/loan-accounts — linked accounts
"""

import logging
from datetime import datetime, date
from typing import Optional
from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, Query, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, true as sa_true

from backend.app.utils.provinces import matches as province_matches, province_name
from backend.app.database import get_db
from backend.app.models.project import (
    Project, RCODEvent, PipelineStatus, ProjectStage, HydrologyRecord, WaterLicense,
)
from backend.app.models.auth import ProjectOwner, UserRole
from backend.app.services import clock
from backend.app.services.mutation_service import MutationService
from backend.app.security.auth_middleware import CurrentUser, get_current_user
from backend.app.security.rls_service import RLSService
from backend.app.models.financial import LoanAccount, LoanAccountRateHistory, DisbursementTranche, Repayment
from backend.app.schemas.common import ApiResponse, ResponseMeta, AuditMetadata
from backend.app.schemas.project import (
    ProjectCreateRequest,
    ProjectListRequest,
    ProjectListResponse,
    ProjectDetailResponse,
    ProjectUpdateRequest,
    CatalogProjectResponse,
    OriginateProjectRequest,
    CODHistoryEntry,
)
from backend.app.schemas.loan import (
    LoanAccountDetailResponse,
    LoanAccountListResponse,
    DisbursementTrancheItem,
    RepaymentItem,
    ProjectDisbursementsResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/projects", tags=["projects"])

# Lifecycle fields: a direct edit would let one person move a project without a checker
APPROVAL_ONLY_PROJECT_FIELDS = frozenset({"project_stage", "pipeline_status", "drop_reason", "is_bank_financed"})


def _get_audit_metadata(user_id: str = "anonymous", action: str = "read") -> AuditMetadata:
    """Create audit metadata for response."""
    return AuditMetadata(
        user_id=user_id,
        action=action,
        timestamp=datetime.utcnow().isoformat(),
    )


def _parse_project_id(project_id: str) -> uuid.UUID:
    """Parse a path UUID; malformed ids are reported as not found."""
    try:
        return uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")


async def _get_visible_project(db: AsyncSession, user: CurrentUser, project_id: str) -> Project:
    """Load a project the user may see. Invisible projects are 404, not 403, so ids don't leak."""
    pid = _parse_project_id(project_id)
    result = await db.execute(select(Project).where(Project.id == pid))
    project = result.scalar_one_or_none()
    if not project or not await RLSService.can_view_project(db, user, pid):
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    return project


async def _audit_project(db, http_request: Request, user: CurrentUser, project_id, action: str, reason: str,
                         pre_state, post_state) -> None:
    """Append a hash-chained audit row in the same transaction as the change (RFP E.1)."""
    from backend.app.config import settings
    from backend.app.middleware.security import client_ip
    from backend.app.services.audit_chain import append_audit_log

    await append_audit_log(
        db, user_id=user.id or user.username, user_role=user.roles[0].value if user.roles else None,
        entity_type="PROJECT", entity_id=project_id, action=action, reason=reason, pre_state=pre_state,
        post_state=post_state, source_ip=client_ip(http_request.scope, settings.TRUSTED_PROXY_HOPS))


def _validate_status_fields(project_stage: Optional[str], pipeline_status: Optional[str]) -> None:
    valid_stages = {s.value for s in ProjectStage}
    valid_statuses = {s.value for s in PipelineStatus}
    if project_stage is not None and project_stage not in valid_stages:
        raise HTTPException(status_code=422, detail=f"Invalid project_stage. Allowed: {sorted(valid_stages)}")
    if pipeline_status is not None and pipeline_status not in valid_statuses:
        raise HTTPException(status_code=422, detail=f"Invalid pipeline_status. Allowed: {sorted(valid_statuses)}")


def _get_response_meta(page: Optional[int] = None, page_size: Optional[int] = None, total_count: Optional[int] = None) -> ResponseMeta:
    """Create response metadata."""
    return ResponseMeta(
        timestamp=datetime.utcnow().isoformat(),
        version="0.1.0",
        page=page,
        page_size=page_size,
        total_count=total_count,
    )


@router.get("", response_model=ApiResponse[list[ProjectListResponse]])
async def list_projects(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
    status: Optional[str] = Query(None, description="Filter by pipeline_status"),
    stage: Optional[str] = Query(None, description="Filter by project_stage"),
    province: Optional[str] = Query(None, description="Filter by province"),
    scope: str = Query("portfolio", pattern="^(portfolio|all)$",
                       description="portfolio: the bank's exposure and pipeline (default); all: also catalog records"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> ApiResponse[list[ProjectListResponse]]:
    """List projects with filtering and pagination.

    By default only the bank's own projects (``is_bank_financed``) are listed; the rest of the
    national catalog is searched through GET /projects/catalog.

    Query parameters:
    - status: proposal_under_pipeline, under_review, approved, dropped, etc.
    - stage: feasibility, construction, operation
    - province: province name
    - scope: portfolio (default) or all
    """

    # Build query
    query = select(Project)
    count_query = select(func.count()).select_from(Project)
    if scope == "portfolio":
        query = query.where(Project.is_bank_financed.is_(True))
        count_query = count_query.where(Project.is_bank_financed.is_(True))

    if status:
        query = query.where(Project.pipeline_status == status)
    if stage:
        query = query.where(Project.project_stage == stage)
    if province:
        query = query.where(province_matches(Project.province, province))

    # Get total count
    if status:
        count_query = count_query.where(Project.pipeline_status == status)
    if stage:
        count_query = count_query.where(Project.project_stage == stage)
    if province:
        count_query = count_query.where(province_matches(Project.province, province))

    # Row-level security: the page and the total see the same rows
    query = await RLSService.scope_query(db, current_user, query)
    count_query = await RLSService.scope_query(db, current_user, count_query)

    total_count = await db.execute(count_query)
    total_count = total_count.scalar() or 0

    # Pagination
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size).order_by(Project.created_at.desc())

    # Execute
    result = await db.execute(query)
    projects = result.scalars().all()

    # Convert to response
    items = [
        ProjectListResponse(
            id=str(p.id),
            project_code=p.project_code,
            name_en=p.name_en,
            name_np=p.name_np,
            province=province_name(p.province),
            installed_capacity_mw=p.installed_capacity_mw,
            project_stage=p.project_stage,
            pipeline_status=p.pipeline_status,
            is_bank_financed=p.is_bank_financed,
            latest_cod_ad=p.actual_cod_ad or p.forecast_cod_ad or p.current_approved_cod_ad,
            latest_cod_bs=p.actual_cod_bs or p.forecast_cod_bs or p.current_approved_cod_bs,
            created_at=p.created_at.isoformat() if p.created_at else None,
            created_by=p.created_by or "SYSTEM",
        )
        for p in projects
    ]

    return ApiResponse(
        data=items,
        meta=_get_response_meta(page=page, page_size=page_size, total_count=total_count),
        audit=_get_audit_metadata(user_id=current_user.username, action="list_projects"),
    )


# ============================================================================
# National catalog and origination
# ============================================================================

CATALOG_ROLES = [UserRole.MAKER, UserRole.APPROVER, UserRole.ADMIN, UserRole.AUDITOR]
PIPELINE_ENTRY_STATUS = PipelineStatus.PROPOSAL_UNDER_PIPELINE.value
OPEN_APPROVAL_STATES = ("submitted", "under_recommendation", "recommended")


def _like_pattern(text: str) -> str:
    """A contains-pattern for ILIKE (escape character is the backslash)."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@router.get("/catalog", response_model=ApiResponse[list[CatalogProjectResponse]])
async def search_catalog(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
    q: Optional[str] = Query(None, max_length=100, description="Name, code, district or licence number"),
    province: Optional[str] = Query(None),
    stage: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> ApiResponse[list[CatalogProjectResponse]]:
    """Search the national hydro directory: verified projects the bank does not (yet) finance.

    The catalog is reference data, so it is not subject to row-level ownership; any bank role
    except guest may search it. Only a maker or admin can originate a loan from a record.
    """
    if not current_user.has_any_role(CATALOG_ROLES):
        raise HTTPException(status_code=403, detail="The national catalog is not available to this role")

    latest_licence = (
        select(WaterLicense.license_number, WaterLicense.status)
        .where(WaterLicense.project_id == Project.id)
        .order_by(WaterLicense.validity_to_ad.desc().nullslast(), WaterLicense.created_at.desc())
        .limit(1).subquery().lateral()
    )
    river_basin = (
        select(HydrologyRecord.river_basin).where(HydrologyRecord.project_id == Project.id)
        .order_by(HydrologyRecord.created_at.desc()).limit(1).scalar_subquery()
    )

    conditions = [Project.is_bank_financed.is_(False)]
    if province:
        conditions.append(province_matches(Project.province, province))
    if stage:
        conditions.append(Project.project_stage == stage)
    if q and q.strip():
        pattern = _like_pattern(q.strip())
        has_licence = select(WaterLicense.id).where(
            WaterLicense.project_id == Project.id, WaterLicense.license_number.ilike(pattern, escape="\\")).exists()
        conditions.append(or_(
            Project.name_en.ilike(pattern, escape="\\"), Project.project_code.ilike(pattern, escape="\\"),
            Project.district.ilike(pattern, escape="\\"), has_licence,
        ))

    total = (await db.execute(select(func.count()).select_from(Project).where(*conditions))).scalar() or 0
    rows = (await db.execute(
        select(Project, river_basin, latest_licence.c.license_number, latest_licence.c.status)
        .outerjoin(latest_licence, sa_true())
        .where(*conditions)
        .order_by(Project.installed_capacity_mw.desc(), Project.name_en)
        .offset((page - 1) * page_size).limit(page_size)
    )).all()

    items = [
        CatalogProjectResponse(
            id=str(p.id), project_code=p.project_code, name_en=p.name_en, name_np=p.name_np,
            province=province_name(p.province), district=p.district, local_level=p.local_level,
            installed_capacity_mw=p.installed_capacity_mw, project_stage=p.project_stage,
            pipeline_status=p.pipeline_status, river_basin=basin, license_number=number, license_status=lic_status,
        )
        for p, basin, number, lic_status in rows
    ]
    return ApiResponse(
        data=items,
        meta=_get_response_meta(page=page, page_size=page_size, total_count=total),
        audit=_get_audit_metadata(user_id=current_user.username, action="search_catalog"),
    )


@router.post("/{project_id}/originate", response_model=ApiResponse[dict], status_code=status.HTTP_202_ACCEPTED)
async def originate_project(
    project_id: str,
    req: OriginateProjectRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[dict]:
    """Propose a catalog project for the bank's pipeline.

    Submits a maker-checker change request that marks the project bank-financed and sets it to
    ``proposal_under_pipeline``. Nothing changes until a checker approves it; then the project
    appears in the bank's portfolio. The maker becomes the project's direct owner, so they can
    follow it, exactly as when they create a project.
    """
    if not await RLSService.can_create_project(current_user):
        raise HTTPException(status_code=403, detail="Maker or admin role required")

    project = (await db.execute(
        select(Project).where(Project.id == _parse_project_id(project_id)))).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    if project.is_bank_financed:
        raise HTTPException(status_code=409, detail="This project is already in the bank's portfolio")

    from backend.app.models.governance import ApprovalRequest
    pending = (await db.execute(
        select(func.count()).select_from(ApprovalRequest).where(
            ApprovalRequest.entity_type == "PROJECT", ApprovalRequest.entity_id == str(project.id),
            ApprovalRequest.current_state.in_(OPEN_APPROVAL_STATES),
        ))).scalar() or 0
    if pending:
        raise HTTPException(status_code=409, detail="A request for this project is already awaiting a decision")

    owned = (await db.execute(select(func.count()).select_from(ProjectOwner).where(
        ProjectOwner.user_id == current_user.uuid, ProjectOwner.project_id == project.id))).scalar() or 0
    if not owned:
        await RLSService.assign_project_ownership(db, current_user.uuid, project.id, "direct")

    from backend.app.config import settings
    from backend.app.middleware.security import client_ip
    try:
        result = await MutationService.submit_mutation(  # commits the ownership with the request
            db=db, current_user=current_user, entity_type="PROJECT", entity_id=str(project.id), action="UPDATE",
            changes={"is_bank_financed": True, "pipeline_status": PIPELINE_ENTRY_STATUS},
            justification=req.justification,
            source_ip=client_ip(http_request.scope, settings.TRUSTED_PROXY_HOPS),
        )
    except PermissionError as e:
        await db.rollback()
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        await db.rollback()
        raise HTTPException(status_code=400, detail=str(e))

    return ApiResponse(
        data=result,
        meta=_get_response_meta(),
        audit=_get_audit_metadata(user_id=current_user.username, action="originate_project"),
    )


@router.get("/{project_id}", response_model=ApiResponse[ProjectDetailResponse])
async def get_project(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[ProjectDetailResponse]:
    """Get detailed project view with COD history and linked entities.

    Path parameters:
    - project_id: Project UUID
    """

    project = await _get_visible_project(db, current_user, project_id)
    project_id = project.id

    # Build COD history
    cod_history = [
        CODHistoryEntry(
            cod_type="original_cod",
            date_ad=project.original_cod_ad,
            date_bs=project.original_cod_bs,
            version=1,
            source="MANUAL_ENTRY",
        ),
        CODHistoryEntry(
            cod_type="current_approved_cod",
            date_ad=project.current_approved_cod_ad,
            date_bs=project.current_approved_cod_bs,
            version=1,
            source="MANUAL_ENTRY",
        ),
        CODHistoryEntry(
            cod_type="forecast_cod",
            date_ad=project.forecast_cod_ad,
            date_bs=project.forecast_cod_bs,
            version=1,
            source="CALCULATED",
        ),
        CODHistoryEntry(
            cod_type="actual_cod",
            date_ad=project.actual_cod_ad,
            date_bs=project.actual_cod_bs,
            version=1,
            source="DOCUMENT_VERIFIED",
        ),
    ]

    # Count related entities
    loan_count_query = select(func.count()).select_from(LoanAccount).where(LoanAccount.project_id == project_id)
    loan_count = await db.execute(loan_count_query)
    loan_count = loan_count.scalar() or 0

    doc_count_query = select(func.count()).select_from(Document).where(Document.project_id == project_id)
    doc_count = await db.execute(doc_count_query)
    doc_count = doc_count.scalar() or 0

    response = ProjectDetailResponse(
        id=str(project.id),
        project_code=project.project_code,
        name_en=project.name_en,
        name_np=project.name_np,
        location={
            "province": project.province,
            "district": project.district,
            "local_level": project.local_level,
        },
        installed_capacity_mw=project.installed_capacity_mw,
        project_stage=project.project_stage,
        pipeline_status=project.pipeline_status,
        is_bank_financed=project.is_bank_financed,
        drop_reason=project.drop_reason,
        cod_history=[h for h in cod_history if h.date_ad],  # Filter out nulls
        created_at=project.created_at.isoformat() if project.created_at else None,
        updated_at=project.updated_at.isoformat() if project.updated_at else None,
        created_by=project.created_by or "SYSTEM",
        updated_by=project.updated_by or "SYSTEM",
        loan_accounts_count=loan_count,
        documents_count=doc_count,
    )

    return ApiResponse(
        data=response,
        meta=_get_response_meta(),
        audit=_get_audit_metadata(user_id=current_user.username, action="get_project"),
    )


@router.post("", response_model=ApiResponse[ProjectDetailResponse], status_code=status.HTTP_201_CREATED)
async def create_project(
    req: ProjectCreateRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[ProjectDetailResponse]:
    """Create new project.

    Request body:
    - project_code: unique identifier
    - name_en: English name
    - name_np: Nepali name
    - installed_capacity_mw: MW capacity
    - project_stage: feasibility, construction, operation
    - pipeline_status: proposal_under_pipeline, under_review, approved, etc.

    Requires maker or admin. The creator becomes the project's direct owner.
    """

    if not await RLSService.can_create_project(current_user):
        raise HTTPException(status_code=403, detail="Maker or admin role required")
    _validate_status_fields(req.project_stage, req.pipeline_status)

    user_id = current_user.username
    project = Project(
        id=uuid.uuid4(),
        project_code=req.project_code,
        name_en=req.name_en,
        name_np=req.name_np,
        province=req.province,
        district=req.district,
        local_level=req.local_level,
        installed_capacity_mw=req.installed_capacity_mw,
        project_stage=req.project_stage,
        pipeline_status=req.pipeline_status,
        is_bank_financed=True,  # entered by the bank, so it is the bank's proposal
        created_by=user_id,
        updated_by=user_id,
    )

    db.add(project)

    try:
        await db.flush()
        await RLSService.assign_project_ownership(db, current_user.uuid, project.id, "direct")
        await _audit_project(db, http_request, current_user, project.id, "create", "Project created",
                             pre_state=None, post_state=req.model_dump(mode="json"))
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail=f"Project code {req.project_code} already exists")
    await db.refresh(project)

    # Return created project
    response = ProjectDetailResponse(
        id=str(project.id),
        project_code=project.project_code,
        name_en=project.name_en,
        name_np=project.name_np,
        location={
            "province": project.province,
            "district": project.district,
            "local_level": project.local_level,
        },
        installed_capacity_mw=project.installed_capacity_mw,
        project_stage=project.project_stage,
        pipeline_status=project.pipeline_status,
        is_bank_financed=True,
        drop_reason=None,
        cod_history=[],
        created_at=project.created_at.isoformat() if project.created_at else None,
        updated_at=project.updated_at.isoformat() if project.updated_at else None,
        created_by=project.created_by,
        updated_by=project.updated_by,
        loan_accounts_count=0,
        documents_count=0,
    )

    logger.info(f"Created project {project.project_code} by {user_id}")

    return ApiResponse(
        data=response,
        meta=_get_response_meta(),
        audit=_get_audit_metadata(user_id=user_id, action="create_project"),
    )


@router.get("/{project_id}/loan-accounts", response_model=ApiResponse[list[LoanAccountListResponse]])
async def get_project_loan_accounts(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[list[LoanAccountListResponse]]:
    """Get all loan accounts linked to a project.

    Path parameters:
    - project_id: Project UUID
    """

    p = await _get_visible_project(db, current_user, project_id)

    # Get loan accounts
    query = (
        select(LoanAccount)
        .where(LoanAccount.project_id == p.id)
        .order_by(LoanAccount.created_at.desc())
    )
    result = await db.execute(query)
    accounts = result.scalars().all()

    # Convert
    items = [
        LoanAccountListResponse(
            id=str(a.id),
            project_code=p.project_code,  # From project relation
            finacle_account_id="***MASKED***",  # Never expose account ID
            facility_type=a.facility_type,
            sanctioned_amount=a.sanctioned_amount,
            disbursed_amount=a.disbursed_amount,
            outstanding_principal=a.outstanding_principal,
            current_rate_pct=a.interest_rate_pct,
            maturity_ad=a.maturity_ad,
            sync_status=a.sync_status,
            last_synced_at=a.last_synced_at,
            created_at=a.created_at.isoformat() if a.created_at else None,
        )
        for a in accounts
    ]

    return ApiResponse(
        data=items,
        meta=_get_response_meta(),
        audit=_get_audit_metadata(user_id=current_user.username, action="list_loan_accounts"),
    )


@router.get("/{project_id}/disbursements", response_model=ApiResponse[ProjectDisbursementsResponse])
async def get_project_disbursements(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[ProjectDisbursementsResponse]:
    """Get disbursement tranches and repayment schedule for all of a project's loan accounts.

    Path parameters:
    - project_id: Project UUID
    """

    p = await _get_visible_project(db, current_user, project_id)

    loan_query = select(LoanAccount).where(LoanAccount.project_id == p.id)
    loan_result = await db.execute(loan_query)
    loans = {loan.id: loan for loan in loan_result.scalars().all()}

    tranches: list[DisbursementTrancheItem] = []
    repayments: list[RepaymentItem] = []

    if loans:
        tranche_query = (
            select(DisbursementTranche)
            .where(DisbursementTranche.loan_account_id.in_(loans.keys()))
            .order_by(DisbursementTranche.planned_date_ad)
        )
        tranche_result = await db.execute(tranche_query)
        tranches = [
            DisbursementTrancheItem(
                id=str(t.id),
                loan_account_id=str(t.loan_account_id),
                facility_type=loans[t.loan_account_id].facility_type,
                tranche_no=t.tranche_no,
                planned_amount=t.planned_amount,
                actual_amount=t.actual_amount,
                planned_date_ad=t.planned_date_ad,
                actual_date_ad=t.actual_date_ad,
            )
            for t in tranche_result.scalars().all()
        ]

        repayment_query = (
            select(Repayment)
            .where(Repayment.loan_account_id.in_(loans.keys()))
            .order_by(Repayment.due_date_ad)
        )
        repayment_result = await db.execute(repayment_query)
        today = clock.today()
        for r in repayment_result.scalars().all():
            fully_paid = r.principal_paid >= r.principal_due and r.interest_paid >= r.interest_due
            if fully_paid:
                rstatus = "paid"
            elif r.due_date_ad and r.due_date_ad < today:
                rstatus = "overdue"
            else:
                rstatus = "upcoming"
            repayments.append(
                RepaymentItem(
                    id=str(r.id),
                    loan_account_id=str(r.loan_account_id),
                    facility_type=loans[r.loan_account_id].facility_type,
                    due_date_ad=r.due_date_ad,
                    principal_due=r.principal_due,
                    interest_due=r.interest_due,
                    principal_paid=r.principal_paid,
                    interest_paid=r.interest_paid,
                    paid_date_ad=r.paid_date_ad,
                    days_past_due=r.days_past_due or 0,
                    status=rstatus,
                )
            )

    return ApiResponse(
        data=ProjectDisbursementsResponse(tranches=tranches, repayments=repayments),
        meta=_get_response_meta(),
        audit=_get_audit_metadata(user_id=current_user.username, action="get_project_disbursements"),
    )


@router.patch("/{project_id}", response_model=ApiResponse[ProjectDetailResponse])
async def update_project(
    project_id: str,
    req: ProjectUpdateRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[ProjectDetailResponse]:
    """Correct a project's descriptive fields (its names).

    Admins may update any project; makers only projects they own. Stage, pipeline status and
    drop reason are not editable here for anyone: they change only through an approved
    change request (POST /api/v1/mutations/submit-with-justification).
    """

    project = await _get_visible_project(db, current_user, project_id)
    if not await RLSService.can_update_project(db, current_user, project.id):
        raise HTTPException(status_code=403, detail="Not allowed to update this project")

    changes = req.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="No fields to update")

    needs_approval = sorted(APPROVAL_ONLY_PROJECT_FIELDS & changes.keys())
    if needs_approval:
        raise HTTPException(
            status_code=409,
            detail=f"{', '.join(needs_approval)} can only be changed through an approved change request",
        )

    pre_state = {field: getattr(project, field, None) for field in changes}
    for field, value in changes.items():
        setattr(project, field, value)
    project.updated_by = current_user.username

    await _audit_project(db, http_request, current_user, project.id, "update",
                         changes.get("drop_reason") or "Project updated", pre_state=pre_state, post_state=changes)
    await db.commit()
    logger.info(f"Updated project {project.project_code} fields {sorted(changes)} by {current_user.username}")

    # Reuse the detail view for a consistent response shape
    return await get_project(str(project.id), db=db, current_user=current_user)


# ============================================================================
# Phase 10: Project Tab Data Endpoints
# ============================================================================

@router.get("/{project_id}/generation-ppa", response_model=ApiResponse[dict])
async def get_generation_ppa_data(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[dict]:
    """Get generation and PPA data with revenue calculations.

    Returns:
    - PPA agreement details (purchaser, tariff type, escalation)
    - Monthly generation data (contract vs actual, variance %)
    - Tariff rates (seasonal or flat)
    - Revenue calculations
    - Summary metrics
    """
    from backend.app.services.generation_service import GenerationService

    _ = await _get_visible_project(db, current_user, project_id)

    try:
        data = await GenerationService.get_generation_ppa_data(db, project_id)
        return ApiResponse(
            data=data,
            meta=_get_response_meta(),
            audit=_get_audit_metadata(user_id=current_user.username, action="get_generation_ppa"),
        )
    except Exception as e:
        logger.error(f"Error fetching generation data for {project_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch generation data")


@router.get("/{project_id}/hydrology", response_model=ApiResponse[dict])
async def get_hydrology_data(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[dict]:
    """Get hydrology and water license data.

    Returns:
    - River basin information
    - Design discharge (Q90) and median flow (Q50)
    - Catchment area
    - Water licenses with validity status
    - Flow duration curve reference
    """
    from backend.app.services.hydrology_service import HydrologyService

    _ = await _get_visible_project(db, current_user, project_id)

    try:
        data = await HydrologyService.get_hydrology_data(db, project_id)
        return ApiResponse(
            data=data,
            meta=_get_response_meta(),
            audit=_get_audit_metadata(user_id=current_user.username, action="get_hydrology"),
        )
    except Exception as e:
        logger.error(f"Error fetching hydrology data for {project_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch hydrology data")


@router.get("/{project_id}/land-governance", response_model=ApiResponse[dict])
async def get_land_governance_data(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[dict]:
    """Get land acquisition and governance data.

    Returns:
    - Land acquisition progress (% complete, area in ropani)
    - Compensation tracking (paid vs outstanding)
    - Board of Directors members
    - Shareholding hierarchy
    """
    from backend.app.services.land_governance_service import LandGovernanceService

    _ = await _get_visible_project(db, current_user, project_id)

    try:
        data = await LandGovernanceService.get_land_governance_data(db, project_id)
        return ApiResponse(
            data=data,
            meta=_get_response_meta(),
            audit=_get_audit_metadata(user_id=current_user.username, action="get_land_governance"),
        )
    except Exception as e:
        logger.error(f"Error fetching land governance data for {project_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch land governance data")


@router.get("/{project_id}/esg", response_model=ApiResponse[dict])
async def get_esg_data(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[dict]:
    """Get environmental, social, and governance metrics.

    Returns:
    - Environmental: Carbon credits, GHG avoided, CO2/year
    - Social: Local employment, grievances, resolution rate
    - EIA mitigation checklist with progress tracking
    """
    from backend.app.services.esg_service import ESGService

    _ = await _get_visible_project(db, current_user, project_id)

    try:
        data = await ESGService.get_esg_data(db, project_id)
        return ApiResponse(
            data=data,
            meta=_get_response_meta(),
            audit=_get_audit_metadata(user_id=current_user.username, action="get_esg"),
        )
    except Exception as e:
        logger.error(f"Error fetching ESG data for {project_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch ESG data")


@router.get("/{project_id}/maintenance", response_model=ApiResponse[dict])
async def get_maintenance_data(
    project_id: str,
    months: int = Query(12, ge=1, le=36, description="Number of months to fetch"),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
) -> ApiResponse[dict]:
    """Get maintenance schedules, logs, and plant performance.

    Query parameters:
    - months: Number of months of history to retrieve (1-36, default 12)

    Returns:
    - Upcoming maintenance schedules (next 90 days)
    - Recent maintenance logs with downtime and cost
    - Monthly plant performance (PLF %, availability %, efficiency %)
    - Outage analysis (forced vs scheduled)
    """
    from backend.app.services.maintenance_service import MaintenanceService

    _ = await _get_visible_project(db, current_user, project_id)

    try:
        data = await MaintenanceService.get_maintenance_data(db, project_id, months=months)
        return ApiResponse(
            data=data,
            meta=_get_response_meta(),
            audit=_get_audit_metadata(user_id=current_user.username, action="get_maintenance"),
        )
    except Exception as e:
        logger.error(f"Error fetching maintenance data for {project_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch maintenance data")


# Import Document model (deferred to avoid circular imports)
from backend.app.models.document import Document
