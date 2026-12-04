"""Alert and remediation service for license/PPA/insurance expiry."""
from datetime import datetime, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func
from contextvars import ContextVar
from typing import List, Dict, Any
import logging

from backend.app.models.operations import PPAAgreement
from backend.app.models.project import WaterLicense
from backend.app.models.risk import InsurancePolicy, ProjectPermit, Milestone
from backend.app.models.financial import LoanAccount

logger = logging.getLogger(__name__)

# Lead times for the alert run in progress, read from the admin settings at its start (FUNC A.5)
_limits: ContextVar[tuple] = ContextVar("alert_limits", default=(30, 90))


def _critical_days() -> int:
    return _limits.get()[0]


def _warning_days() -> int:
    return _limits.get()[1]


class AlertService:
    """Service for detecting and managing expiry alerts."""

    # Expiry lead times in days are admin settings (alert_critical_days, alert_warning_days; defaults 30 and 90)

    @staticmethod
    async def get_expiry_alerts(
        db: AsyncSession,
        project_id: str,
    ) -> Dict[str, Any]:
        """Get all expiry alerts for a project.

        Args:
            db: Database session
            project_id: Project ID

        Returns:
            Dict with grouped alerts (critical, warning, ok) and action buttons
        """
        from backend.app.services import app_settings

        current = await app_settings.values(db)
        token = _limits.set((int(current["alert_critical_days"]), int(current["alert_warning_days"])))
        try:
            alerts = []
            today = datetime.utcnow().date()

            # Check PPA expiry
            ppa_alerts = await AlertService._check_ppa_expiry(db, project_id, today)
            alerts.extend(ppa_alerts)

            # Check water license expiry
            license_alerts = await AlertService._check_water_license_expiry(db, project_id, today)
            alerts.extend(license_alerts)

            alerts.extend(await AlertService._check_insurance_expiry(db, project_id, today))
            alerts.extend(await AlertService._check_permit_expiry(db, project_id, today))
            alerts.extend(await AlertService._check_milestone_slippage(db, project_id, today))
            from backend.app.services.regulatory_service import open_filing_alerts
            alerts.extend(await open_filing_alerts(db, today, project_id=project_id))

            # Group by urgency
            critical = [a for a in alerts if a["urgency"] in ("critical", "expired")]
            warning = [a for a in alerts if a["urgency"] == "warning"]
            ok = [a for a in alerts if a["urgency"] == "ok"]

            # Sort by days remaining (ascending)
            for group in [critical, warning, ok]:
                group.sort(key=lambda x: x["days_remaining"])

            return {
                "project_id": project_id,
                "alert_date": today.isoformat(),
                "total_alerts": len(alerts),
                "critical_count": len(critical),
                "warning_count": len(warning),
                "ok_count": len(ok),
                "alerts": {
                    "critical": critical,
                    "warning": warning,
                    "ok": ok,
                },
            }

        except Exception as e:
            logger.error(f"Error fetching expiry alerts: {e}")
            raise
        finally:
            _limits.reset(token)

    @staticmethod
    async def initiate_renewal_workflow(
        db: AsyncSession,
        alert_id: str,
        action_type: str,
        remarks: str,
        user_id: str,
    ) -> Dict[str, Any]:
        """Initiate renewal workflow for an alert.

        Args:
            db: Database session
            alert_id: Alert ID (encoded as 'entity_type:entity_id')
            action_type: RENEWAL, ESCALATE, NOTIFY, etc.
            remarks: User remarks/comments
            user_id: Current user ID

        Returns:
            Dict with workflow task details and next steps
        """
        try:
            # Parse alert_id (e.g., "PPA:abc-123" or "LICENSE:xyz-456")
            entity_type, entity_id = alert_id.split(":")

            # Create workflow task (audit logged)
            workflow_task = {
                "task_id": f"renewal_{entity_type}_{entity_id}",
                "entity_type": entity_type,
                "entity_id": entity_id,
                "action": action_type,
                "status": "initiated",
                "created_by": user_id,
                "remarks": remarks,
                "created_at": datetime.utcnow().isoformat(),
            }

            # TODO: Persist workflow_task to database (via WorkflowService)

            return {
                "task_id": workflow_task["task_id"],
                "status": "initiated",
                "message": f"{action_type} workflow initiated for {entity_type}",
                "next_steps": AlertService._get_renewal_next_steps(entity_type, action_type),
            }

        except Exception as e:
            logger.error(f"Error initiating renewal workflow: {e}")
            raise

    @staticmethod
    async def _check_ppa_expiry(
        db: AsyncSession,
        project_id: str,
        today: datetime.date,
    ) -> List[Dict[str, Any]]:
        """Check for PPA expiry alerts."""
        stmt = (
            select(PPAAgreement)
            .where(PPAAgreement.project_id == project_id)
            .where(PPAAgreement.status.in_(["active", "renewed"]))
        )
        result = await db.execute(stmt)
        agreements = result.scalars().all()

        alerts = []
        for ppa in agreements:
            if not ppa.expiry_date_ad:
                continue

            days_remaining = (ppa.expiry_date_ad - today).days

            urgency = AlertService._get_urgency(days_remaining)

            if days_remaining <= _warning_days():
                alerts.append({
                    "alert_id": f"PPA:{ppa.id}",
                    "entity_type": "PPA",
                    "entity_id": str(ppa.id),
                    "description": " ".join(filter(None, ["PPA Agreement", ppa.agreement_number, "expiring"])),
                    "expiry_date": ppa.expiry_date_ad.isoformat(),
                    "days_remaining": days_remaining,
                    "urgency": urgency,
                    "purchaser": ppa.purchaser,
                    "action_available": [
                        {"type": "RENEWAL", "label": "Initiate Renewal"},
                        {"type": "ESCALATE", "label": "Escalate to Legal"},
                    ],
                })

        return alerts

    @staticmethod
    async def _check_water_license_expiry(
        db: AsyncSession,
        project_id: str,
        today: datetime.date,
    ) -> List[Dict[str, Any]]:
        """Check for water license expiry alerts."""
        stmt = (
            select(WaterLicense)
            .where(WaterLicense.project_id == project_id)
            .where(WaterLicense.status != "expired")
        )
        result = await db.execute(stmt)
        licenses = result.scalars().all()

        alerts = []
        for license in licenses:
            if not license.validity_to_ad:
                continue

            days_remaining = (license.validity_to_ad - today).days

            urgency = AlertService._get_urgency(days_remaining)

            if days_remaining <= _warning_days():
                alerts.append({
                    "alert_id": f"LICENSE:{license.id}",
                    "entity_type": "WATER_LICENSE",
                    "entity_id": str(license.id),
                    "description": f"Water License {license.license_number} expiring",
                    "expiry_date": license.validity_to_ad.isoformat(),
                    "days_remaining": days_remaining,
                    "urgency": urgency,
                    "authority": license.issuing_authority,
                    "action_available": [
                        {"type": "RENEWAL", "label": "Initiate Renewal"},
                        {"type": "ESCALATE", "label": "Escalate to DoHAG"},
                    ],
                })

        return alerts

    @staticmethod
    async def _check_insurance_expiry(db, project_id: str, today) -> List[Dict[str, Any]]:
        """Insurance policies expiring within the warning window (RFP E.11, E.16)."""
        result = await db.execute(
            select(InsurancePolicy)
            .where(InsurancePolicy.project_id == project_id)
            .where(InsurancePolicy.status.in_(["active", "renewed"]))
        )
        alerts = []
        for pol in result.scalars().all():
            days = (pol.valid_to_ad - today).days
            if days <= _warning_days():
                alerts.append({
                    "alert_id": f"INSURANCE:{pol.id}",
                    "entity_type": "INSURANCE",
                    "entity_id": str(pol.id),
                    "description": f"{pol.policy_type} policy {pol.policy_number} expiring",
                    "expiry_date": pol.valid_to_ad.isoformat(),
                    "days_remaining": days,
                    "urgency": AlertService._get_urgency(days),
                    "authority": pol.insurer,
                    "action_available": [{"type": "RENEWAL", "label": "Initiate Renewal"}],
                })
        return alerts

    @staticmethod
    async def _check_permit_expiry(db, project_id: str, today) -> List[Dict[str, Any]]:
        """Environmental / regulatory permits expiring within the warning window (RFP E.2, E.16)."""
        result = await db.execute(
            select(ProjectPermit)
            .where(ProjectPermit.project_id == project_id)
            .where(ProjectPermit.status != "expired")
            .where(ProjectPermit.valid_to_ad.is_not(None))
        )
        alerts = []
        for permit in result.scalars().all():
            days = (permit.valid_to_ad - today).days
            if days <= _warning_days():
                alerts.append({
                    "alert_id": f"PERMIT:{permit.id}",
                    "entity_type": "PERMIT",
                    "entity_id": str(permit.id),
                    "description": " ".join(filter(None, [permit.permit_type, permit.permit_number, "expiring"])),
                    "expiry_date": permit.valid_to_ad.isoformat(),
                    "days_remaining": days,
                    "urgency": AlertService._get_urgency(days),
                    "authority": permit.issuing_authority,
                    "action_available": [{"type": "RENEWAL", "label": "Initiate Renewal"}],
                })
        return alerts

    @staticmethod
    def milestone_slippage_days(planned, forecast, actual, today) -> int:
        """Days a milestone is late: forecast (or today if overdue and incomplete) vs planned."""
        if actual:
            return max((actual - planned).days, 0)
        effective = forecast or today
        return max((effective - planned).days, 0)

    @staticmethod
    async def _check_milestone_slippage(db, project_id: str, today) -> List[Dict[str, Any]]:
        """Incomplete milestones past plan or forecast to slip (RFP C.5, F.15)."""
        result = await db.execute(
            select(Milestone)
            .where(Milestone.project_id == project_id)
            .where(Milestone.actual_date_ad.is_(None))
            .where(Milestone.status != "completed")
        )
        alerts = []
        for m in result.scalars().all():
            slip = AlertService.milestone_slippage_days(m.planned_date_ad, m.forecast_date_ad, None, today)
            if slip > 0:
                alerts.append({
                    "alert_id": f"MILESTONE:{m.id}",
                    "entity_type": "MILESTONE",
                    "entity_id": str(m.id),
                    "description": f"Milestone '{m.name}' slipped {slip} days",
                    "expiry_date": m.planned_date_ad.isoformat(),
                    "days_remaining": -slip,
                    "urgency": "expired" if slip > _critical_days() else "critical",
                    "authority": None,
                    "action_available": [{"type": "ESCALATE", "label": "Escalate Delay"}],
                })
        return alerts

    @staticmethod
    def _get_urgency(days_remaining: int) -> str:
        """Determine urgency based on days remaining."""
        if days_remaining < 0:
            return "expired"
        elif days_remaining <= _critical_days():
            return "critical"
        elif days_remaining <= _warning_days():
            return "warning"
        else:
            return "ok"

    @staticmethod
    def _get_renewal_next_steps(entity_type: str, action_type: str) -> List[str]:
        """Get renewal workflow next steps."""
        steps = {
            "RENEWAL": [
                "Prepare renewal application",
                "Gather required documents",
                "Submit to relevant authority",
                "Track approval status",
            ],
            "ESCALATE": [
                "Notify legal team",
                "Prepare escalation note",
                "Schedule meeting with authority",
            ],
            "NOTIFY": [
                "Send notification to relevant parties",
                "Document response",
                "Follow up if needed",
            ],
        }
        return steps.get(action_type, [])
