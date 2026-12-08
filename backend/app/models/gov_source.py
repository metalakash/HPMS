"""Public government data kept as dated snapshots, and the links between its records and HPMS projects.

A snapshot is one download of one source page (e.g. DoED's hydro construction-licence table): the raw page
as fetched, whether it parsed and agreed with the totals the page states for itself, and one record per row.
An identity links a record (by the source's own id, e.g. the licence number) to a project. A person confirms
or rejects each suggested link once; the decision is kept so the same pair is not asked again.

Snapshots and records are public data. Identities that point at the bank's own projects are bank data:
they live only in the bank's database (docs/GOVERNMENT-DATA-ECOSYSTEM.md).
"""

import uuid

from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from .base import Base


class SourceSnapshot(Base):
    __tablename__ = "source_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source = Column(String(60), nullable=False, index=True)  # key in services/gov_sources.SOURCES
    url = Column(String(500), nullable=False)
    fetched_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    fetched_by = Column(String(100), nullable=False)
    # ok: parsed and agrees with the page's own totals; unchanged: same content as the last ok snapshot;
    # failed: could not be fetched or did not agree (no records kept)
    status = Column(String(20), nullable=False)
    http_status = Column(Integer)
    content_sha256 = Column(String(64))
    raw_content = Column(Text)
    source_updated_text = Column(String(100))  # as the page says it, e.g. "October 15, 2026"
    source_as_of = Column(Date)  # that date, parsed
    row_count = Column(Integer)
    declared_count = Column(Integer)
    declared_capacity_mw = Column(Numeric(14, 3))
    parsed_capacity_mw = Column(Numeric(14, 3))
    changes = Column(JSONB)  # against the previous ok snapshot: {"added": [...], "removed": [...], "changed": [...]}
    error = Column(Text)


class SourceRecord(Base):
    __tablename__ = "source_records"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    snapshot_id = Column(UUID(as_uuid=True), ForeignKey("source_snapshots.id", ondelete="CASCADE"), nullable=False,
                         index=True)
    source = Column(String(60), nullable=False)
    external_id = Column(String(100), nullable=False)  # the source's own id, e.g. DoED licence number
    data = Column(JSONB, nullable=False)  # the parsed row, values as text (dates in BS and AD, decimals as strings)
    row_sha256 = Column(String(64), nullable=False)

    __table_args__ = (UniqueConstraint("snapshot_id", "external_id", name="uq_source_record"),)


class ExternalIdentity(Base):
    __tablename__ = "external_identities"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    source = Column(String(60), nullable=False)
    external_id = Column(String(100), nullable=False)
    status = Column(String(20), nullable=False, default="suggested")  # suggested, confirmed, rejected
    match_method = Column(String(30), nullable=False)  # licence_number, name_capacity, coordinates
    score = Column(Numeric(4, 3), nullable=False)
    reasons = Column(JSONB)  # what agreed and what did not, for the reviewer
    suggested_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    decided_by = Column(String(100))
    decided_at = Column(DateTime(timezone=True))
    note = Column(String(255))

    __table_args__ = (UniqueConstraint("project_id", "source", "external_id", name="uq_external_identity"),)
