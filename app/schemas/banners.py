from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.announcements import validate_internal_destination

MAX_BANNERS = 8


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    return value or None


class BannerSlideInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    banner_key: UUID | None = None
    title: str = Field(min_length=1, max_length=80)
    subtitle: str | None = Field(default=None, max_length=160)
    button_label: str = Field(min_length=1, max_length=40)
    destination: str = Field(min_length=1, max_length=500)
    alt_text: str = Field(min_length=1, max_length=200)
    desktop_image_url: str = Field(min_length=1, max_length=1000)
    mobile_image_url: str | None = Field(default=None, max_length=1000)
    active: bool = True
    sort_order: int = Field(ge=1)

    @field_validator("title", "button_label", "alt_text", mode="before")
    @classmethod
    def required_text(cls, value):
        cleaned = _clean(value) if isinstance(value, str) else value
        if cleaned is None:
            raise ValueError("Preencha este campo")
        return cleaned

    @field_validator("subtitle", "mobile_image_url", mode="before")
    @classmethod
    def optional_text(cls, value):
        return _clean(value) if isinstance(value, str) else value

    @field_validator("destination")
    @classmethod
    def safe_destination(cls, value: str) -> str:
        return validate_internal_destination(value)


class BannerDraftUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slides: list[BannerSlideInput] = Field(max_length=MAX_BANNERS)

    @model_validator(mode="after")
    def unique_order_and_keys(self):
        orders = [slide.sort_order for slide in self.slides]
        if sorted(orders) != list(range(1, len(orders) + 1)):
            raise ValueError("As posições devem ser sequenciais, começando em 1")
        keys = [slide.banner_key for slide in self.slides if slide.banner_key]
        if len(keys) != len(set(keys)):
            raise ValueError("Cada banner deve aparecer uma única vez")
        return self


class BannerSlideResponse(BaseModel):
    id: UUID
    banner_key: UUID
    title: str
    subtitle: str | None
    button_label: str
    destination: str
    alt_text: str
    desktop_image_url: str
    mobile_image_url: str | None
    active: bool
    sort_order: int


class BannerRevisionResponse(BaseModel):
    id: UUID
    status: str
    updated_at: datetime
    published_at: datetime | None
    slides: list[BannerSlideResponse]
    # The live revision, so the editor can mark published, changed and new banners.
    published: "PublishedBannerSummary | None" = None
    has_unpublished_changes: bool = False


class PublishedBannerSummary(BaseModel):
    published_at: datetime | None
    slides: list[BannerSlideResponse]


class PublicBannerSlide(BaseModel):
    id: str
    title: str
    subtitle: str | None
    button_label: str
    destination: str
    alt_text: str
    desktop_image_url: str
    mobile_image_url: str | None
    sort_order: int


class PublicBannersResponse(BaseModel):
    # "fallback" tells the storefront to keep its built-in campaigns.
    source: str
    slides: list[PublicBannerSlide]


class BannerAssetResponse(BaseModel):
    id: UUID
    url: str
    width: int
    height: int
    size_bytes: int
    content_type: str
    variant: str
    created_at: datetime
    in_use: bool = False


class BannerCleanupResponse(BaseModel):
    deleted: int
    kept_in_use: int


BannerRevisionResponse.model_rebuild()
