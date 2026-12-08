"""SQLAlchemy models for HPMS."""
from .base import Base
from .project import Project, ProjectTechnicalSpecs, HydrologyRecord, WaterLicense, LandRecord, PipelineStatus, ProjectStage
from .financial import LoanAccount, DisbursementTranche, Repayment, CBSSyncLog, BudgetLine, SyncType, ExchangeRate
from .consortium import ConsortiumFacility, ConsortiumMember
from .audit import AuditLog, AuditLogRead, AuditAction
from .governance import Role, Permission, ApprovalRequest, ApprovalStep, WorkflowDefinition, ApprovalState, role_permissions, AppParameter
from .project import ProjectCapacityHistory, RCODEvent
from .financial import EnergyBond, EnergyFinancingQuarter, LoanAccountRateHistory, LoanProjectionQuarter
from .financial import NewLoanDisbursementQuarter, NewLoanLimit
from .document import Document, DocumentVersion, DocumentApprovalRequest, DocumentBlob
from .import_tracking import ImportBatch, ImportRowError
from .auth import User, UserRoleAssignment, ProjectOwner, LoginAttempt, RevokedToken
from .bank_import import BankImport
from .gov_source import SourceSnapshot, SourceRecord, ExternalIdentity
from .mfa import UserMFA, TOTPVerification, SMSVerification, BackupCode, TrustedDevice
from .scheduler import ExportJob, ExportJobRun
from .reporting import ReportDefinition
from .etl import AirflowLoanDAGRun, LoanReconciliationLog, LoanDataProvenance
from .regulatory import RegulatoryRequirement, FilingCalendarEntry, UserReminder, StakeholderContact, StakeholderInteraction
from .operations import (
    PPAAgreement, EnergyGenerationData, NEAPPARate, TariffStructure,
    HydrologyDetailed, LandAcquisitionTracking, BoardOfDirectors, ShareholdingHierarchy,
    ESGMetrics, EIAMitigationChecklist, MaintenanceSchedule, MaintenanceLog,
    PlantPerformance, CovenantHistory, FinancialPeriod, CovenantTerms,
)

from .risk import (
    Milestone, RiskRegisterEntry, InsurancePolicy, ProjectPermit,
    EsiaMonitoringRecord, CommunityEngagement,
)
from .field_registry import FieldDefinition, OptionListEntry, FieldProvenance
from .profile import (
    Borrower, ProjectParty, ProjectCostEstimate, ProjectProgressReport, CollateralItem,
    LoanQuarterActual, ReportingPeriodLock, ProjectAttribute,
)

__all__ = [
    "Base",
    "Project",
    "ProjectTechnicalSpecs",
    "HydrologyRecord",
    "WaterLicense",
    "LandRecord",
    "PipelineStatus",
    "ProjectStage",
    "LoanAccount",
    "DisbursementTranche",
    "Repayment",
    "CBSSyncLog",
    "BudgetLine",
    "SyncType",
    "ConsortiumFacility",
    "ConsortiumMember",
    "AuditLog",
    "AuditLogRead",
    "AuditAction",
    "Role",
    "Permission",
    "ApprovalRequest",
    "ApprovalStep",
    "WorkflowDefinition",
    "ApprovalState",
    "role_permissions",
    "ProjectCapacityHistory",
    "RCODEvent",
    "LoanAccountRateHistory",
    "Document",
    "DocumentVersion",
    "DocumentApprovalRequest",
    "DocumentBlob",
    "AppParameter",
    "StakeholderInteraction",
    "ExchangeRate",
    "LoginAttempt",
    "RevokedToken",
    "BankImport",
    "ImportBatch",
    "ImportRowError",
    "User",
    "UserRoleAssignment",
    "ProjectOwner",
    "UserMFA",
    "TOTPVerification",
    "SMSVerification",
    "BackupCode",
    "TrustedDevice",
    "ExportJob",
    "ExportJobRun",
    # Phase 10: Operations models
    "PPAAgreement",
    "EnergyGenerationData",
    "NEAPPARate",
    "TariffStructure",
    "HydrologyDetailed",
    "LandAcquisitionTracking",
    "BoardOfDirectors",
    "ShareholdingHierarchy",
    "ESGMetrics",
    "EIAMitigationChecklist",
    "MaintenanceSchedule",
    "MaintenanceLog",
    "PlantPerformance",
    "CovenantHistory",
    "FinancialPeriod",
    "CovenantTerms",
    # Field registry and project profile
    "FieldDefinition",
    "OptionListEntry",
    "FieldProvenance",
    "Borrower",
    "ProjectParty",
    "ProjectCostEstimate",
    "ProjectProgressReport",
    "CollateralItem",
    "LoanQuarterActual",
    "ReportingPeriodLock",
    "ProjectAttribute",
]
