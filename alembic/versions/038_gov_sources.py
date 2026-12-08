"""Public government data sources: dated snapshots, their records, and links from records to projects.

external_identities belongs to a project, so it gets the row policy of 033. Snapshots and records are
public data and are not restricted.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '038_gov_sources'
down_revision = '037_project_profile_storage'
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade():
    op.create_table(
        'source_snapshots',
        sa.Column('id', UUID, primary_key=True),
        sa.Column('source', sa.String(60), nullable=False),
        sa.Column('url', sa.String(500), nullable=False),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('fetched_by', sa.String(100), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('http_status', sa.Integer),
        sa.Column('content_sha256', sa.String(64)),
        sa.Column('raw_content', sa.Text),
        sa.Column('source_updated_text', sa.String(100)),
        sa.Column('source_as_of', sa.Date),
        sa.Column('row_count', sa.Integer),
        sa.Column('declared_count', sa.Integer),
        sa.Column('declared_capacity_mw', sa.Numeric(14, 3)),
        sa.Column('parsed_capacity_mw', sa.Numeric(14, 3)),
        sa.Column('changes', postgresql.JSONB),
        sa.Column('error', sa.Text),
    )
    op.create_index('ix_source_snapshots_source', 'source_snapshots', ['source'])

    op.create_table(
        'source_records',
        sa.Column('id', UUID, primary_key=True),
        sa.Column('snapshot_id', UUID, sa.ForeignKey('source_snapshots.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source', sa.String(60), nullable=False),
        sa.Column('external_id', sa.String(100), nullable=False),
        sa.Column('data', postgresql.JSONB, nullable=False),
        sa.Column('row_sha256', sa.String(64), nullable=False),
        sa.UniqueConstraint('snapshot_id', 'external_id', name='uq_source_record'),
    )
    op.create_index('ix_source_records_snapshot_id', 'source_records', ['snapshot_id'])

    op.create_table(
        'external_identities',
        sa.Column('id', UUID, primary_key=True),
        sa.Column('project_id', UUID, sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source', sa.String(60), nullable=False),
        sa.Column('external_id', sa.String(100), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='suggested'),
        sa.Column('match_method', sa.String(30), nullable=False),
        sa.Column('score', sa.Numeric(4, 3), nullable=False),
        sa.Column('reasons', postgresql.JSONB),
        sa.Column('suggested_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('decided_by', sa.String(100)),
        sa.Column('decided_at', sa.DateTime(timezone=True)),
        sa.Column('note', sa.String(255)),
        sa.UniqueConstraint('project_id', 'source', 'external_id', name='uq_external_identity'),
    )
    op.create_index('ix_external_identities_project_id', 'external_identities', ['project_id'])

    op.execute("ALTER TABLE external_identities ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE external_identities FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY hpms_project_rows ON external_identities "
               "USING (hpms_can_see_project(project_id)) WITH CHECK (hpms_can_see_project(project_id))")


def downgrade():
    op.drop_table('external_identities')
    op.drop_table('source_records')
    op.drop_table('source_snapshots')
