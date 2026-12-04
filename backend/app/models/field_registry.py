"""Field registry: the catalog of project-profile and quarterly fields, their option lists, and value provenance.

The registry describes each field (label, type, options, condition, required rule, who supplies it) and
where its value is stored (``storage``; see services/field_store.py). It is loaded from
``backend/data/field_registry.csv`` by ``backend/scripts/seed_field_registry.py``. Administrators change it
through change requests (FIELD_DEFINITION, FIELD_OPTION); a field changed that way is marked customised and
later catalog loads leave it alone.
"""
import uuid

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, false, true,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from .base import Base, TimestampedMixin


class FieldDefinition(Base, TimestampedMixin):
    """One field of the project profile or quarterly tracking: how it is entered, who supplies it, where it is stored."""

    __tablename__ = 'field_definitions'

    field_key = Column(String(80), primary_key=True)  # stable id from the bank's field schema; never reused
    module = Column(String(30), nullable=False, index=True)  # profile, quarterly
    section = Column(String(30), nullable=False)  # profile: banner, 1..9; quarterly: controls, quarter, summary
    display_order = Column(Integer, nullable=False, default=0)

    label_en = Column(String(255), nullable=False)
    label_np = Column(String(255))
    help_text = Column(Text)

    input_type = Column(String(20), nullable=False)  # text, number, date, select, multi_select, radio, toggle, email, tel
    unit = Column(String(30))
    decimals = Column(Integer)  # most decimals a number may have; 0 = whole number
    min_value = Column(Numeric(20, 6))
    max_value = Column(Numeric(20, 6))
    pattern = Column(String(200))  # regular expression a text value must match in full
    scale = Column(Numeric(20, 6), nullable=False, default=1)  # stored value = entered value x scale (NPR Mn -> NPR)

    option_list = Column(String(60))  # option_lists.list_key
    option_parent_field = Column(String(80))  # cascading list: options are those under this field's value

    provider = Column(String(20), nullable=False, index=True)  # bank, developer, consultant, calculated
    source = Column(String(20), nullable=False)  # manual, cbs (filled by the core banking sync), auto (calculated)
    storage = Column(String(200), nullable=False)  # where the value lives; see services/field_store.py
    repeating_group = Column(String(40))  # shareholders, collateral, insurance

    condition = Column(JSONB)  # when the field applies, e.g. {"field": "conveyance_type", "in": ["combined"]}
    required_rule = Column(JSONB)  # {"on": "accept"} for every submission, {"on": "row"} for each repeating row
    notes = Column(Text)

    is_active = Column(Boolean, nullable=False, default=True, server_default=true())
    is_customised = Column(Boolean, nullable=False, default=False, server_default=false())
    catalog_version = Column(String(20))  # catalog the definition was loaded from
    version = Column(Integer, nullable=False, default=1)  # +1 on every approved change

    __table_args__ = (
        Index('ix_field_definitions_module_section', 'module', 'section', 'display_order'),
    )


class OptionListEntry(Base, TimestampedMixin):
    """One choice in a select list. ``parent_code`` places it under a choice of another list (district under province)."""

    __tablename__ = 'option_lists'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    list_key = Column(String(60), nullable=False)
    code = Column(String(100), nullable=False)  # what is stored
    label_en = Column(String(255), nullable=False)
    label_np = Column(String(255))
    parent_code = Column(String(100))
    sort_order = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True, server_default=true())
    is_customised = Column(Boolean, nullable=False, default=False, server_default=false())

    __table_args__ = (
        UniqueConstraint('list_key', 'code', name='uq_option_list_code'),
        Index('ix_option_lists_parent', 'list_key', 'parent_code'),
    )


class FieldProvenance(Base):
    """Who supplied the current value of one field of one record, through which channel, and whether the bank verified it.

    History of the values themselves is in the audit log; this row is replaced whenever the value is written.
    """

    __tablename__ = 'field_provenance'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey('projects.id', ondelete='CASCADE'), index=True)  # null for a borrower's fields
    entity_table = Column(String(60), nullable=False)  # the table that holds the value
    entity_id = Column(String(64), nullable=False)  # that row's id
    field_key = Column(String(80), nullable=False)

    provider = Column(String(20), nullable=False)  # bank, developer, consultant
    channel = Column(String(20), nullable=False)  # bank_entry, cbs_sync, template_upload, portal
    submission_id = Column(UUID(as_uuid=True))
    document_id = Column(UUID(as_uuid=True), ForeignKey('documents.id', ondelete='SET NULL'))
    as_of_ad = Column(Date)  # the date the value is true for

    recorded_by = Column(String(100), nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    verified_by = Column(String(100))
    verified_at = Column(DateTime(timezone=True))
    status = Column(String(20), nullable=False, default='unverified')  # verified, unverified, override, mismatch, stale

    __table_args__ = (
        UniqueConstraint('entity_table', 'entity_id', 'field_key', name='uq_field_provenance_value'),
    )
