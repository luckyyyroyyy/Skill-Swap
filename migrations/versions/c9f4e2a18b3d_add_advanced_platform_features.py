"""add_advanced_platform_features

Revision ID: c9f4e2a18b3d
Revises: a730815c2d7e
Create Date: 2026-12-07 14:50:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision = "c9f4e2a18b3d"
down_revision = "a730815c2d7e"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = inspector.get_table_names()

    # User updates
    user_cols = [c["name"] for c in inspector.get_columns("user")]
    with op.batch_alter_table("user", schema=None) as batch_op:
        if "github_stats_json" not in user_cols:
            batch_op.add_column(sa.Column("github_stats_json", sa.Text(), nullable=True))

    # Skill updates
    skill_cols = [c["name"] for c in inspector.get_columns("skill")]
    with op.batch_alter_table("skill", schema=None) as batch_op:
        if "is_verified" not in skill_cols:
            batch_op.add_column(sa.Column("is_verified", sa.Boolean(), nullable=True, server_default=sa.text("0")))
        if "verified_score" not in skill_cols:
            batch_op.add_column(sa.Column("verified_score", sa.Integer(), nullable=True))

    # SwapRequest updates
    swap_cols = [c["name"] for c in inspector.get_columns("swap_request")]
    with op.batch_alter_table("swap_request", schema=None) as batch_op:
        if "sender_confirmed" not in swap_cols:
            batch_op.add_column(sa.Column("sender_confirmed", sa.Boolean(), nullable=True, server_default=sa.text("0")))
        if "receiver_confirmed" not in swap_cols:
            batch_op.add_column(sa.Column("receiver_confirmed", sa.Boolean(), nullable=True, server_default=sa.text("0")))
        if "sandbox_code" not in swap_cols:
            batch_op.add_column(sa.Column("sandbox_code", sa.Text(), nullable=True))
        if "sandbox_language" not in swap_cols:
            batch_op.add_column(sa.Column("sandbox_language", sa.String(length=30), nullable=True))
        if "whiteboard_data" not in swap_cols:
            batch_op.add_column(sa.Column("whiteboard_data", sa.Text(), nullable=True))
        if "syllabus_json" not in swap_cols:
            batch_op.add_column(sa.Column("syllabus_json", sa.Text(), nullable=True))

    # Review updates
    review_cols = [c["name"] for c in inspector.get_columns("review")]
    with op.batch_alter_table("review", schema=None) as batch_op:
        for col_name in ("clarity_rating", "practicality_rating", "communication_rating", "punctuality_rating"):
            if col_name not in review_cols:
                batch_op.add_column(sa.Column(col_name, sa.Integer(), nullable=True, server_default="5"))

    # New tables
    if "swap_ring" not in tables:
        op.create_table(
            "swap_ring",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(length=160), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=True),
            sa.Column("synergy_score", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )

    if "swap_ring_member" not in tables:
        op.create_table(
            "swap_ring_member",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("ring_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("teaches_skill", sa.String(length=100), nullable=False),
            sa.Column("learns_skill", sa.String(length=100), nullable=False),
            sa.Column("teaches_to_user_id", sa.Integer(), nullable=False),
            sa.Column("learns_from_user_id", sa.Integer(), nullable=False),
            sa.Column("accepted", sa.Boolean(), nullable=True),
            sa.Column("confirmed_complete", sa.Boolean(), nullable=True),
            sa.ForeignKeyConstraint(["learns_from_user_id"], ["user.id"]),
            sa.ForeignKeyConstraint(["ring_id"], ["swap_ring.id"]),
            sa.ForeignKeyConstraint(["teaches_to_user_id"], ["user.id"]),
            sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    if "credit_transaction" not in tables:
        op.create_table(
            "credit_transaction",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("amount", sa.Integer(), nullable=False),
            sa.Column("tx_type", sa.String(length=30), nullable=False),
            sa.Column("description", sa.String(length=255), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    if "skill_bounty" not in tables:
        op.create_table(
            "skill_bounty",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("creator_id", sa.Integer(), nullable=False),
            sa.Column("claimer_id", sa.Integer(), nullable=True),
            sa.Column("title", sa.String(length=150), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=True),
            sa.Column("reward_credits", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["claimer_id"], ["user.id"]),
            sa.ForeignKeyConstraint(["creator_id"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    if "skill_assessment" not in tables:
        op.create_table(
            "skill_assessment",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("skill_id", sa.Integer(), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=False),
            sa.Column("score", sa.Integer(), nullable=False),
            sa.Column("total_questions", sa.Integer(), nullable=False),
            sa.Column("passed", sa.Boolean(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["skill_id"], ["skill.id"]),
            sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    if "workshop" not in tables:
        op.create_table(
            "workshop",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("host_id", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(length=150), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=True),
            sa.Column("scheduled_at", sa.DateTime(), nullable=False),
            sa.Column("duration_minutes", sa.Integer(), nullable=True),
            sa.Column("max_seats", sa.Integer(), nullable=True),
            sa.Column("credit_cost", sa.Integer(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=True),
            sa.Column("room_code", sa.String(length=80), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["host_id"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    if "workshop_enrollment" not in tables:
        op.create_table(
            "workshop_enrollment",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("workshop_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("credits_paid", sa.Integer(), nullable=True),
            sa.Column("joined_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
            sa.ForeignKeyConstraint(["workshop_id"], ["workshop.id"]),
            sa.PrimaryKeyConstraint("id"),
        )


def downgrade():
    for tbl in (
        "workshop_enrollment",
        "workshop",
        "skill_assessment",
        "skill_bounty",
        "credit_transaction",
        "swap_ring_member",
        "swap_ring",
    ):
        op.drop_table(tbl)
