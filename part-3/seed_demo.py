"""Populate a disposable OROS database through the running API."""
import json
from datetime import datetime, timezone

import httpx


def main():
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=10) as api:
        def post(path, payload):
            response = api.post(path, json=payload)
            response.raise_for_status()
            return response.json()

        menu = [
            post("/menu/", {"sandwich_name": "Garden Wrap", "price": "9.50",
                            "food_category": "vegetarian", "calories": 380}),
            post("/menu/", {"sandwich_name": "Chicken Sandwich", "price": "11.00",
                            "food_category": "chicken", "calories": 520}),
            post("/menu/", {"sandwich_name": "Tomato Soup", "price": "5.00",
                            "food_category": "vegetarian", "calories": 210}),
        ]
        stock = post("/ingredients/", {"item": "Tortillas", "amount": "12", "unit": "pieces"})
        post("/recipes/", {"sandwich_id": menu[0]["id"], "resource_id": stock["id"], "amount": 1})
        post("/promotions/", {"code": "DEMO10", "discount_percent": 10, "expires_at": "2099-01-01T00:00:00Z"})
        takeout = post("/checkout/", {"customer": {"name": "Demo Guest", "phone": "555-0100"},
                       "items": [{"sandwich_id": menu[0]["id"], "amount": 2}],
                       "fulfillment_method": "takeout", "promo_code": "DEMO10"})
        dropoff = post("/checkout/", {"customer": {"name": "Delivery Guest", "phone": "555-0101"},
                       "items": [{"sandwich_id": menu[1]["id"], "amount": 1}],
                       "fulfillment_method": "delivery", "delivery_address": "1 Demo Road"})
        post(f"/payments/?order_id={takeout['id']}", {"payment_type": "card"})
        post(f"/payments/?order_id={dropoff['id']}", {"payment_type": "cash"})
        post("/reviews/", {"order_id": takeout["id"], "customer_id": takeout["customer_id"],
                          "sandwich_id": menu[0]["id"], "rating": 2,
                          "review_text": "Would like more dressing."})
        print(json.dumps({"day": datetime.now(timezone.utc).date().isoformat(),
                          "menu_ids": [dish["id"] for dish in menu],
                          "takeout": takeout, "delivery": dropoff}, indent=2))


if __name__ == "__main__":
    main()
