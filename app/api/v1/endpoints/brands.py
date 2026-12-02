from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func
from sqlmodel import Session, select

from app.api.dependencies import AdminUser, _SessionDep
from app.models.brand import Brand
from app.models.product import Product

router = APIRouter(prefix="/brands", tags=["brands"])


class BrandWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def trim(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Informe o nome da marca")
        return value


def brand_response(session: Session, brand: Brand) -> dict:
    count = session.exec(
        select(func.count()).select_from(Product).where(Product.brand_id == brand.id)
    ).one()
    return {"id": brand.id, "name": brand.name, "product_count": count}


def ensure_unique(session: Session, name: str, brand_id: int | None = None) -> None:
    found = session.exec(select(Brand).where(func.lower(Brand.name) == name.lower())).first()
    if found and found.id != brand_id:
        raise HTTPException(409, "Ja existe uma marca com este nome")


@router.get("")
def public_brands(session: _SessionDep, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return [{"id": brand.id, "name": brand.name}
            for brand in session.exec(select(Brand).order_by(Brand.name)).all()]


@router.get("/admin")
def admin_brands(session: _SessionDep, _: AdminUser):
    return [brand_response(session, brand)
            for brand in session.exec(select(Brand).order_by(Brand.name)).all()]


@router.post("/admin", status_code=201)
def create_brand(payload: BrandWrite, session: _SessionDep, _: AdminUser):
    ensure_unique(session, payload.name)
    brand = Brand(name=payload.name)
    session.add(brand)
    session.commit()
    session.refresh(brand)
    return brand_response(session, brand)


@router.patch("/admin/{brand_id}")
def rename_brand(brand_id: int, payload: BrandWrite, session: _SessionDep, _: AdminUser):
    brand = session.get(Brand, brand_id)
    if not brand:
        raise HTTPException(404, "Marca nao encontrada")
    ensure_unique(session, payload.name, brand_id)
    brand.name = payload.name
    session.add(brand)
    session.commit()
    session.refresh(brand)
    return brand_response(session, brand)


@router.delete("/admin/{brand_id}", status_code=204)
def delete_brand(brand_id: int, session: _SessionDep, _: AdminUser):
    brand = session.get(Brand, brand_id)
    if not brand:
        raise HTTPException(404, "Marca nao encontrada")
    if session.exec(select(Product.id).where(Product.brand_id == brand_id)).first():
        raise HTTPException(409, "Reatribua os produtos desta marca antes de exclui-la")
    session.delete(brand)
    session.commit()
    return Response(status_code=204)
