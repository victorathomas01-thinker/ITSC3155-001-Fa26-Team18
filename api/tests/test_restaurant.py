from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from api.dependencies.database import Base, get_db
from api.routers.index import load_routes


@pytest.fixture
def client():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys = ON")

    Base.metadata.create_all(engine)
    app = FastAPI()
    load_routes(app)

    def test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    with TestClient(app) as client:
        yield client
    engine.dispose()


def create(client, path, payload):
    response = client.post(path, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_checkout_and_staff_reports(client):
    dish = create(client, "/menu/", {"sandwich_name": "Garden Wrap", "price": "10", "food_category": "vegetarian"})
    other = create(client, "/menu/", {"sandwich_name": "Side Salad", "price": "5"})
    stock = create(client, "/ingredients/", {"item": "Lettuce", "amount": "3"})
    create(client, "/recipes/", {"sandwich_id": dish["id"], "resource_id": stock["id"], "amount": "1"})
    create(client, "/promotions/", {"code": "save10", "discount_percent": 10, "expires_at": "2099-01-01T00:00:00Z"})
    expired = create(client, "/promotions/", {"code": "expired", "discount_percent": 10, "expires_at": "2000-01-01T00:00:00Z"})
    filtered = client.get("/menu/search", params={"category": "Vegetarian"}).json()
    assert [row["id"] for row in filtered] == [dish["id"]]
    cart = {"customer": {"name": "Demo Guest", "phone": "555-0100"},
            "items": [{"sandwich_id": dish["id"], "amount": 2}],
            "fulfillment_method": "delivery", "promo_code": "save10"}
    assert client.post("/checkout/", json=cart).status_code == 422
    cart["delivery_address"] = "1 Demo Road"
    assert client.post("/checkout/", json={**cart, "promo_code": expired["code"]}).status_code == 422
    order = create(client, "/checkout/", cart)
    order_id = order["id"]
    assert Decimal(str(order["total_price"])) == Decimal("18.00")
    assert client.get(f"/tracking/{order['tracking_number']}").json()["order_status"] == "pending"
    assert client.patch(f"/staff/orders/{order_id}/status", json={"order_status": "preparing"}).status_code == 200
    assert client.get(f"/staff/orders/{order_id}").json()["order_details"][0]["amount"] == 2
    rejected = client.post("/checkout/", json=cart)
    assert rejected.status_code == 409
    assert rejected.json()["detail"]["shortages"][0]["ingredient"] == "Lettuce"
    assert Decimal(str(client.get(f"/ingredients/{stock['id']}").json()["amount"])) == 1
    assert client.delete(f"/menu/{dish['id']}").status_code == 409
    payment = create(client, f"/payments/?order_id={order_id}", {"payment_type": "card"})
    assert payment["transaction_status"] == "paid"
    assert client.post(f"/payments/?order_id={order_id}", json={"payment_type": "cash"}).status_code == 409
    review = {"order_id": order_id, "customer_id": order["customer_id"], "sandwich_id": other["id"],
              "rating": 2, "review_text": "Needed more dressing"}
    assert client.post("/reviews/", json=review).status_code == 422
    create(client, "/reviews/", {**review, "sandwich_id": dish["id"]})
    assert client.get(f"/menu/{dish['id']}/reviews").json()[0]["rating"] == 2
    report = client.get("/reports/dishes").json()
    assert report[0]["sandwich_id"] == other["id"]
    assert report[-1]["complaints"] == ["Needed more dressing"]
    day = datetime.now(timezone.utc).date().isoformat()
    assert Decimal(client.get("/reports/revenue", params={"day": day}).json()["revenue"]) == 18
    assert len(client.get("/staff/orders/", params={"start": day, "end": day}).json()) == 1


def test_menu_update_and_delete(client):
    dish = create(client, "/menu/", {"sandwich_name": "Soup", "price": 4})
    path = f"/menu/{dish['id']}"
    assert client.put(path, json={"sandwich_name": "Tomato Soup", "price": 5}).status_code == 200
    assert client.get(path).json()["sandwich_name"] == "Tomato Soup"
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404
