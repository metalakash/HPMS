"""Field registry: field definitions, option lists, and the provenance of each profile value.

The registry's contents are loaded by ``python -m backend.scripts.seed_field_registry`` (run on every
deploy; it only adds and updates catalog fields an administrator has not customised).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '036_field_registry'
down_revision = '035_bank_imports'
branch_labels = None
depends_on = None


def _timestamps():
    return [
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('created_by', sa.String(255)),
        sa.Column('updated_by', sa.String(255)),
    ]


def upgrade():
    op.create_table(
        'field_definitions',
        sa.Column('field_key', sa.String(80), primary_key=True),
        sa.Column('module', sa.String(30), nullable=False),
        sa.Column('section', sa.String(30), nullable=False),
        sa.Column('display_order', sa.Integer, nullable=False, server_default='0'),
        sa.Column('label_en', sa.String(255), nullable=False),
        sa.Column('label_np', sa.String(255)),
        sa.Column('help_text', sa.Text),
        sa.Column('input_type', sa.String(20), nullable=False),
        sa.Column('unit', sa.String(30)),
        sa.Column('decimals', sa.Integer),
        sa.Column('min_value', sa.Numeric(20, 6)),
        sa.Column('max_value', sa.Numeric(20, 6)),
        sa.Column('pattern', sa.String(200)),
        sa.Column('scale', sa.Numeric(20, 6), nullable=False, server_default='1'),
        sa.Column('option_list', sa.String(60)),
        sa.Column('option_parent_field', sa.String(80)),
        sa.Column('provider', sa.String(20), nullable=False),
        sa.Column('source', sa.String(20), nullable=False),
        sa.Column('storage', sa.String(200), nullable=False),
        sa.Column('repeating_group', sa.String(40)),
        sa.Column('condition', postgresql.JSONB),
        sa.Column('required_rule', postgresql.JSONB),
        sa.Column('notes', sa.Text),
        sa.Column('is_active', sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column('is_customised', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('catalog_version', sa.String(20)),
        sa.Column('version', sa.Integer, nullable=False, server_default='1'),
        *_timestamps(),
    )
    op.create_index('ix_field_definitions_module', 'field_definitions', ['module'])
    op.create_index('ix_field_definitions_provider', 'field_definitions', ['provider'])
    op.create_index('ix_field_definitions_module_section', 'field_definitions', ['module', 'section', 'display_order'])

    op.create_table(
        'option_lists',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('list_key', sa.String(60), nullable=False),
        sa.Column('code', sa.String(100), nullable=False),
        sa.Column('label_en', sa.String(255), nullable=False),
        sa.Column('label_np', sa.String(255)),
        sa.Column('parent_code', sa.String(100)),
        sa.Column('sort_order', sa.Integer, nullable=False, server_default='0'),
        sa.Column('is_active', sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column('is_customised', sa.Boolean, nullable=False, server_default=sa.false()),
        *_timestamps(),
        sa.UniqueConstraint('list_key', 'code', name='uq_option_list_code'),
    )
    op.create_index('ix_option_lists_parent', 'option_lists', ['list_key', 'parent_code'])

    op.create_table(
        'field_provenance',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('projects.id', ondelete='CASCADE')),
        sa.Column('entity_table', sa.String(60), nullable=False),
        sa.Column('entity_id', sa.String(64), nullable=False),
        sa.Column('field_key', sa.String(80), nullable=False),
        sa.Column('provider', sa.String(20), nullable=False),
        sa.Column('channel', sa.String(20), nullable=False),
        sa.Column('submission_id', postgresql.UUID(as_uuid=True)),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('documents.id', ondelete='SET NULL')),
        sa.Column('as_of_ad', sa.Date),
        sa.Column('recorded_by', sa.String(100), nullable=False),
        sa.Column('recorded_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('verified_by', sa.String(100)),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('status', sa.String(20), nullable=False, server_default='unverified'),
        sa.UniqueConstraint('entity_table', 'entity_id', 'field_key', name='uq_field_provenance_value'),
    )
    op.create_index('ix_field_provenance_project_id', 'field_provenance', ['project_id'])

    # Row security as for every other project table (see 033_row_security)
    op.execute("ALTER TABLE field_provenance ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE field_provenance FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY hpms_project_rows ON field_provenance "
               "USING (project_id IS NULL OR hpms_can_see_project(project_id)) "
               "WITH CHECK (project_id IS NULL OR hpms_can_see_project(project_id))")


def downgrade():
    op.drop_table('field_provenance')
    op.drop_table('option_lists')
    op.drop_table('field_definitions')
