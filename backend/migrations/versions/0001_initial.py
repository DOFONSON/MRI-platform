""" initial """

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('organizations',
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name')
    )
    op.create_table('users',
        sa.Column('email', sa.String(length=254), nullable=False),
        sa.Column('password_hash', sa.Text(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email')
    )
    op.create_table('access_grants',
        sa.Column('client_id', sa.String(length=36), nullable=False),
        sa.Column('psychologist_id', sa.String(length=36), nullable=False),
        sa.Column('permissions', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['client_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['psychologist_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('access_grants', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_access_grants_client_id'), ['client_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_access_grants_psychologist_id'), ['psychologist_id'], unique=False)
        batch_op.create_index('one_active_grant', ['client_id', 'psychologist_id'], unique=True, postgresql_where=sa.text('revoked_at IS NULL'), sqlite_where=sa.text('revoked_at IS NULL'))

    op.create_table('audit_events',
        sa.Column('actor_id', sa.String(length=36), nullable=True),
        sa.Column('action', sa.String(length=60), nullable=False),
        sa.Column('target_id', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('audit_events', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_audit_events_actor_id'), ['actor_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_audit_events_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_audit_events_target_id'), ['target_id'], unique=False)

    op.create_table('mri_studies',
        sa.Column('client_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('file_key', sa.Text(), nullable=False),
        sa.Column('info', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['client_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('mri_studies', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_mri_studies_client_id'), ['client_id'], unique=False)

    op.create_table('organization_memberships',
        sa.Column('psychologist_id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('joined_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
        sa.ForeignKeyConstraint(['psychologist_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('psychologist_id', 'organization_id')
    )
    op.create_table('profiles',
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('details', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('sessions',
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('token_hash')
    )
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_sessions_expires_at'), ['expires_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_sessions_user_id'), ['user_id'], unique=False)

    op.create_table('data_transfers',
        sa.Column('target_grant_id', sa.String(length=36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['target_grant_id'], ['access_grants.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('data_transfers', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_data_transfers_target_grant_id'), ['target_grant_id'], unique=False)

    op.create_table('messages',
        sa.Column('grant_id', sa.String(length=36), nullable=False),
        sa.Column('sender_id', sa.String(length=36), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('sent_at', sa.DateTime(), nullable=False),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['grant_id'], ['access_grants.id'], ),
        sa.ForeignKeyConstraint(['sender_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_messages_grant_id'), ['grant_id'], unique=False)

    op.create_table('processing_jobs',
        sa.Column('study_id', sa.String(length=36), nullable=False),
        sa.Column('grant_id', sa.String(length=36), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.Column('lease_until', sa.DateTime(), nullable=True),
        sa.Column('lease_token', sa.String(length=36), nullable=True),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['grant_id'], ['access_grants.id'], ),
        sa.ForeignKeyConstraint(['study_id'], ['mri_studies.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('processing_jobs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_processing_jobs_grant_id'), ['grant_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_processing_jobs_lease_until'), ['lease_until'], unique=False)
        batch_op.create_index(batch_op.f('ix_processing_jobs_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_processing_jobs_study_id'), ['study_id'], unique=False)
        batch_op.create_index('one_active_job_per_grant', ['study_id', 'grant_id'], unique=True, postgresql_where=sa.text("status IN ('queued','running')"), sqlite_where=sa.text("status IN ('queued','running')"))

    op.create_table('psychologist_reports',
        sa.Column('grant_id', sa.String(length=36), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('processing_results', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('test_results', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('published_at', sa.DateTime(), nullable=True),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['grant_id'], ['access_grants.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('psychologist_reports', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_psychologist_reports_grant_id'), ['grant_id'], unique=False)

    op.create_table('test_assignments',
        sa.Column('grant_id', sa.String(length=36), nullable=False),
        sa.Column('due_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['grant_id'], ['access_grants.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('test_assignments', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_test_assignments_grant_id'), ['grant_id'], unique=False)

    op.create_table('assignment_tests',
        sa.Column('assignment_id', sa.String(length=36), nullable=False),
        sa.Column('code', sa.String(length=40), nullable=False),
        sa.Column('version', sa.String(length=12), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('trials', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['assignment_id'], ['test_assignments.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('assignment_id', 'position')
    )
    with op.batch_alter_table('assignment_tests', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_assignment_tests_assignment_id'), ['assignment_id'], unique=False)

    op.create_table('processing_job_methods',
        sa.Column('job_id', sa.String(length=36), nullable=False),
        sa.Column('method', sa.String(length=40), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['job_id'], ['processing_jobs.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('job_id', 'method'),
        sa.UniqueConstraint('job_id', 'position')
    )
    with op.batch_alter_table('processing_job_methods', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_processing_job_methods_job_id'), ['job_id'], unique=False)

    op.create_table('processing_results',
        sa.Column('step_id', sa.String(length=36), nullable=False),
        sa.Column('files', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('metrics', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['step_id'], ['processing_job_methods.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('step_id')
    )
    op.create_table('test_results',
        sa.Column('test_id', sa.String(length=36), nullable=False),
        sa.Column('answers', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('metrics', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('completed_at', sa.DateTime(), nullable=False),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(['test_id'], ['assignment_tests.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('test_id')
    )
    op.create_table('transfer_items',
        sa.Column('transfer_id', sa.String(length=36), nullable=False),
        sa.Column('study_id', sa.String(length=36), nullable=True),
        sa.Column('processing_result_id', sa.String(length=36), nullable=True),
        sa.Column('test_result_id', sa.String(length=36), nullable=True),
        sa.Column('report_id', sa.String(length=36), nullable=True),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.CheckConstraint('(CASE WHEN study_id IS NULL THEN 0 ELSE 1 END + CASE WHEN processing_result_id IS NULL THEN 0 ELSE 1 END + CASE WHEN test_result_id IS NULL THEN 0 ELSE 1 END + CASE WHEN report_id IS NULL THEN 0 ELSE 1 END) = 1', name='exactly_one_transfer_material'),
        sa.ForeignKeyConstraint(['processing_result_id'], ['processing_results.id'], ),
        sa.ForeignKeyConstraint(['report_id'], ['psychologist_reports.id'], ),
        sa.ForeignKeyConstraint(['study_id'], ['mri_studies.id'], ),
        sa.ForeignKeyConstraint(['test_result_id'], ['test_results.id'], ),
        sa.ForeignKeyConstraint(['transfer_id'], ['data_transfers.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('transfer_items', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_transfer_items_processing_result_id'), ['processing_result_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_transfer_items_report_id'), ['report_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_transfer_items_study_id'), ['study_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_transfer_items_test_result_id'), ['test_result_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_transfer_items_transfer_id'), ['transfer_id'], unique=False)



def downgrade():
    with op.batch_alter_table('transfer_items', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_transfer_items_transfer_id'))
        batch_op.drop_index(batch_op.f('ix_transfer_items_test_result_id'))
        batch_op.drop_index(batch_op.f('ix_transfer_items_study_id'))
        batch_op.drop_index(batch_op.f('ix_transfer_items_report_id'))
        batch_op.drop_index(batch_op.f('ix_transfer_items_processing_result_id'))

    op.drop_table('transfer_items')
    op.drop_table('test_results')
    op.drop_table('processing_results')
    with op.batch_alter_table('processing_job_methods', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_processing_job_methods_job_id'))

    op.drop_table('processing_job_methods')
    with op.batch_alter_table('assignment_tests', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_assignment_tests_assignment_id'))

    op.drop_table('assignment_tests')
    with op.batch_alter_table('test_assignments', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_test_assignments_grant_id'))

    op.drop_table('test_assignments')
    with op.batch_alter_table('psychologist_reports', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_psychologist_reports_grant_id'))

    op.drop_table('psychologist_reports')
    with op.batch_alter_table('processing_jobs', schema=None) as batch_op:
        batch_op.drop_index('one_active_job_per_grant', postgresql_where=sa.text("status IN ('queued','running')"), sqlite_where=sa.text("status IN ('queued','running')"))
        batch_op.drop_index(batch_op.f('ix_processing_jobs_study_id'))
        batch_op.drop_index(batch_op.f('ix_processing_jobs_status'))
        batch_op.drop_index(batch_op.f('ix_processing_jobs_lease_until'))
        batch_op.drop_index(batch_op.f('ix_processing_jobs_grant_id'))

    op.drop_table('processing_jobs')
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_messages_grant_id'))

    op.drop_table('messages')
    with op.batch_alter_table('data_transfers', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_data_transfers_target_grant_id'))

    op.drop_table('data_transfers')
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_sessions_user_id'))
        batch_op.drop_index(batch_op.f('ix_sessions_expires_at'))

    op.drop_table('sessions')
    op.drop_table('profiles')
    op.drop_table('organization_memberships')
    with op.batch_alter_table('mri_studies', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_mri_studies_client_id'))

    op.drop_table('mri_studies')
    with op.batch_alter_table('audit_events', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_audit_events_target_id'))
        batch_op.drop_index(batch_op.f('ix_audit_events_created_at'))
        batch_op.drop_index(batch_op.f('ix_audit_events_actor_id'))

    op.drop_table('audit_events')
    with op.batch_alter_table('access_grants', schema=None) as batch_op:
        batch_op.drop_index('one_active_grant', postgresql_where=sa.text('revoked_at IS NULL'), sqlite_where=sa.text('revoked_at IS NULL'))
        batch_op.drop_index(batch_op.f('ix_access_grants_psychologist_id'))
        batch_op.drop_index(batch_op.f('ix_access_grants_client_id'))

    op.drop_table('access_grants')
    op.drop_table('users')
    op.drop_table('organizations')

