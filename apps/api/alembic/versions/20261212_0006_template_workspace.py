"""черновик правки шаблона ЖК: проект сотрудника с копией модели (D-058)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("zhk_templates") as b:
        b.add_column(sa.Column("workspace_project_id", sa.Uuid(), nullable=True))
        b.create_foreign_key(
            "fk_zhk_templates_workspace_project",
            "projects",
            ["workspace_project_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("zhk_templates") as b:
        b.drop_constraint("fk_zhk_templates_workspace_project", type_="foreignkey")
        b.drop_column("workspace_project_id")
