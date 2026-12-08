"""Analytics and reporting schemas."""

from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field
from decimal import Decimal


class PortfolioMetricsResponse(BaseModel):
    """Portfolio-level summary metrics."""

    total_projects: int = Field(description="Total number of projects")
    active_projects: int = Field(description="Projects in under_construction or under_operation")
    total_capacity_mw: Decimal = Field(description="Sum of installed_capacity_mw")
    average_interest_rate: Optional[Decimal] = Field(None, description="Average interest rate across active loans")
    total_sanctioned_amount: Decimal = Field(description="Sum of sanctioned_amount across loans")
    total_disbursed_amount: Decimal = Field(description="Sum of disbursed_amount across loans")
    total_outstanding_principal: Decimal = Field(description="Sum of outstanding_principal across loans")

    class Config:
        strict = True
        json_encoders = {Decimal: str}


class ProjectAnalyticsResponse(BaseModel):
    """Per-project analytics and performance metrics."""

    project_id: str = Field(description="Project UUID")
    project_code: str = Field(description="Project code")
    name_en: str = Field(description="English project name")
    name_np: Optional[str] = Field(None, description="Nepali project name")
    installed_capacity_mw: Decimal = Field(description="Installed capacity in MW")
    pipeline_status: str = Field(description="Project status (under_construction, under_operation, etc.)")
    project_stage: str = Field(description="Project stage (feasibility, construction, operation)")
    province: Optional[str] = Field(None, description="Province/location")

    # Financial metrics
    total_sanctioned_amount: Decimal = Field(description="Total sanctioned loan amount")
    total_disbursed_amount: Decimal = Field(description="Total disbursed loan amount")
    total_outstanding_principal: Decimal = Field(description="Outstanding principal balance")

    # Loan account count
    loan_account_count: int = Field(description="Number of associated loan accounts")

    # Timeline
    created_at: Optional[str] = Field(None, description="Project creation date (ISO)")
    updated_at: Optional[str] = Field(None, description="Last update date (ISO)")

    class Config:
        strict = True
        json_encoders = {Decimal: str}


class ExposureGroup(BaseModel):
    """Projects and their loan exposure in one group of the portfolio (a pipeline status or a province)."""

    key: Optional[str] = Field(None, description="The group: a pipeline status, or a province (null when not recorded)")
    projects: int = Field(description="Bank-financed projects in the group")
    capacity_mw: Decimal = Field(description="Sum of installed capacity")
    sanctioned_amount: Decimal = Field(description="Sanctioned, in NPR")
    disbursed_amount: Decimal = Field(description="Disbursed, in NPR")
    outstanding_principal: Decimal = Field(description="Outstanding principal, in NPR")

    class Config:
        json_encoders = {Decimal: str}


class ProjectExposure(BaseModel):
    """One project's loan exposure, for the largest-exposures list."""

    project_id: str
    project_code: str
    name_en: str
    name_np: Optional[str] = None
    pipeline_status: str
    installed_capacity_mw: Decimal
    sanctioned_amount: Decimal
    disbursed_amount: Decimal
    outstanding_principal: Decimal

    class Config:
        json_encoders = {Decimal: str}


class PortfolioBreakdownResponse(BaseModel):
    """The bank's portfolio split by pipeline status and province, with its largest exposures."""

    totals: ExposureGroup = Field(description="The whole portfolio the viewer can see (key is null)")
    by_status: list[ExposureGroup] = Field(description="By pipeline status, in lifecycle order")
    by_province: list[ExposureGroup] = Field(description="By province, largest outstanding first; unrecorded last")
    top_exposures: list[ProjectExposure] = Field(description="Largest outstanding principal first")

    class Config:
        json_encoders = {Decimal: str}


class PositionDetail(BaseModel):
    """A supporting number under a headline figure."""

    label: str
    value: Optional[Decimal] = None
    unit: str = Field(description="npr, pct, ratio, months or count")

    class Config:
        json_encoders = {Decimal: str}


class PositionThresholds(BaseModel):
    amber: Decimal
    red: Decimal

    class Config:
        json_encoders = {Decimal: str}


class PositionCoverage(BaseModel):
    """How much of the portfolio the figure could be calculated for."""

    covered: int = Field(description="Projects the figure could be calculated for")
    of: int = Field(description="Projects the figure applies to")
    exposure_pct: Optional[Decimal] = Field(None, description="Their share of the relevant outstanding exposure")
    note: Optional[str] = None

    class Config:
        json_encoders = {Decimal: str}


class PositionFigure(BaseModel):
    """One headline figure of the portfolio's position."""

    key: str
    label: str
    value: Optional[Decimal] = Field(None, description="Null when the data to calculate it is missing")
    unit: str = Field(description="npr, pct, ratio, months or count")
    status: Optional[str] = Field(None, description="green, amber or red; null when it has no threshold or no value")
    thresholds: Optional[PositionThresholds] = Field(None, description="Where amber and red start (higher is worse)")
    definition: str
    details: list[PositionDetail]
    coverage: PositionCoverage

    class Config:
        json_encoders = {Decimal: str}


class PortfolioPositionResponse(BaseModel):
    """The headline figures for the bank-financed projects the viewer may see."""

    as_of: date
    data_as_of: Optional[datetime] = Field(None, description="Latest core banking sync among the loan accounts")
    projects: int
    figures: list[PositionFigure]
