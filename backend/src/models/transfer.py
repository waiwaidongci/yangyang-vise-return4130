from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.config.database import Base


class Transfer(Base):
    __tablename__ = 'transfer_orders'
    __table_args__ = (UniqueConstraint('dataset_id', 'order_no'),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey('datasets.id'), index=True)
    order_no: Mapped[str] = mapped_column(String(64))
    from_vise: Mapped[str] = mapped_column(String(64))
    to_vise: Mapped[str] = mapped_column(String(64))
    to_family: Mapped[str] = mapped_column(String(64))
    effective_date: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(16), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey('accounts.id'))
    created_at: Mapped[str] = mapped_column(String(32))
    posted_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
