"""Homepage carousel content, edited as private drafts and published explicitly."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Column, DateTime, String, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.core.time import utc_now


class BannerRevision(SQLModel, table=True):
    __tablename__ = "banner_revision"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'published', 'archived')",
            name="ck_banner_revision_status",
        ),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    status: str = Field(default="draft", sa_column=Column(String(16), nullable=False, index=True))
    created_at: datetime = Field(
        default_factory=utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
    updated_at: datetime = Field(
        default_factory=utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
    published_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True))


class BannerSlide(SQLModel, table=True):
    __tablename__ = "banner_slide"
    __table_args__ = (
        CheckConstraint("sort_order >= 1", name="ck_banner_slide_sort_order"),
        UniqueConstraint("revision_id", "sort_order", name="uq_banner_slide_revision_order"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    revision_id: UUID = Field(foreign_key="banner_revision.id", index=True)
    # Stable identity of a banner across revisions, so the editor can tell
    # which draft entries are already live, changed or new.
    banner_key: UUID = Field(default_factory=uuid4, index=True)
    title: str = Field(max_length=80)
    subtitle: str | None = Field(default=None, max_length=160)
    button_label: str = Field(max_length=40)
    destination: str = Field(max_length=500)
    alt_text: str = Field(max_length=200)
    desktop_image_url: str = Field(max_length=1000, foreign_key="banner_asset.public_url")
    mobile_image_url: str | None = Field(default=None, max_length=1000,
                                         foreign_key="banner_asset.public_url")
    active: bool = Field(default=True, nullable=False)
    sort_order: int = Field(ge=1)


class BannerAsset(SQLModel, table=True):
    """Every image uploaded through the API. Slides may only use registered assets."""

    __tablename__ = "banner_asset"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    storage_path: str = Field(max_length=500, unique=True)
    public_url: str = Field(max_length=1000, unique=True, index=True)
    content_type: str = Field(max_length=40)
    size_bytes: int
    width: int
    height: int
    variant: str = Field(max_length=16)
    created_at: datetime = Field(
        default_factory=utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
