"""Companies and their earnings events."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("ticker", sa.String(12), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("isin", sa.String(12), unique=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("country", "ticker", name="uq_companies_country_ticker"),
        sa.CheckConstraint("country IN ('US', 'DE')", name="country"),
    )
    op.create_table(
        "earnings_events",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("period", sa.String(7), nullable=False),
        sa.Column("report_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("eps_estimate", sa.Numeric(14, 4)),
        sa.Column("eps_basis", sa.String(10), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("company_id", "period", name="uq_earnings_events_company_period"),
        sa.CheckConstraint("eps_basis IN ('gaap', 'ifrs', 'adjusted')", name="eps_basis"),
    )
    op.create_index("ix_earnings_events_report_at", "earnings_events", ["report_at"])
