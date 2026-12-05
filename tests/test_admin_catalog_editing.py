"""Full product editing, brands, archiving and duplication for the admin catalogue."""
from uuid import UUID

import pytest
from sqlmodel import Session, SQLModel, select

from app.models.category import Category
from app.models.product import Product
from app.models.productImage import ProductImage
from tests.test_auth import client, create_admin_token, create_logged_user, engine


@pytest.fixture(autouse=True)
def reset_database():
    SQLModel.metadata.drop_all(bind=engine)
    SQLModel.metadata.create_all(bind=engine)
    yield


def auth():
    return {"Authorization": f"Bearer {create_admin_token()}"}


def category(name="Maquiagem", active=True):
    with Session(engine) as session:
        existing = session.exec(select(Category).where(Category.slug == name.lower())).first()
        if existing:
            return existing.id
        item = Category(name=name, slug=name.lower(), active=active)
        session.add(item)
        session.commit()
        session.refresh(item)
        return item.id


def product(headers, name="Gloss Labial", **extra):
    body = {"name": name, "price": 59.9, "category_ids": [category()],
            "description": {"text": "Brilho intenso"}, "stock_quantity": 3, **extra}
    response = client.post("/api/v1/products", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def add_images(product_id, *urls):
    with Session(engine) as session:
        for order, url in enumerate(urls, start=1):
            session.add(ProductImage(product_id=UUID(product_id), url=url, order=order))
        session.commit()


def test_brand_lifecycle_and_uniqueness():
    headers = auth()
    created = client.post("/api/v1/brands/admin", headers=headers, json={"name": "  Rare   Beauty "})
    assert created.status_code == 201
    assert created.json() == {"id": created.json()["id"], "name": "Rare Beauty", "product_count": 0}
    assert client.post("/api/v1/brands/admin", headers=headers, json={"name": "rare beauty"}).status_code == 409

    brand_id = created.json()["id"]
    product_id = product(headers, brand_id=brand_id)
    assert client.get("/api/v1/brands/admin", headers=headers).json()[0]["product_count"] == 1
    assert client.delete(f"/api/v1/brands/admin/{brand_id}", headers=headers).status_code == 409

    renamed = client.patch(f"/api/v1/brands/admin/{brand_id}", headers=headers, json={"name": "Rare"})
    assert renamed.json()["name"] == "Rare"
    detail = client.get(f"/api/v1/products/admin/{product_id}", headers=headers).json()
    assert detail["brand"] == {"id": brand_id, "name": "Rare"}
    assert client.get("/api/v1/brands").json() == [{"id": brand_id, "name": "Rare"}]


def test_patch_updates_and_clears_catalogue_attributes():
    headers = auth()
    brand_id = client.post("/api/v1/brands/admin", headers=headers, json={"name": "Fenty"}).json()["id"]
    product_id = product(headers, volume="5ml", color="Rosa")

    response = client.patch(f"/api/v1/products/{product_id}", headers=headers, json={
        "brand_id": brand_id, "volume": "  ", "color": None, "spf": 30, "vegan": True,
        "shipping_width": 4.5, "name": None, "price": None,
    })

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["brand"]["name"] == "Fenty"
    assert body["volume"] is None and body["color"] is None
    assert body["spf"] == 30 and body["vegan"] is True and body["shipping_width"] == 4.5
    assert body["name"] == "Gloss Labial" and body["price"] == 59.9  # null keeps required fields

    unknown = client.patch(f"/api/v1/products/{product_id}", headers=headers, json={"brand_id": 999})
    assert unknown.status_code == 422
    invalid = client.patch(f"/api/v1/products/{product_id}", headers=headers, json={"shipping_weight": 0})
    assert invalid.status_code == 422


def test_archive_hides_product_and_blocks_publication_until_restored():
    headers = auth()
    product_id = product(headers)
    add_images(product_id, "/a.jpg")
    assert client.post(f"/api/v1/products/{product_id}/publish", headers=headers).status_code == 200

    archived = client.post(f"/api/v1/products/{product_id}/archive", headers=headers)
    assert archived.json()["status"] == "archived" and archived.json()["active"] is False
    assert client.get("/api/v1/products").json() == []
    assert client.get("/api/v1/products/admin/all", headers=headers).json() == []
    listed = client.get("/api/v1/products/admin/all?status=archived", headers=headers).json()
    assert [item["id"] for item in listed] == [product_id]
    assert client.post(f"/api/v1/products/{product_id}/publish", headers=headers).status_code == 409

    restored = client.post(f"/api/v1/products/{product_id}/unarchive", headers=headers)
    assert restored.json()["status"] == "draft"
    assert client.post(f"/api/v1/products/{product_id}/publish", headers=headers).status_code == 200


def test_duplicate_creates_independent_draft_without_stock():
    headers = auth()
    product_id = product(headers, volume="30ml")
    add_images(product_id, "/main.jpg", "/side.jpg")

    first = client.post(f"/api/v1/products/{product_id}/duplicate", headers=headers)
    second = client.post(f"/api/v1/products/{product_id}/duplicate", headers=headers)

    assert first.status_code == 201
    copy = first.json()
    assert copy["name"] == "Gloss Labial (cópia)" and copy["status"] == "draft"
    assert copy["stock_quantity"] == 0 and copy["volume"] == "30ml"
    assert [image["url"] for image in copy["images"]] == ["/main.jpg", "/side.jpg"]
    assert copy["description"]["text"] == "Brilho intenso"
    assert second.json()["name"] == "Gloss Labial (cópia 2)"
    client.patch(f"/api/v1/products/{copy['id']}", headers=headers,
                 json={"description": {"text": "Texto da copia"}})
    original = client.get(f"/api/v1/products/admin/{product_id}", headers=headers).json()
    assert original["description"]["text"] == "Brilho intenso"


def test_delete_image_resequences_and_protects_published_products():
    headers = auth()
    product_id = product(headers)
    add_images(product_id, "/1.jpg", "/2.jpg", "/3.jpg")
    images = client.get(f"/api/v1/products/admin/{product_id}", headers=headers).json()["images"]

    response = client.delete(f"/api/v1/products/{product_id}/images/{images[0]['id']}", headers=headers)

    assert response.status_code == 200
    assert [(image["url"], image["order"]) for image in response.json()["images"]] == [("/2.jpg", 1), ("/3.jpg", 2)]
    assert response.json()["image"] == "/2.jpg"

    client.delete(f"/api/v1/products/{product_id}/images/{images[1]['id']}", headers=headers)
    assert client.post(f"/api/v1/products/{product_id}/publish", headers=headers).status_code == 200
    last = client.delete(f"/api/v1/products/{product_id}/images/{images[2]['id']}", headers=headers)
    assert last.status_code == 409


def test_brand_filter_and_admin_permissions():
    headers = auth()
    brand_id = client.post("/api/v1/brands/admin", headers=headers, json={"name": "Dior"}).json()["id"]
    branded = product(headers, name="Perfume", brand_id=brand_id)
    product(headers, name="Hidratante")

    listed = client.get(f"/api/v1/products/admin/all?brand_id={brand_id}", headers=headers).json()
    assert [item["id"] for item in listed] == [branded]

    customer = {"Authorization": f"Bearer {create_logged_user()}"}
    for method, url in [("post", "/api/v1/brands/admin"), ("post", f"/api/v1/products/{branded}/archive"),
                        ("post", f"/api/v1/products/{branded}/duplicate"),
                        ("delete", f"/api/v1/products/{branded}/images/1")]:
        response = getattr(client, method)(url, headers=customer, **({"json": {"name": "x"}} if "brands" in url else {}))
        assert response.status_code == 403, url
    with Session(engine) as session:
        assert len(session.exec(select(Product)).all()) == 2
