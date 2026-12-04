"""The field registry for screens: profile and quarterly fields, by section, with their choices.

Read by every member of staff (it describes fields, it holds no values). Changes are change requests:
FIELD_DEFINITION and FIELD_OPTION, proposed and approved by administrators.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..security.auth_middleware import require_role
from ..security.ldap_provider import UserRole
from ..services import field_registry

router = APIRouter(prefix="/api/v1/field-schema", tags=["field-schema"])

require_staff = require_role(UserRole.ADMIN, UserRole.MAKER, UserRole.APPROVER, UserRole.AUDITOR)
MODULES = ("profile", "quarterly")


@router.get("")
async def field_schema(module: Optional[str] = Query(None, description="profile or quarterly; both when omitted"),
                       include_inactive: bool = Query(False, description="also retired fields (administrators)"),
                       db: AsyncSession = Depends(get_db), current_user=Depends(require_staff)):
    """Sections in display order, each with its fields; a select field carries its choices."""
    if module is not None and module not in MODULES:
        raise HTTPException(status_code=422, detail=f"module is one of {', '.join(MODULES)}")
    if include_inactive and not current_user.has_role(UserRole.ADMIN):
        raise HTTPException(status_code=403, detail="Only administrators see retired fields")
    return {"data": await field_registry.listing(db, module, include_inactive)}


# ---------------------------------------------------------------- a project's profile

projects_router = APIRouter(prefix="/api/v1/projects/{project_id}", tags=["field-schema"])


@projects_router.get("/profile")
async def project_profile(project_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(require_staff)):
    """Every profile value of the project, its repeating rows, calculated fields, provenance and completeness.

    Values are as the screen shows them (NPR Mn where the field says so); select fields carry their codes, whose
    labels are in the field schema. Confidential loan figures are withheld from roles without read rights.
    """
    from .routes_projects import _get_visible_project
    from ..services import field_store

    project = await _get_visible_project(db, current_user, project_id)
    profile = await field_store.read_profile(db, project.id)
    fields = await field_registry.definitions(db, "profile")
    profile["completeness"] = field_registry.completeness(fields, profile)
    return {"data": field_store.jsonable(profile)}
