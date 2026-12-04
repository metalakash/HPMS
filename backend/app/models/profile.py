"""Project profile: the borrowing company, project parties, cost estimates, progress, collateral, quarterly loan actuals.

These hold the profile fields the existing project, loan and risk tables have no place for. Which field of the
registry lands in which column is set by ``field_definitions.storage``.
"""
import uuid
from decimal import Decimal

from sqlalchemy import Column, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampedMixin


class Borrower(Base, TimestampedMixin):
    """The borrowing company, identified in the core banking system by its CIF. One company can own several projects."""

    __tablename__ = 'borrowers'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cif = Column(String(50), unique=True)  # null until the company is a customer of the bank
    company_name = Column(String(255), nullable=False)
    registration_entity = Column(String(30))  # public_limited, private_limited, joint_venture
    registration_number = Column(String(100))
    incorporated_ad = Column(Date)
    incorporated_bs = Column(String(10))
    pan_vat_number = Column(String(20), index=True)
    pan_vat_registered_ad = Column(Date)
    pan_vat_registered_bs = Column(String(10))
    registered_office_address = Column(String(500))

    contact_person_name = Column(String(255))
    contact_person_designation = Column(String(255))
    contact_email = Column(String(255))
    contact_phone = Column(String(50))

    external_rating = Column(String(50))
    last_kyc_update_ad = Column(Date)
    last_kyc_update_bs = Column(String(10))

    data_provenance = Column(String(50), default='MANUAL_ENTRY')
    source_reference = Column(String(255))

    projects = relationship("Project", back_populates="borrower")


class ProjectParty(Base, TimestampedMixin):
    """A firm or person in a named role on the project: EPC or O&M contractor, lenders' engineer, consultant, CEO, CFO."""

    __tablename__ = 'project_parties'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey('projects.id'), nullable=False, index=True)
    role = Column(String(40), nullable=False)  # EPC_CONTRACTOR, OM_CONTRACTOR, INDEPENDENT_ENGINEER, ENVIRONMENTAL_CONSULTANT, CEO_MD, CFO
    name = Column(String(255), nullable=False)
    contact = Column(String(255))
    valid_from_ad = Column(Date)
    valid_to_ad = Column(Date)  # null while the party holds the role

    __table_args__ = (
        Index('ix_project_parties_role', 'project_id', 'role'),
    )


class ProjectCostEstimate(Base, TimestampedMixin):
    """Total project cost and its debt and equity split: the original DPR estimate, then each revision."""

    __tablename__ = 'project_cost_estimates'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey('projects.id'), nullable=False, index=True)
    kind = Column(String(20), nullable=False)  # original_dpr, revised
    total_cost_npr = Column(Numeric(20, 4))
    debt_npr = Column(Numeric(20, 4))
    equity_npr = Column(Numeric(20, 4))
    reason_code = Column(String(40))  # why a revision exceeds the original
    as_of_ad = Column(Date)
    as_of_bs = Column(String(10))

    data_provenance = Column(String(50), default='MANUAL_ENTRY')
    source_reference = Column(String(255))

    __table_args__ = (
        Index('ix_project_cost_estimates_kind', 'project_id', 'kind'),
    )


class ProjectProgressReport(Base, TimestampedMixin):
    """Construction progress at a date, as reported by the consultant or lenders' engineer."""

    __tablename__ = 'project_progress_reports'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey('projects.id'), nullable=False, index=True)
    as_of_ad = Column(Date, nullable=False)
    as_of_bs = Column(String(10))
    physical_progress_pct = Column(Numeric(5, 2))
    financial_progress_pct = Column(Numeric(5, 2))
    source_reference = Column(String(255))

    __table_args__ = (
        UniqueConstraint('project_id', 'as_of_ad', name='uq_project_progress_date'),
    )


class CollateralItem(Base, TimestampedMixin):
    """Security held against the project's loans, with its latest valuation."""

    __tablename__ = 'collateral_items'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey('projects.id'), nullable=False, index=True)
    collateral_type = Column(String(60), nullable=False)
    description = Column(Text)
    value_npr = Column(Numeric(20, 4))
    valued_ad = Column(Date)
    valued_bs = Column(String(10))
    valuer = Column(String(255))


class LoanQuarterActual(Base, TimestampedMixin):
    """The bank's actual lending to a project in one fiscal quarter: opening, disbursed, repaid, and limit added.

    Same quarter key as ``loan_projection_quarters`` (quarter 1 = Ashoj end ... 4 = Ashad end). Closing balance,
    total limit and the other figures are calculated (services/derived_fields.py); ``calculated`` keeps them
    as they stood when the quarter was locked.
    """

    __tablename__ = 'loan_quarter_actuals'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey('projects.id'), nullable=False, index=True)
    fiscal_year = Column(String(7), nullable=False)  # e.g., "2082/83"
    quarter = Column(Integer, nullable=False)
    period_end_ad = Column(Date, nullable=False)
    period_end_bs = Column(String(10))

    prior_disbursement = Column(Numeric(20, 4), nullable=False, default=Decimal("0"))  # first tracked quarter only
    additional_sanction = Column(Numeric(20, 4), nullable=False, default=Decimal("0"))
    opening_outstanding = Column(Numeric(20, 4), nullable=False, default=Decimal("0"))
    disbursement = Column(Numeric(20, 4), nullable=False, default=Decimal("0"))
    repayment = Column(Numeric(20, 4), nullable=False, default=Decimal("0"))
    calculated = Column(JSONB)

    data_provenance = Column(String(50), default='MANUAL_ENTRY')
    source_reference = Column(String(255))

    __table_args__ = (
        UniqueConstraint('project_id', 'period_end_ad', name='uq_loan_quarter_actual'),
    )


class ReportingPeriodLock(Base, TimestampedMixin):
    """A closed period: figures of this scope for this quarter end can no longer be changed. No project = every project."""

    __tablename__ = 'reporting_period_locks'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scope = Column(String(40), nullable=False)  # quarterly_actuals
    period_end_ad = Column(Date, nullable=False)
    project_id = Column(UUID(as_uuid=True), ForeignKey('projects.id'), index=True)
    locked_by = Column(String(100), nullable=False)
    locked_at = Column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint('scope', 'period_end_ad', 'project_id', name='uq_reporting_period_lock'),
    )


class ProjectAttribute(Base, TimestampedMixin):
    """A profile value no engine calculates on, kept by field key instead of in a column of its own."""

    __tablename__ = 'project_attributes'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey('projects.id'), nullable=False, index=True)
    field_key = Column(String(80), ForeignKey('field_definitions.field_key'), nullable=False)
    value = Column(JSONB)

    __table_args__ = (
        UniqueConstraint('project_id', 'field_key', name='uq_project_attribute'),
    )
