"""add an optional display name to users

Revision ID: 7a1c4e2b9d05
Revises: 5d2f8a91c3b7
Create Date: 2026-12-03 10:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "7a1c4e2b9d05"
down_revision: Union[str, Sequence[str], None] = "5d2f8a91c3b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("users", sa.Column("display_name", sa.String(length=60), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "display_name")
