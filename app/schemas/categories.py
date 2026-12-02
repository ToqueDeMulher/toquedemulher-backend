from pydantic import BaseModel, ConfigDict, Field, field_validator


class CategoryWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    slug: str | None = Field(default=None, max_length=140)
    description: str | None = Field(default=None, max_length=2000)
    parent_id: int | None = None
    image_url: str | None = Field(default=None, max_length=1000)
    sort_order: int = Field(default=0, ge=0)
    active: bool = True

    @field_validator("name", "slug", "description", "image_url")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value


class CategoryUpdate(CategoryWrite):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    sort_order: int | None = Field(default=None, ge=0)
    active: bool | None = None
