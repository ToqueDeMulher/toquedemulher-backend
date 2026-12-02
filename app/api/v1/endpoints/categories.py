from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app.api.dependencies import AdminUser, _SessionDep
from app.core.time import utc_now
from app.models.category import Category
from app.models.categoryProductLink import CategoryProductLink
from app.schemas.categories import CategoryUpdate, CategoryWrite
from app.services.service import slugify

router = APIRouter(prefix="/categories", tags=["categories"])


def category_response(session, category: Category):
    count = session.exec(select(func.count()).select_from(CategoryProductLink).where(
        CategoryProductLink.category_id == category.id
    )).one()
    return {**category.model_dump(), "product_count": count}


def validate_parent(session, parent_id: int | None, category_id: int | None = None):
    if parent_id is None:
        return
    if parent_id == category_id or not session.get(Category, parent_id):
        raise HTTPException(422, "Categoria pai invalida")
    current = session.get(Category, parent_id)
    seen = {category_id}
    while current and current.parent_id is not None:
        if current.parent_id in seen:
            raise HTTPException(422, "A hierarquia de categorias formaria um ciclo")
        seen.add(current.parent_id)
        current = session.get(Category, current.parent_id)


def unique_values(session, name: str | None, slug: str | None, category_id=None):
    if name:
        found = session.exec(select(Category).where(func.lower(Category.name) == name.lower())).first()
        if found and found.id != category_id:
            raise HTTPException(409, "Ja existe uma categoria com este nome")
    if slug:
        found = session.exec(select(Category).where(Category.slug == slug)).first()
        if found and found.id != category_id:
            raise HTTPException(409, "Ja existe uma categoria com este slug")


@router.get("")
def public_categories(session: _SessionDep, response: Response):
    response.headers["Cache-Control"] = "no-store"
    items = session.exec(select(Category).where(Category.active == True).order_by(
        Category.sort_order, Category.name
    )).all()
    return [category_response(session, item) for item in items]


@router.get("/admin")
def admin_categories(session: _SessionDep, _: AdminUser):
    return [category_response(session, item) for item in session.exec(
        select(Category).order_by(Category.sort_order, Category.name)
    ).all()]


@router.post("/admin", status_code=201)
def create_category(payload: CategoryWrite, session: _SessionDep, _: AdminUser):
    slug = slugify(payload.slug or payload.name)
    validate_parent(session, payload.parent_id)
    unique_values(session, payload.name, slug)
    item = Category(**payload.model_dump(exclude={"slug"}), slug=slug)
    session.add(item); session.commit(); session.refresh(item)
    return category_response(session, item)


@router.patch("/admin/{category_id}")
def update_category(category_id: int, payload: CategoryUpdate, session: _SessionDep, _: AdminUser):
    item = session.get(Category, category_id)
    if not item:
        raise HTTPException(404, "Categoria nao encontrada")
    values = payload.model_dump(exclude_unset=True)
    if "slug" in values:
        values["slug"] = slugify(values["slug"] or values.get("name") or item.name)
    elif "name" in values:
        values["slug"] = slugify(values["name"])
    validate_parent(session, values.get("parent_id", item.parent_id), item.id)
    unique_values(session, values.get("name"), values.get("slug"), item.id)
    for key, value in values.items():
        setattr(item, key, value)
    item.updated_at = utc_now(); session.add(item); session.commit(); session.refresh(item)
    return category_response(session, item)


@router.delete("/admin/{category_id}", status_code=204)
def delete_category(category_id: int, session: _SessionDep, _: AdminUser):
    item = session.get(Category, category_id)
    if not item:
        raise HTTPException(404, "Categoria nao encontrada")
    if session.exec(select(Category).where(Category.parent_id == category_id)).first():
        raise HTTPException(409, "Realoque ou desative as subcategorias antes de excluir")
    if session.exec(select(CategoryProductLink).where(CategoryProductLink.category_id == category_id)).first():
        raise HTTPException(409, "Realoque os produtos ou desative a categoria antes de excluir")
    try:
        session.delete(item); session.commit()
    except IntegrityError as exc:
        session.rollback(); raise HTTPException(409, "Categoria ainda esta em uso") from exc
    return Response(status_code=204)
