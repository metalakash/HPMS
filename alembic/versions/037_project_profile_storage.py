"""Storage for the project profile and quarterly loan tracking (docs/FIELD-SCHEMA-DESIGN.md).

New tables: borrowers, project_parties, project_cost_estimates, project_progress_reports, collateral_items,
loan_quarter_actuals, reporting_period_locks, project_attributes. New columns on projects, technical specs,
permits, PPAs, RCOD events, loan accounts and insurance policies. A pending permit has no number yet, a PPA
under negotiation has no number or effective date, and a policy may be recorded without its start date, so
those columns become optional. Every new table that belongs to a project gets the row policy of 033.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '037_project_profile_storage'
down_revision = '036_field_registry'
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)

PROJECT_TABLES = (
    'project_parties', 'project_cost_estimates', 'project_progress_reports', 'collateral_items',
    'loan_quarter_actuals', 'reporting_period_locks', 'project_attributes',
)

NEW_COLUMNS = {
    'projects': [
        ('ward_no', sa.Integer), ('tole', sa.String(255)), ('latitude', sa.Numeric(9, 6)),
        ('longitude', sa.Numeric(9, 6)), ('es_risk_rating', sa.String(20)),
        ('financial_closure_ad', sa.Date), ('financial_closure_bs', sa.String(10)),
        ('construction_start_ad', sa.Date), ('construction_start_bs', sa.String(10)),
    ],
    'project_technical_specs': [
        ('gross_head_m', sa.Numeric(10, 2)), ('design_energy_gwh', sa.Numeric(12, 3)),
        ('estimated_energy_gwh', sa.Numeric(12, 3)), ('river_name', sa.String(255)), ('river_basin', sa.String(255)),
        ('unit_count', sa.Integer), ('transmission_voltage_kv', sa.Numeric(8, 2)),
        ('substation_capacity_mva', sa.Numeric(10, 2)), ('interconnection_point', sa.String(255)),
        ('conveyance_type', sa.String(40)), ('headrace_tunnel_length_m', sa.Numeric(10, 2)),
        ('headrace_tunnel_diameter_m', sa.Numeric(6, 2)), ('penstock_length_m', sa.Numeric(10, 2)),
        ('penstock_diameter_m', sa.Numeric(6, 2)), ('penstock_material', sa.String(40)),
        ('underground_powerhouse', sa.Boolean), ('surge_shaft_present', sa.Boolean),
        ('surge_shaft_height_m', sa.Numeric(8, 2)), ('tailrace_tunnel_length_m', sa.Numeric(10, 2)),
        ('access_tunnel_length_m', sa.Numeric(10, 2)),
    ],
    'project_permits': [('clearance_status', sa.String(30))],
    'ppa_agreements': [
        ('signed_ad', sa.Date), ('signed_bs', sa.String(10)), ('term_years', sa.Integer),
        ('tariff_wet_npr_kwh', sa.Numeric(10, 4)), ('tariff_dry_npr_kwh', sa.Numeric(10, 4)),
    ],
    'rcod_events': [('delay_reason_code', sa.String(40)), ('delay_attributable_to', sa.String(40))],
    'loan_accounts': [
        ('base_rate_pct', sa.Numeric(7, 4)), ('spread_pct', sa.Numeric(7, 4)), ('nrb_classification', sa.String(20)),
        ('first_disbursed_ad', sa.Date), ('tenor_months', sa.Integer), ('moratorium_months', sa.Integer),
    ],
}

NOW_OPTIONAL = [
    ('project_permits', 'permit_number', sa.String(100)),
    ('ppa_agreements', 'agreement_number', sa.String(100)),
    ('ppa_agreements', 'effective_date_ad', sa.Date),
    ('insurance_policies', 'valid_from_ad', sa.Date),
]


def _timestamps():
    return [
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('created_by', sa.String(255)),
        sa.Column('updated_by', sa.String(255)),
    ]


def _project_id(nullable=False):
    return sa.Column('project_id', UUID, sa.ForeignKey('projects.id'), nullable=nullable)


def upgrade():
    op.create_table(
        'borrowers',
        sa.Column('id', UUID, primary_key=True),
        sa.Column('cif', sa.String(50), unique=True),
        sa.Column('company_name', sa.String(255), nullable=False),
        sa.Column('registration_entity', sa.String(30)),
        sa.Column('registration_number', sa.String(100)),
        sa.Column('incorporated_ad', sa.Date), sa.Column('incorporated_bs', sa.String(10)),
        sa.Column('pan_vat_number', sa.String(20)),
        sa.Column('pan_vat_registered_ad', sa.Date), sa.Column('pan_vat_registered_bs', sa.String(10)),
        sa.Column('registered_office_address', sa.String(500)),
        sa.Column('contact_person_name', sa.String(255)),
        sa.Column('contact_person_designation', sa.String(255)),
        sa.Column('contact_email', sa.String(255)),
        sa.Column('contact_phone', sa.String(50)),
        sa.Column('external_rating', sa.String(50)),
        sa.Column('last_kyc_update_ad', sa.Date), sa.Column('last_kyc_update_bs', sa.String(10)),
        sa.Column('data_provenance', sa.String(50), server_default='MANUAL_ENTRY'),
        sa.Column('source_reference', sa.String(255)),
        *_timestamps(),
    )
    op.create_index('ix_borrowers_pan_vat_number', 'borrowers', ['pan_vat_number'])

    op.add_column('projects', sa.Column('borrower_id', UUID, sa.ForeignKey('borrowers.id')))
    op.create_index('ix_projects_borrower_id', 'projects', ['borrower_id'])
    for table, columns in NEW_COLUMNS.items():
        for name, type_ in columns:
            op.add_column(table, sa.Column(name, type_))
    for table, column, type_ in NOW_OPTIONAL:
        op.alter_column(table, column, existing_type=type_, nullable=True)

    op.create_table(
        'project_parties',
        sa.Column('id', UUID, primary_key=True), _project_id(),
        sa.Column('role', sa.String(40), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('contact', sa.String(255)),
        sa.Column('valid_from_ad', sa.Date), sa.Column('valid_to_ad', sa.Date),
        *_timestamps(),
    )
    op.create_index('ix_project_parties_project_id', 'project_parties', ['project_id'])
    op.create_index('ix_project_parties_role', 'project_parties', ['project_id', 'role'])

    op.create_table(
        'project_cost_estimates',
        sa.Column('id', UUID, primary_key=True), _project_id(),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('total_cost_npr', sa.Numeric(20, 4)),
        sa.Column('debt_npr', sa.Numeric(20, 4)),
        sa.Column('equity_npr', sa.Numeric(20, 4)),
        sa.Column('reason_code', sa.String(40)),
        sa.Column('as_of_ad', sa.Date), sa.Column('as_of_bs', sa.String(10)),
        sa.Column('data_provenance', sa.String(50), server_default='MANUAL_ENTRY'),
        sa.Column('source_reference', sa.String(255)),
        *_timestamps(),
    )
    op.create_index('ix_project_cost_estimates_project_id', 'project_cost_estimates', ['project_id'])
    op.create_index('ix_project_cost_estimates_kind', 'project_cost_estimates', ['project_id', 'kind'])

    op.create_table(
        'project_progress_reports',
        sa.Column('id', UUID, primary_key=True), _project_id(),
        sa.Column('as_of_ad', sa.Date, nullable=False), sa.Column('as_of_bs', sa.String(10)),
        sa.Column('physical_progress_pct', sa.Numeric(5, 2)),
        sa.Column('financial_progress_pct', sa.Numeric(5, 2)),
        sa.Column('source_reference', sa.String(255)),
        *_timestamps(),
        sa.UniqueConstraint('project_id', 'as_of_ad', name='uq_project_progress_date'),
    )
    op.create_index('ix_project_progress_reports_project_id', 'project_progress_reports', ['project_id'])

    op.create_table(
        'collateral_items',
        sa.Column('id', UUID, primary_key=True), _project_id(),
        sa.Column('collateral_type', sa.String(60), nullable=False),
        sa.Column('description', sa.Text),
        sa.Column('value_npr', sa.Numeric(20, 4)),
        sa.Column('valued_ad', sa.Date), sa.Column('valued_bs', sa.String(10)),
        sa.Column('valuer', sa.String(255)),
        *_timestamps(),
    )
    op.create_index('ix_collateral_items_project_id', 'collateral_items', ['project_id'])
    op.add_column('insurance_policies', sa.Column(
        'collateral_item_id', UUID, sa.ForeignKey('collateral_items.id', ondelete='SET NULL')))

    op.create_table(
        'loan_quarter_actuals',
        sa.Column('id', UUID, primary_key=True), _project_id(),
        sa.Column('fiscal_year', sa.String(7), nullable=False),
        sa.Column('quarter', sa.Integer, nullable=False),
        sa.Column('period_end_ad', sa.Date, nullable=False), sa.Column('period_end_bs', sa.String(10)),
        *[sa.Column(name, sa.Numeric(20, 4), nullable=False, server_default='0') for name in (
            'prior_disbursement', 'additional_sanction', 'opening_outstanding', 'disbursement', 'repayment')],
        sa.Column('calculated', postgresql.JSONB),
        sa.Column('data_provenance', sa.String(50), server_default='MANUAL_ENTRY'),
        sa.Column('source_reference', sa.String(255)),
        *_timestamps(),
        sa.UniqueConstraint('project_id', 'period_end_ad', name='uq_loan_quarter_actual'),
    )
    op.create_index('ix_loan_quarter_actuals_project_id', 'loan_quarter_actuals', ['project_id'])

    op.create_table(
        'reporting_period_locks',
        sa.Column('id', UUID, primary_key=True),
        sa.Column('scope', sa.String(40), nullable=False),
        sa.Column('period_end_ad', sa.Date, nullable=False),
        _project_id(nullable=True),
        sa.Column('locked_by', sa.String(100), nullable=False),
        sa.Column('locked_at', sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint('scope', 'period_end_ad', 'project_id', name='uq_reporting_period_lock'),
    )
    op.create_index('ix_reporting_period_locks_project_id', 'reporting_period_locks', ['project_id'])

    op.create_table(
        'project_attributes',
        sa.Column('id', UUID, primary_key=True), _project_id(),
        sa.Column('field_key', sa.String(80), sa.ForeignKey('field_definitions.field_key'), nullable=False),
        sa.Column('value', postgresql.JSONB),
        *_timestamps(),
        sa.UniqueConstraint('project_id', 'field_key', name='uq_project_attribute'),
    )
    op.create_index('ix_project_attributes_project_id', 'project_attributes', ['project_id'])

    for table in PROJECT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY hpms_project_rows ON {table} "
                   f"USING (project_id IS NULL OR hpms_can_see_project(project_id)) "
                   f"WITH CHECK (project_id IS NULL OR hpms_can_see_project(project_id))")


def downgrade():
    for table in reversed(PROJECT_TABLES):
        if table != 'collateral_items':
            op.drop_table(table)
    op.drop_column('insurance_policies', 'collateral_item_id')
    op.drop_table('collateral_items')
    # Rows written while these were optional would block the downgrade; that is intended
    for table, column, type_ in NOW_OPTIONAL:
        op.alter_column(table, column, existing_type=type_, nullable=False)
    for table, columns in NEW_COLUMNS.items():
        for name, _ in columns:
            op.drop_column(table, name)
    op.drop_index('ix_projects_borrower_id', 'projects')
    op.drop_column('projects', 'borrower_id')
    op.drop_table('borrowers')
