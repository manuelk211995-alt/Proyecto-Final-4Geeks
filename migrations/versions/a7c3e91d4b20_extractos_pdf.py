"""extractos bancarios en PDF: tablas statements y transactions

Revision ID: a7c3e91d4b20
Revises: bbcead47a2a2
Create Date: 2026-11-23 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a7c3e91d4b20'
down_revision = 'bbcead47a2a2'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'statements',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('file_hash', sa.String(length=64), nullable=False),
        sa.Column('file_name', sa.String(length=255), nullable=True),
        sa.Column('bank_name', sa.String(length=80), nullable=True),
        sa.Column('period_start', sa.Date(), nullable=True),
        sa.Column('period_end', sa.Date(), nullable=True),
        sa.Column('opening_balance', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('closing_balance', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('reconciliation_status', sa.String(length=20), nullable=False),
        sa.Column('difference', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'file_hash', name='uq_statement_user_hash'),
    )
    op.create_table(
        'transactions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('statement_id', sa.Integer(), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('description', sa.String(length=255), nullable=False),
        sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.ForeignKeyConstraint(['statement_id'], ['statements.id']),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade():
    op.drop_table('transactions')
    op.drop_table('statements')
