import sqlalchemy as sa
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def pk() -> sa.Column:
    return sa.Column("id", sa.Uuid(), primary_key=True)


def timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    ]


def enum_column(name: str, values: tuple[str, ...]) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=False, length=32)


EMPLOYMENT_STATUS = ("active", "on_leave", "probation", "suspended", "terminated", "retired")
EMPLOYMENT_TYPE = ("full_time", "part_time", "contract", "intern")
PROFICIENCY = ("beginner", "intermediate", "advanced", "expert")
LEAVE_STATUS = ("pending", "approved", "rejected", "cancelled")
ENROLLMENT_STATUS = ("enrolled", "in_progress", "completed", "failed")
POLICY_STATUS = ("draft", "active", "archived")
INGESTION_STATUS = ("pending", "running", "completed", "failed")


def upgrade() -> None:
    op.create_table(
        "departments",
        pk(),
        *timestamps(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("cost_center", sa.String(64), nullable=True),
        sa.Column(
            "parent_department_id",
            sa.Uuid(),
            sa.ForeignKey("departments.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_departments_code", "departments", ["code"], unique=True)

    op.create_table(
        "locations",
        pk(),
        *timestamps(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("city", sa.String(80), nullable=False),
        sa.Column("country", sa.String(80), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )

    op.create_table(
        "positions",
        pk(),
        *timestamps(),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("level", sa.String(32), nullable=True),
        sa.Column(
            "department_id",
            sa.Uuid(),
            sa.ForeignKey("departments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_positions_code", "positions", ["code"], unique=True)

    op.create_table(
        "employees",
        pk(),
        *timestamps(),
        sa.Column("employee_number", sa.String(32), nullable=False),
        sa.Column("first_name", sa.String(80), nullable=False),
        sa.Column("last_name", sa.String(80), nullable=False),
        sa.Column("email", sa.String(180), nullable=False),
        sa.Column("hire_date", sa.Date(), nullable=False),
        sa.Column("termination_date", sa.Date(), nullable=True),
        sa.Column(
            "employment_status",
            enum_column("employment_status", EMPLOYMENT_STATUS),
            nullable=False,
        ),
        sa.Column(
            "employment_type",
            enum_column("employment_type", EMPLOYMENT_TYPE),
            nullable=False,
        ),
        sa.Column(
            "department_id",
            sa.Uuid(),
            sa.ForeignKey("departments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "position_id",
            sa.Uuid(),
            sa.ForeignKey("positions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "location_id",
            sa.Uuid(),
            sa.ForeignKey("locations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "manager_id",
            sa.Uuid(),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_employees_employee_number", "employees", ["employee_number"], unique=True)
    op.create_index("ix_employees_email", "employees", ["email"], unique=True)
    op.create_index("ix_employees_employment_status", "employees", ["employment_status"])
    op.create_index(
        "ix_employees_department_status",
        "employees",
        ["department_id", "employment_status"],
    )
    op.create_index("ix_employees_position", "employees", ["position_id"])

    op.create_table(
        "employee_status_history",
        pk(),
        *timestamps(),
        sa.Column(
            "employee_id",
            sa.Uuid(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "status",
            enum_column("employment_status", EMPLOYMENT_STATUS),
            nullable=False,
        ),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(240), nullable=True),
    )
    op.create_index(
        "ix_employee_status_history_employee_id",
        "employee_status_history",
        ["employee_id"],
    )

    op.create_table(
        "compensation_records",
        pk(),
        *timestamps(),
        sa.Column(
            "employee_id",
            sa.Uuid(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("annual_salary", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
    )
    op.create_index(
        "ix_compensation_records_employee_id",
        "compensation_records",
        ["employee_id"],
    )

    op.create_table(
        "skills",
        pk(),
        *timestamps(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("category", sa.String(80), nullable=True),
    )
    op.create_index("ix_skills_name", "skills", ["name"], unique=True)

    op.create_table(
        "employee_skills",
        sa.Column(
            "employee_id",
            sa.Uuid(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "skill_id",
            sa.Uuid(),
            sa.ForeignKey("skills.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "proficiency",
            enum_column("proficiency_level", PROFICIENCY),
            nullable=False,
        ),
        sa.Column("years_experience", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.UniqueConstraint("employee_id", "skill_id", name="uq_employee_skill"),
    )
    op.create_index("ix_employee_skills_skill", "employee_skills", ["skill_id", "proficiency"])

    op.create_table(
        "certifications",
        pk(),
        *timestamps(),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("issuing_body", sa.String(160), nullable=False),
        sa.Column("validity_months", sa.Integer(), nullable=True),
    )
    op.create_index("ix_certifications_name", "certifications", ["name"], unique=True)

    op.create_table(
        "employee_certifications",
        pk(),
        *timestamps(),
        sa.Column(
            "employee_id",
            sa.Uuid(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "certification_id",
            sa.Uuid(),
            sa.ForeignKey("certifications.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("issued_on", sa.Date(), nullable=False),
        sa.Column("expires_on", sa.Date(), nullable=False),
        sa.Column("credential_id", sa.String(120), nullable=True),
        sa.UniqueConstraint(
            "employee_id", "certification_id", "issued_on", name="uq_employee_cert"
        ),
    )
    op.create_index(
        "ix_employee_certifications_employee_id",
        "employee_certifications",
        ["employee_id"],
    )
    op.create_index(
        "ix_employee_certifications_expiry",
        "employee_certifications",
        ["expires_on"],
    )

    op.create_table(
        "leave_types",
        pk(),
        *timestamps(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("is_paid", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("default_days", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_leave_types_name", "leave_types", ["name"], unique=True)
    op.create_index("ix_leave_types_code", "leave_types", ["code"], unique=True)

    op.create_table(
        "leave_balances",
        sa.Column(
            "employee_id",
            sa.Uuid(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "leave_type_id",
            sa.Uuid(),
            sa.ForeignKey("leave_types.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("year", sa.Integer(), primary_key=True),
        sa.Column("allocated_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("used_days", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("employee_id", "leave_type_id", "year", name="uq_leave_balance"),
    )

    op.create_table(
        "leave_requests",
        pk(),
        *timestamps(),
        sa.Column(
            "employee_id",
            sa.Uuid(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "leave_type_id",
            sa.Uuid(),
            sa.ForeignKey("leave_types.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column(
            "status",
            enum_column("leave_status", LEAVE_STATUS),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "approved_by",
            sa.Uuid(),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_leave_requests_employee_id", "leave_requests", ["employee_id"])
    op.create_index("ix_leave_requests_dates", "leave_requests", ["start_date", "end_date"])
    op.create_index("ix_leave_requests_status", "leave_requests", ["status"])

    op.create_table(
        "training_programs",
        pk(),
        *timestamps(),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("provider", sa.String(160), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("duration_hours", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_training_programs_title", "training_programs", ["title"], unique=True)

    op.create_table(
        "training_enrollments",
        pk(),
        *timestamps(),
        sa.Column(
            "employee_id",
            sa.Uuid(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "program_id",
            sa.Uuid(),
            sa.ForeignKey("training_programs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("enrolled_on", sa.Date(), nullable=False),
        sa.Column("completed_on", sa.Date(), nullable=True),
        sa.Column(
            "status",
            enum_column("enrollment_status", ENROLLMENT_STATUS),
            nullable=False,
        ),
        sa.Column("score", sa.Float(), nullable=True),
    )
    op.create_index(
        "ix_training_enrollments_employee_id",
        "training_enrollments",
        ["employee_id"],
    )
    op.create_index(
        "ix_training_enrollments_program",
        "training_enrollments",
        ["program_id", "status"],
    )

    op.create_table(
        "hr_policies",
        pk(),
        *timestamps(),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("version", sa.String(32), nullable=False, server_default="1.0"),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column(
            "status",
            enum_column("policy_status", POLICY_STATUS),
            nullable=False,
            server_default="active",
        ),
        sa.Column("source_uri", sa.String(512), nullable=True),
        sa.Column("content_hash", sa.String(64), nullable=False),
    )
    op.create_index("ix_hr_policies_category", "hr_policies", ["category"])
    op.create_index("ix_hr_policies_content_hash", "hr_policies", ["content_hash"])

    op.create_table(
        "policy_chunks",
        pk(),
        *timestamps(),
        sa.Column(
            "policy_id",
            sa.Uuid(),
            sa.ForeignKey("hr_policies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("section_heading", sa.String(200), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_policy_chunks_policy_id", "policy_chunks", ["policy_id"])
    op.create_index("ix_policy_chunks_policy_index", "policy_chunks", ["policy_id", "chunk_index"])

    op.create_table(
        "ingestion_jobs",
        pk(),
        *timestamps(),
        sa.Column("source_uri", sa.String(512), nullable=False),
        sa.Column(
            "status",
            enum_column("ingestion_status", INGESTION_STATUS),
            nullable=False,
        ),
        sa.Column("chunks_written", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("actor", sa.String(120), nullable=True),
    )

    op.create_table(
        "turnover_records",
        pk(),
        *timestamps(),
        sa.Column(
            "department_id",
            sa.Uuid(),
            sa.ForeignKey("departments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("headcount_start", sa.Integer(), nullable=False),
        sa.Column("headcount_end", sa.Integer(), nullable=False),
        sa.Column("departures", sa.Integer(), nullable=False),
        sa.Column("hires", sa.Integer(), nullable=False),
    )
    op.create_index(
        "ix_turnover_department_period",
        "turnover_records",
        ["department_id", "period_start"],
    )

    op.create_table(
        "audit_logs",
        pk(),
        *timestamps(),
        sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("action", sa.String(120), nullable=False),
        sa.Column("resource_type", sa.String(80), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    for table in (
        "audit_logs",
        "turnover_records",
        "ingestion_jobs",
        "policy_chunks",
        "hr_policies",
        "training_enrollments",
        "training_programs",
        "leave_requests",
        "leave_balances",
        "leave_types",
        "employee_certifications",
        "certifications",
        "employee_skills",
        "skills",
        "compensation_records",
        "employee_status_history",
        "employees",
        "positions",
        "locations",
        "departments",
    ):
        op.drop_table(table)
