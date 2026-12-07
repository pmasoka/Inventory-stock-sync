
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utc_now():
    return datetime.now(timezone.utc)


class StockSyncItem(Base):
    __tablename__ = "stock_sync_items"

    __table_args__ = (
        UniqueConstraint(
            "warehouse_id",
            "chrt_id",
            name="uq_stock_sync_warehouse_chrt",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )

    warehouse_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        index=True,
    )

    run_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("stock_sync_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    chrt_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    nm_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    vendor_code: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    barcode: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    barcodes: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending",
        index=True,
    )

    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )

    last_http_status: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    last_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    last_request: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    last_response: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    last_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    succeeded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
