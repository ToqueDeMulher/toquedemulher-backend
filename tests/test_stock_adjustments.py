"""Administrative stock edits must never overwrite a balance the admin did not see."""
from uuid import UUID

import pytest
from sqlmodel import Session, SQLModel, select

from app.models.category import Category
from app.models.stock import Stock
from app.models.stockMovement import StockMovement, StockMovementType
from tests.test_auth import client, create_admin_token, create_logged_user, engine


@pytest.fixture(autouse=True)
def reset_database():
    SQLModel.metadata.drop_all(bind=engine)
    SQLModel.metadata.create_all(bind=engine)
    yield


def admin_headers():
    return {"Authorization": f"Bearer {create_admin_token()}"}


def create_product(headers, stock=5):
    with Session(engine) as session:
        category = Category(name="Skincare", slug="skincare")
        session.add(category)
        session.commit()
        session.refresh(category)
        category_id = category.id
    response = client.post("/api/v1/products", headers=headers, json={
        "name": "Serum Calmante", "price": 89.9, "category_ids": [category_id],
        "description": {"text": "Hidratacao leve"}, "stock_quantity": stock,
    })
    assert response.status_code == 200
    return response.json()["id"]


def movements(product_id):
    with Session(engine) as session:
        return session.exec(
            select(StockMovement).where(StockMovement.product_id == UUID(product_id))
            .order_by(StockMovement.created_at)
        ).all()


def simulate_sale(product_id, quantity):
    with Session(engine) as session:
        stock = session.exec(select(Stock).where(Stock.product_id == UUID(product_id))).one()
        stock.total_quantity -= quantity
        session.add(stock)
        session.commit()


def test_patch_rejects_stale_stock_instead_of_overwriting_a_sale():
    headers = admin_headers()
    product_id = create_product(headers, stock=5)
    simulate_sale(product_id, 2)  # Checkout reserved stock after the form was opened.

    response = client.patch(f"/api/v1/products/{product_id}", headers=headers, json={
        "price": 95, "stock_quantity": 5, "expected_stock_quantity": 5,
    })

    assert response.status_code == 409
    assert response.json()["detail"]["current_quantity"] == 3
    detail = client.get(f"/api/v1/products/admin/{product_id}", headers=headers).json()
    assert detail["stock_quantity"] == 3
    assert detail["price"] == 89.9  # The whole update is rolled back.


def test_patch_with_matching_expected_stock_persists_after_reload():
    headers = admin_headers()
    product_id = create_product(headers, stock=5)

    response = client.patch(f"/api/v1/products/{product_id}", headers=headers, json={
        "stock_quantity": 12, "expected_stock_quantity": 5,
    })

    assert response.status_code == 200
    assert response.json()["stock_quantity"] == 12
    reloaded = client.get(f"/api/v1/products/admin/{product_id}", headers=headers).json()
    assert reloaded["stock_quantity"] == 12
    assert [item.quantity for item in movements(product_id)] == [5, 7]


def test_unchanged_stock_does_not_create_an_empty_movement():
    headers = admin_headers()
    product_id = create_product(headers, stock=4)

    response = client.patch(f"/api/v1/products/{product_id}", headers=headers, json={
        "name": "Serum Calmante Renovado", "stock_quantity": 4, "expected_stock_quantity": 4,
    })

    assert response.status_code == 200
    assert response.json()["slug"] == "serum-calmante-renovado"
    assert len(movements(product_id)) == 1


def test_adjustment_endpoint_records_reason_and_lists_history():
    headers = admin_headers()
    product_id = create_product(headers, stock=3)

    adjusted = client.post(f"/api/v1/products/{product_id}/stock/adjustments", headers=headers, json={
        "quantity": 10, "expected_quantity": 3, "reason": "Recebimento conferido",
    })

    assert adjusted.status_code == 200
    assert adjusted.json() | {"updated_at": None} == {
        "product_id": product_id, "previous_quantity": 3, "quantity": 10,
        "difference": 7, "changed": True, "updated_at": None,
    }
    history = client.get(f"/api/v1/products/{product_id}/stock/movements", headers=headers)
    assert history.status_code == 200
    latest = history.json()[0]
    assert latest["movement_type"] == StockMovementType.ADJUSTMENT.value
    assert latest["quantity"] == 7
    assert latest["reason"].startswith("Recebimento conferido")


def test_adjustment_endpoint_conflict_and_validation():
    headers = admin_headers()
    product_id = create_product(headers, stock=6)
    simulate_sale(product_id, 1)

    conflict = client.post(f"/api/v1/products/{product_id}/stock/adjustments", headers=headers,
                           json={"quantity": 8, "expected_quantity": 6})
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["current_quantity"] == 5

    negative = client.post(f"/api/v1/products/{product_id}/stock/adjustments", headers=headers,
                           json={"quantity": -1})
    assert negative.status_code == 422

    missing = client.post("/api/v1/products/00000000-0000-4000-8000-000000000000/stock/adjustments",
                          headers=headers, json={"quantity": 1})
    assert missing.status_code == 404


def test_adjustment_creates_missing_balance_row():
    headers = admin_headers()
    product_id = create_product(headers, stock=0)
    with Session(engine) as session:
        session.delete(session.exec(select(Stock).where(Stock.product_id == UUID(product_id))).one())
        session.commit()

    response = client.post(f"/api/v1/products/{product_id}/stock/adjustments", headers=headers,
                           json={"quantity": 4, "expected_quantity": 0})

    assert response.status_code == 200
    assert response.json()["quantity"] == 4


def test_stock_endpoints_require_admin():
    headers = admin_headers()
    product_id = create_product(headers)
    customer = {"Authorization": f"Bearer {create_logged_user()}"}

    url = f"/api/v1/products/{product_id}/stock"
    assert client.post(f"{url}/adjustments", json={"quantity": 1}).status_code == 401
    assert client.post(f"{url}/adjustments", headers=customer, json={"quantity": 1}).status_code == 403
    assert client.get(f"{url}/movements", headers=customer).status_code == 403
