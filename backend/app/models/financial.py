"""Financial Data Integration models."""
from sqlalchemy import Boolean, Column, String, Numeric, Integer, Date, Text, ForeignKey, Enum, Index, UniqueConstraint, func
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from datetime import datetime
import enum
import uuid
from decimal import Decimal
from .base import Base, TimestampedMixin

class SyncType(str, enum.Enum):
    """CBS synchronisation type."""
    REALTIME_INQUIRY = "realtime_inquiry"
    EOD_BATCH = "eod_batch"
    BOD_BATCH = "bod_batch"

class LoanAccount(Base, TimestampedMixin):
    """Finacle loan account linked to a project."""
    
    __tablename__ = 'loan_accounts'
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey('projects.id'), nullable=False, index=True)
    
    # Encrypted field for sensitive data
    finacle_account_id = Column(String(500), unique=True, nullable=False)  # pgcrypto encrypted
    customer_cif = Column(String(50), index=True)  # the borrower's customer number in the CBS; several accounts can share one

    facility_type = Column(String(100))
    sanctioned_amount = Column(Numeric(20, 4), nullable=False)
    disbursed_amount = Column(Numeric(20, 4), default=Decimal("0"))
    outstanding_principal = Column(Numeric(20, 4), default=Decimal("0"))
    outstanding_interest = Column(Numeric(20, 4), default=Decimal("0"))
    overdue_principal = Column(Numeric(20, 4), default=Decimal("0"))
    overdue_interest = Column(Numeric(20, 4), default=Decimal("0"))
    
    currency_code = Column(String(3), default='NPR')
    fx_rate_to_npr = Column(Numeric(18, 8), default=Decimal("1"))
    fx_rate_asof_ad = Column(Date)
    
    interest_rate_pct = Column(Numeric(7, 4))
    base_rate_pct = Column(Numeric(7, 4))
    spread_pct = Column(Numeric(7, 4))
    nrb_classification = Column(String(20))  # pass, watchlist, substandard, doubtful, loss
    first_disbursed_ad = Column(Date)
    tenor_months = Column(Integer)
    moratorium_months = Column(Integer)
    moratorium_end_ad = Column(Date)
    moratorium_end_bs = Column(String(10))
    maturity_ad = Column(Date)
    maturity_bs = Column(String(10))

    # Covenant metrics (calculated)
    dscr = Column(Numeric(10, 4), nullable=True)  # Debt Service Coverage Ratio
    ltv = Column(Numeric(10, 4), nullable=True)   # Loan-to-Value ratio
    icr = Column(Numeric(10, 4), nullable=True)   # Interest Coverage Ratio
    metric_as_of_date = Column(Date, nullable=True)  # When metrics were calculated
    
    last_synced_at = Column(String(100))
    sync_status = Column(String(50), default='pending', index=True)
    
    # Data provenance
    data_provenance = Column(String(50), default='MANUAL_ENTRY')
    source_reference = Column(String(255))
    
    project = relationship("Project", back_populates="loan_accounts")
    disbursement_tranches = relationship("DisbursementTranche", back_populates="loan_account")
    repayments = relationship("Repayment", back_populates="loan_account")
    
    __table_args__ = (
        Index('ix_sync_status_synced', 'sync_status', 'last_synced_at'),
    )

class DisbursementTranche(Base, TimestampedMixin):
    """Disbursement tranche schedule and tracking."""
    
    __tablename__ = 'disbursement_tranches'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loan_account_id = Column(UUID(as_uuid=True), ForeignKey('loan_accounts.id'), nullable=False, index=True)

    tranche_no = Column(Integer)
    planned_amount = Column(Numeric(20, 4))
    actual_amount = Column(Numeric(20, 4))

    planned_date_ad = Column(Date)
    planned_date_bs = Column(String(10))
    actual_date_ad = Column(Date)
    actual_date_bs = Column(String(10))

    pro_rata_share_pct = Column(Numeric(9, 6))

    # Data provenance
    data_provenance = Column(String(50), default='CBS_SYNCED')
    source_reference = Column(String(255))

    loan_account = relationship("LoanAccount", back_populates="disbursement_tranches")

class Repayment(Base, TimestampedMixin):
    """Repayment schedule and tracking."""
    
    __tablename__ = 'repayments'
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loan_account_id = Column(UUID(as_uuid=True), ForeignKey('loan_accounts.id'), nullable=False, index=True)
    
    due_date_ad = Column(Date, index=True)
    due_date_bs = Column(String(10))
    principal_due = Column(Numeric(20, 4))
    interest_due = Column(Numeric(20, 4))
    
    principal_paid = Column(Numeric(20, 4), default=Decimal("0"))
    interest_paid = Column(Numeric(20, 4), default=Decimal("0"))
    paid_date_ad = Column(Date)
    paid_date_bs = Column(String(10))
    
    days_past_due = Column(Integer, default=0)

    # Data provenance
    data_provenance = Column(String(50), default='CBS_SYNCED')
    source_reference = Column(String(255))

    loan_account = relationship("LoanAccount", back_populates="repayments")


class LoanAccountRateHistory(Base, TimestampedMixin):
    """Effective-dated interest rate history for loan accounts."""
    
    __tablename__ = 'loan_account_rate_history'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loan_account_id = Column(UUID(as_uuid=True), ForeignKey('loan_accounts.id'), nullable=False, index=True)

    interest_rate_pct = Column(Numeric(7, 4), nullable=False)

    valid_from_ad = Column(Date, nullable=False, index=True)
    valid_from_bs = Column(String(10))
    valid_to_ad = Column(Date, index=True)
    valid_to_bs = Column(String(10))
    is_current = Column(String(5), default='Y', index=True)

    reason_for_change = Column(String(255))

    # Data provenance
    data_provenance = Column(String(50), default='CBS_SYNCED')
    source_reference = Column(String(255))

    __table_args__ = (
        Index('ix_rate_history_current', 'loan_account_id', 'is_current'),
        Index('ix_rate_history_validity', 'valid_from_ad', 'valid_to_ad'),
    )

class LoanProjectionQuarter(Base, TimestampedMixin):
    """One fiscal quarter of the bank's loan projection for a borrower.

    Quarters end with Ashoj, Poush, Chaitra and Ashad. The opening row is the position the
    projection starts from; every later row is opening plus disbursement less repayment.
    """

    __tablename__ = 'loan_projection_quarters'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey('projects.id'), nullable=False, index=True)

    fiscal_year = Column(String(7), nullable=False)  # e.g., "2082/83"
    quarter = Column(Integer, nullable=False)  # 1 = Ashoj end ... 4 = Ashad end
    period_end_ad = Column(Date, nullable=False, index=True)
    period_end_bs = Column(String(10))
    is_opening = Column(Boolean, nullable=False, default=False)

    projected_disbursement = Column(Numeric(20, 4), nullable=False, default=Decimal("0"))
    projected_repayment = Column(Numeric(20, 4), nullable=False, default=Decimal("0"))
    projected_outstanding = Column(Numeric(20, 4), nullable=False, default=Decimal("0"))

    data_provenance = Column(String(50), default='MANUAL_ENTRY')
    source_reference = Column(String(255))

    __table_args__ = (
        UniqueConstraint('project_id', 'period_end_ad', name='uq_loan_projection_project_quarter'),
    )


class EnergyBond(Base, TimestampedMixin):
    """An energy bond the bank holds. It counts towards energy-sector financing while it is held."""

    __tablename__ = 'energy_bonds'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    amount = Column(Numeric(20, 4), nullable=False)  # face value allotted, NPR
    yield_pct = Column(Numeric(7, 4))

    investment_date_ad = Column(Date)
    investment_date_bs = Column(String(10))
    maturity_date_ad = Column(Date)
    maturity_date_bs = Column(String(10))

    data_provenance = Column(String(50), default='MANUAL_ENTRY')
    source_reference = Column(String(255))


class EnergyFinancingQuarter(Base, TimestampedMixin):
    """Bank-wide inputs to the energy-financing ratio for one fiscal quarter.

    The two ``_actual`` columns are filled for quarters that have passed. Where they are empty the
    ratio uses the loan projection and the bond register instead.
    """

    __tablename__ = 'energy_financing_quarters'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    fiscal_year = Column(String(7), nullable=False)  # e.g., "2082/83"
    quarter = Column(Integer, nullable=False)  # 1 = Ashoj end ... 4 = Ashad end
    period_end_ad = Column(Date, nullable=False)
    period_end_bs = Column(String(10))

    bank_total_loans = Column(Numeric(22, 4))  # the bank's total loans and advances at the quarter end
    required_pct = Column(Numeric(7, 4))  # regulator's minimum share for energy, where one applies
    hydro_outstanding_actual = Column(Numeric(20, 4))
    energy_bond_actual = Column(Numeric(20, 4))

    data_provenance = Column(String(50), default='MANUAL_ENTRY')
    source_reference = Column(String(255))

    __table_args__ = (
        UniqueConstraint('period_end_ad', name='uq_energy_financing_quarter'),
    )


class NewLoanLimit(Base, TimestampedMixin):
    """New hydropower limit the bank plans to approve in a fiscal year: lending not yet sanctioned."""

    __tablename__ = 'new_loan_limits'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    fiscal_year = Column(String(7), nullable=False, unique=True)  # e.g., "2082/83"
    new_limit = Column(Numeric(20, 4), nullable=False)
    drawdown_pct = Column(JSONB)  # share drawn in each year after approval, e.g. [7.5, 33.75, 40, 18.75]

    data_provenance = Column(String(50), default='MANUAL_ENTRY')
    source_reference = Column(String(255))


class NewLoanDisbursementQuarter(Base, TimestampedMixin):
    """Disbursement planned from the new limits in one fiscal quarter, for the whole pipeline."""

    __tablename__ = 'new_loan_disbursement_quarters'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    fiscal_year = Column(String(7), nullable=False)
    quarter = Column(Integer, nullable=False)  # 1 = Ashoj end ... 4 = Ashad end
    period_end_ad = Column(Date, nullable=False, unique=True)
    period_end_bs = Column(String(10))
    planned_disbursement = Column(Numeric(20, 4), nullable=False)

    data_provenance = Column(String(50), default='MANUAL_ENTRY')
    source_reference = Column(String(255))


class CBSSyncLog(Base, TimestampedMixin):
    """Finacle CBS synchronisation audit log."""
    
    __tablename__ = 'cbs_sync_logs'
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loan_account_id = Column(UUID(as_uuid=True), ForeignKey('loan_accounts.id'), nullable=True, index=True)
    
    sync_type = Column(String(50), nullable=False)
    request_ref = Column(String(255))
    response_code = Column(String(50))
    
    started_at = Column(String(100))
    completed_at = Column(String(100))
    record_count = Column(Integer, default=0)
    
    # Encrypted raw payload (pgcrypto)
    raw_payload = Column(String(10000))  # pgcrypto encrypted JSONB
    
    error_detail = Column(Text)
    retry_count = Column(Integer, default=0)
    dlq_flag = Column(String(50), default='ok', index=True)

class BudgetLine(Base, TimestampedMixin):
    """Project budget and actual expense tracking."""
    
    __tablename__ = 'budget_lines'
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey('projects.id'), nullable=False, index=True)
    
    category = Column(String(100))
    budgeted_amount = Column(Numeric(20, 4))
    actual_amount = Column(Numeric(20, 4), default=Decimal("0"))
    
    # Derived columns
    variance_amount = Column(Numeric(20, 4))
    variance_pct = Column(Numeric(7, 4))

    upload_batch_id = Column(String(255))  # For bulk imports

    data_provenance = Column(String(50), default='MANUAL_ENTRY')


class LoanExposureSyncSchedule(Base, TimestampedMixin):
    """Scheduled automatic loan exposure sync (Phase 8.3 Option B)."""

    __tablename__ = 'loan_exposure_sync_schedules'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Schedule definition
    name = Column(String(255), nullable=False)
    description = Column(Text)

    # Frequency: 'daily', 'weekly', 'hourly', 'manual'
    frequency = Column(String(50), nullable=False, index=True)

    # Time of day (HH:MM UTC) - only for daily/weekly
    scheduled_time_utc = Column(String(5))  # e.g., "02:00"

    # Day of week (0=Mon, 6=Sun) - only for weekly
    day_of_week = Column(Integer)

    # Data source
    sync_source = Column(String(100), nullable=False)  # 'BANK_API', 'FINACLE_CBS', 'CSV_UPLOAD'
    source_config = Column(JSONB)  # JSON config for the source (webhook URL, credentials reference, etc.)

    # Status
    is_active = Column(String(1), default='Y', index=True)

    # Last sync tracking
    last_sync_at = Column(String(100))
    last_sync_status = Column(String(50))  # 'success', 'failed', 'partial_success'
    last_sync_record_count = Column(Integer, default=0)
    last_sync_error = Column(Text)

    # Alerting configuration
    alert_on_dscr_below = Column(Numeric(10, 4))  # e.g., 1.2
    alert_on_ltv_above = Column(Numeric(10, 4))  # e.g., 75
    alert_on_concentration_above = Column(Numeric(10, 4))  # e.g., 30 (% of portfolio)
    alert_email_addresses = Column(String(500))  # Comma-separated

    # Audit
    created_by = Column(String(255))
    updated_by = Column(String(255))

    __table_args__ = (
        Index('ix_sync_schedule_active', 'is_active', 'frequency'),
    )


class LoanExposureSyncHistory(Base, TimestampedMixin):
    """History of loan exposure sync operations (Phase 8.3)."""

    __tablename__ = 'loan_exposure_sync_history'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    schedule_id = Column(UUID(as_uuid=True), ForeignKey('loan_exposure_sync_schedules.id'), index=True)

    # Operation details
    sync_source = Column(String(100), nullable=False)
    status = Column(String(50), nullable=False, index=True)  # 'success', 'failed', 'partial_success'

    total_records = Column(Integer, default=0)
    created_count = Column(Integer, default=0)
    updated_count = Column(Integer, default=0)
    skipped_count = Column(Integer, default=0)

    error_message = Column(Text)
    alerts_triggered = Column(JSONB)  # JSON array of alerts

    # Timing
    started_at = Column(String(100))
    completed_at = Column(String(100))
    duration_seconds = Column(Integer)

    # Data provenance
    data_provenance = Column(String(50), default='AUTO_SYNC')
    source_reference = Column(String(255))

    __table_args__ = (
        Index('ix_sync_history_status_date', 'status', 'created_at'),
    )


class ExchangeRate(Base, TimestampedMixin):
    """NPR per one unit of a currency, in force from a date until the next rate (RFP FUNC B.3).

    Rates change only through change requests (EXCHANGE_RATE). NPR itself has no row: its rate is 1.
    """

    __tablename__ = 'exchange_rates'
    __table_args__ = (UniqueConstraint('currency_code', 'effective_from_ad', name='uq_exchange_rate_day'),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    currency_code = Column(String(3), nullable=False, index=True)
    rate_to_npr = Column(Numeric(18, 6), nullable=False)
    effective_from_ad = Column(Date, nullable=False)
    effective_from_bs = Column(String(10))
    source_reference = Column(String(255))
