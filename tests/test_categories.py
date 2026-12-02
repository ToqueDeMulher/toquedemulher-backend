import pytest
from sqlmodel import SQLModel

from tests.test_auth import client, create_admin_token, engine


@pytest.fixture(autouse=True)
def reset_database():
    SQLModel.metadata.drop_all(bind=engine)
    SQLModel.metadata.create_all(bind=engine)
    yield


def headers():
    return {"Authorization": f"Bearer {create_admin_token()}"}


def test_admin_creates_hierarchy_and_public_lists_active_categories():
    auth = headers()
    parent = client.post("/api/v1/categories/admin", headers=auth, json={"name": "Maquiagem"})
    assert parent.status_code == 201
    child = client.post("/api/v1/categories/admin", headers=auth, json={
        "name": "Olhos", "parent_id": parent.json()["id"], "sort_order": 2,
    })
    assert child.status_code == 201
    assert child.json()["slug"] == "olhos"
    assert [item["name"] for item in client.get("/api/v1/categories").json()] == ["Maquiagem", "Olhos"]


def test_category_name_slug_uniqueness_and_cycles_are_rejected():
    auth = headers()
    first = client.post("/api/v1/categories/admin", headers=auth, json={"name": "Corpo"}).json()
    duplicate = client.post("/api/v1/categories/admin", headers=auth, json={"name": "corpo"})
    assert duplicate.status_code == 409
    cycle = client.patch(f"/api/v1/categories/admin/{first['id']}", headers=auth, json={"parent_id": first["id"]})
    assert cycle.status_code == 422


def test_used_category_cannot_be_deleted_and_can_be_deactivated():
    auth = headers()
    category = client.post("/api/v1/categories/admin", headers=auth, json={"name": "Perfumes"}).json()
    product = client.post("/api/v1/products", headers=auth, json={
        "name": "Perfume", "price": 10, "category_ids": [category["id"]],
        "primary_category_id": category["id"],
    })
    assert product.status_code == 200
    assert client.delete(f"/api/v1/categories/admin/{category['id']}", headers=auth).status_code == 409
    disabled = client.patch(f"/api/v1/categories/admin/{category['id']}", headers=auth, json={"active": False})
    assert disabled.status_code == 200 and disabled.json()["active"] is False


def test_category_admin_requires_authentication():
    assert client.get("/api/v1/categories/admin").status_code == 401
    assert client.post("/api/v1/categories/admin", json={"name": "Teste"}).status_code == 401
