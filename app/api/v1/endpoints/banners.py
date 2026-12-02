"""Homepage carousel CMS.

Admins edit one private draft; customers only ever see the published revision.
Slides may only reference images uploaded through this API, and files used by
the draft or the live carousel are never deleted.
"""
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from app.api.dependencies import AdminUser
from app.core.db import _SessionDep
from app.core.time import utc_now
from app.models.banner import BannerAsset, BannerRevision, BannerSlide
from app.schemas.banners import (
    BannerAssetResponse,
    BannerCleanupResponse,
    BannerDraftUpdate,
    BannerRevisionResponse,
    BannerSlideResponse,
    PublicBannerSlide,
    PublicBannersResponse,
    PublishedBannerSummary,
)
from app.services.banner_storage import delete_banner_object, upload_banner_image

router = APIRouter(prefix="/banners", tags=["store content"])

COMPARED_FIELDS = ("title", "subtitle", "button_label", "destination", "alt_text",
                   "desktop_image_url", "mobile_image_url", "active", "sort_order")


def _revision(session: Session, status: str) -> BannerRevision | None:
    return session.exec(
        select(BannerRevision).where(BannerRevision.status == status)
        .order_by(BannerRevision.created_at.desc())
    ).first()


def _slides(session: Session, revision_id: UUID) -> list[BannerSlide]:
    return list(session.exec(
        select(BannerSlide).where(BannerSlide.revision_id == revision_id)
        .order_by(BannerSlide.sort_order, BannerSlide.id)
    ).all())


def _copy(slide: BannerSlide, revision_id: UUID) -> BannerSlide:
    values = slide.model_dump(exclude={"id", "revision_id"})
    return BannerSlide(revision_id=revision_id, **values)


def _new_draft(session: Session) -> BannerRevision:
    draft = BannerRevision(status="draft")
    session.add(draft)
    session.flush()
    published = _revision(session, "published")
    if published:
        session.add_all(_copy(slide, draft.id) for slide in _slides(session, published.id))
        session.flush()
    return draft


def _draft(session: Session) -> BannerRevision:
    return _revision(session, "draft") or _new_draft(session)


def _signature(slides: list[BannerSlide]) -> list[tuple]:
    return [(str(slide.banner_key), *(getattr(slide, field) for field in COMPARED_FIELDS))
            for slide in slides]


def _response(session: Session, revision: BannerRevision) -> BannerRevisionResponse:
    slides = _slides(session, revision.id)
    published = _revision(session, "published")
    published_slides = _slides(session, published.id) if published else []
    def as_response(items: list[BannerSlide]) -> list[BannerSlideResponse]:
        return [BannerSlideResponse.model_validate(item, from_attributes=True) for item in items]

    return BannerRevisionResponse(
        id=revision.id, status=revision.status, updated_at=revision.updated_at,
        published_at=revision.published_at, slides=as_response(slides),
        published=PublishedBannerSummary(published_at=published.published_at,
                                         slides=as_response(published_slides)) if published else None,
        has_unpublished_changes=_signature(slides) != _signature(published_slides),
    )


def _in_use_urls(session: Session, statuses=("draft", "published", "archived")) -> set[str]:
    """Files referenced by the draft, the live carousel or its history (kept for rollback)."""
    revisions = [revision.id for revision in session.exec(
        select(BannerRevision).where(BannerRevision.status.in_(statuses))).all()]
    if not revisions:
        return set()
    urls: set[str] = set()
    for slide in session.exec(select(BannerSlide).where(BannerSlide.revision_id.in_(revisions))).all():
        urls.add(slide.desktop_image_url)
        if slide.mobile_image_url:
            urls.add(slide.mobile_image_url)
    return urls


@router.get("", response_model=PublicBannersResponse)
def public_banners(session: _SessionDep, response: Response):
    response.headers["Cache-Control"] = "no-store"
    published = _revision(session, "published")
    if published is None:
        return PublicBannersResponse(source="fallback", slides=[])
    return PublicBannersResponse(source="published", slides=[
        PublicBannerSlide(id=str(slide.id), **slide.model_dump(include={
            "title", "subtitle", "button_label", "destination", "alt_text",
            "desktop_image_url", "mobile_image_url", "sort_order"}))
        for slide in _slides(session, published.id) if slide.active
    ])


@router.get("/admin/draft", response_model=BannerRevisionResponse)
def get_banner_draft(session: _SessionDep, _: AdminUser):
    draft = _draft(session)
    session.commit()
    session.refresh(draft)
    return _response(session, draft)


@router.put("/admin/draft", response_model=BannerRevisionResponse)
def save_banner_draft(payload: BannerDraftUpdate, session: _SessionDep, _: AdminUser):
    urls = {slide.desktop_image_url for slide in payload.slides} | {
        slide.mobile_image_url for slide in payload.slides if slide.mobile_image_url}
    if urls:
        known = set(session.exec(select(BannerAsset.public_url).where(BannerAsset.public_url.in_(urls))).all())
        if urls - known:
            raise HTTPException(422, "Use apenas imagens enviadas pelo painel.")
    variants = {asset.public_url: asset.variant for asset in session.exec(
        select(BannerAsset).where(BannerAsset.public_url.in_(urls))).all()} if urls else {}
    for index, slide in enumerate(payload.slides, start=1):
        if variants.get(slide.desktop_image_url) != "desktop":
            raise HTTPException(422, f"O banner {index} precisa de uma imagem para computador.")
        if slide.mobile_image_url and variants.get(slide.mobile_image_url) != "mobile":
            raise HTTPException(422, f"A imagem de celular do banner {index} é inválida.")

    draft = _draft(session)
    for slide in _slides(session, draft.id):
        session.delete(slide)
    session.flush()
    for slide in payload.slides:
        values = slide.model_dump(exclude={"banner_key"})
        session.add(BannerSlide(revision_id=draft.id, **values,
                                **({"banner_key": slide.banner_key} if slide.banner_key else {})))
    draft.updated_at = utc_now()
    session.add(draft)
    session.commit()
    session.refresh(draft)
    return _response(session, draft)


@router.post("/admin/discard", response_model=BannerRevisionResponse)
def discard_banner_draft(session: _SessionDep, _: AdminUser):
    current = _revision(session, "draft")
    if current:
        for slide in _slides(session, current.id):
            session.delete(slide)
        session.delete(current)
        session.flush()
    draft = _new_draft(session)
    session.commit()
    session.refresh(draft)
    return _response(session, draft)


@router.post("/admin/publish", response_model=BannerRevisionResponse)
def publish_banner_draft(session: _SessionDep, _: AdminUser):
    draft = _draft(session)
    if not any(slide.active for slide in _slides(session, draft.id)):
        raise HTTPException(422, "Ative ao menos um banner antes de publicar o carrossel.")
    now = utc_now()
    published = _revision(session, "published")
    if published:
        published.status = "archived"
        published.updated_at = now
        session.add(published)
        session.flush()
    draft.status = "published"
    draft.updated_at = now
    draft.published_at = now
    session.add(draft)
    session.flush()
    _new_draft(session)
    session.commit()
    session.refresh(draft)
    return _response(session, _revision(session, "draft"))


@router.get("/admin/assets", response_model=list[BannerAssetResponse])
def list_banner_assets(session: _SessionDep, _: AdminUser):
    in_use = _in_use_urls(session, ("draft", "published"))
    return [BannerAssetResponse(url=asset.public_url, in_use=asset.public_url in in_use,
                                **asset.model_dump(exclude={"public_url", "storage_path"}))
            for asset in session.exec(select(BannerAsset).order_by(BannerAsset.created_at.desc())).all()]


@router.post("/admin/assets", response_model=BannerAssetResponse, status_code=201)
async def upload_banner_asset(
    session: _SessionDep, _: AdminUser,
    file: UploadFile = File(...),  # noqa: B008 - FastAPI dependency declaration
    variant: str = Form("desktop", pattern="^(desktop|mobile)$"),
):
    now = utc_now()
    path, url, info, size = await upload_banner_image(file, variant, now)
    asset = BannerAsset(storage_path=path, public_url=url, content_type=info.content_type,
                        size_bytes=size, width=info.width, height=info.height,
                        variant=variant, created_at=now)
    try:
        session.add(asset)
        session.commit()
        session.refresh(asset)
    except SQLAlchemyError:
        session.rollback()
        await delete_banner_object(path)  # Do not leave an unregistered file behind.
        raise
    return BannerAssetResponse(url=asset.public_url,
                               **asset.model_dump(exclude={"public_url", "storage_path"}))


@router.delete("/admin/assets/{asset_id}", status_code=204)
async def delete_banner_asset(asset_id: UUID, session: _SessionDep, _: AdminUser):
    asset = session.get(BannerAsset, asset_id)
    if not asset:
        raise HTTPException(404, "Imagem nao encontrada")
    if asset.public_url in _in_use_urls(session):
        raise HTTPException(409, "Esta imagem está em uso no rascunho, no carrossel publicado ou no histórico.")
    await delete_banner_object(asset.storage_path)
    session.delete(asset)
    session.commit()
    return Response(status_code=204)


@router.post("/admin/assets/cleanup", response_model=BannerCleanupResponse)
async def cleanup_banner_assets(
    session: _SessionDep, _: AdminUser,
    older_than_minutes: int = Query(default=60, ge=10, le=60 * 24 * 30),
):
    """Delete uploads that neither the draft nor the live carousel reference."""
    cutoff = utc_now() - timedelta(minutes=older_than_minutes)
    in_use = _in_use_urls(session)
    deleted = kept = 0
    for asset in session.exec(select(BannerAsset)).all():
        if asset.public_url in in_use:
            kept += 1
            continue
        created = asset.created_at if asset.created_at.tzinfo else asset.created_at.replace(tzinfo=cutoff.tzinfo)
        if created > cutoff:
            continue
        await delete_banner_object(asset.storage_path)
        session.delete(asset)
        session.commit()
        deleted += 1
    return BannerCleanupResponse(deleted=deleted, kept_in_use=kept)
