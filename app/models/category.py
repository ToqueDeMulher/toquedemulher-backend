from datetime import datetime

from sqlmodel import Field, Relationship, SQLModel

from app.core.time import utc_now
from app.models.categoryProductLink import CategoryProductLink


class Category(SQLModel, table=True):
    __tablename__ = "category"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, max_length=120)
    slug: str = Field(index=True, unique=True, max_length=140)
    description: str | None = Field(default=None, max_length=2000)
    parent_id: int | None = Field(default=None, foreign_key="category.id", index=True)
    image_url: str | None = Field(default=None, max_length=1000)
    sort_order: int = Field(default=0, ge=0, index=True)
    active: bool = Field(default=True, index=True)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    products: list["Product"] = Relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="categories",
        link_model=CategoryProductLink,
    )
