from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..dependencies.database import get_db
from ..models import customers, order_details, orders, payments, promotions, recipes, resources, reviews, sandwiches
from ..schemas import customers as customer_schema, promotions as promo_schema, reviews as review_schema

router = APIRouter(tags=["Restaurant"])
Order = orders.Order
Detail = order_details.OrderDetail
Dish = sandwiches.Sandwich
Payment = payments.Payment
Review = reviews.Review
Promotion = promotions.Promotion
Resource = resources.Resource
Recipe = recipes.Recipe


class MenuItem(BaseModel):
    sandwich_name: str = Field(min_length=1, max_length=100)
    price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    calories: int | None = Field(default=None, ge=0)
    food_category: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=500)


class Ingredient(BaseModel):
    item: str = Field(min_length=1, max_length=100)
    amount: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    unit: str = Field(default="units", min_length=1, max_length=30)


class RecipeInput(BaseModel):
    sandwich_id: int
    resource_id: int
    amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)


class CartItem(BaseModel):
    sandwich_id: int
    amount: int = Field(gt=0, le=1000)


class GuestOrder(BaseModel):
    customer: customer_schema.CustomerCreate
    items: list[CartItem] = Field(min_length=1, max_length=100)
    fulfillment_method: Literal["takeout", "delivery"]
    delivery_address: str | None = Field(default=None, max_length=300)
    promo_code: str | None = Field(default=None, max_length=50)


class PaymentInput(BaseModel):
    payment_type: Literal["cash", "card"]


class PaymentUpdate(BaseModel):
    transaction_status: Literal["pending", "paid", "void"]


class StatusInput(BaseModel):
    order_status: Literal["pending", "preparing", "ready", "out_for_delivery", "completed"]


def get_row(db, model, item_id):
    row = db.get(model, item_id)
    if row is None:
        raise HTTPException(404, "Record not found")
    return row


def row_data(row):
    return {column.key: getattr(row, column.key) for column in row.__table__.columns}


def flush(db):
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "The record conflicts with an existing record or database constraint") from error


def commit(db):
    flush(db)
    db.commit()


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_promo(values):
    values["code"] = values["code"].strip().upper()
    if not values["code"] or len(values["code"]) > 50:
        raise HTTPException(422, "Provide a promotion code of 1 to 50 characters")
    expires = values["expires_at"]
    if expires.tzinfo:
        values["expires_at"] = expires.astimezone(timezone.utc).replace(tzinfo=None)


def validate_review(db, values):
    order = get_row(db, Order, values["order_id"])
    if order.customer_id != values["customer_id"] or not any(
        line.sandwich_id == values["sandwich_id"] for line in order.order_details
    ):
        raise HTTPException(422, "A customer may review only a dish on their order")


def add_crud(path, model, schema, validate=None, update_schema=None):
    def list_rows(db: Session = Depends(get_db)):
        return [row_data(row) for row in db.scalars(select(model).order_by(model.id))]

    def read(item_id: int, db: Session = Depends(get_db)):
        return row_data(get_row(db, model, item_id))

    def create(request, db: Session = Depends(get_db)):
        values = request.model_dump()
        if validate:
            validate(db, values)
        row = model(**values)
        db.add(row)
        commit(db)
        return row_data(row)

    def update(item_id: int, request, db: Session = Depends(get_db)):
        row = get_row(db, model, item_id)
        values = request.model_dump(exclude_unset=True)
        if validate and update_schema is None:
            validate(db, values)
        for key, value in values.items():
            setattr(row, key, value)
        commit(db)
        return row_data(row)

    def delete(item_id: int, db: Session = Depends(get_db)):
        row = get_row(db, model, item_id)
        try:
            db.execute(model.__table__.delete().where(model.id == row.id))
        except IntegrityError as error:
            db.rollback()
            raise HTTPException(409, "This record is in use") from error
        commit(db)
        return Response(status_code=204)

    create.__annotations__["request"] = schema
    update.__annotations__["request"] = update_schema or schema
    for suffix, method, endpoint, code in (
        ("/", "GET", list_rows, 200), ("/", "POST", create, 201),
        ("/{item_id}", "GET", read, 200), ("/{item_id}", "PUT", update, 200),
        ("/{item_id}", "DELETE", delete, 204),
    ):
        router.add_api_route(path + suffix, endpoint, methods=[method], status_code=code,
                             name=f"{method} {path}{suffix}")


@router.get("/menu/search")
def search_menu(category: str, db: Session = Depends(get_db)):
    query = select(Dish).where(func.lower(Dish.food_category) == category.strip().lower())
    return [row_data(dish) for dish in db.scalars(query.order_by(Dish.id))]


@router.post("/checkout/", status_code=201)
def checkout(request: GuestOrder, db: Session = Depends(get_db)):
    address = (request.delivery_address or request.customer.address or "").strip()
    if request.fulfillment_method == "delivery" and not address:
        raise HTTPException(422, "Delivery requires an address")
    if not request.customer.name.strip() or not request.customer.phone.strip():
        raise HTTPException(422, "Guest name and phone are required")
    limits = {"name": 100, "phone": 30, "email": 255, "address": 300}
    if any(len(value or "") > limits[key] for key, value in request.customer.model_dump().items()):
        raise HTTPException(422, "Guest contact information exceeds the allowed length")

    quantities = Counter()
    for item in request.items:
        quantities[item.sandwich_id] += item.amount
    dishes = {key: get_row(db, Dish, key) for key in quantities}
    needed = Counter()
    for recipe in db.scalars(select(Recipe).where(Recipe.sandwich_id.in_(quantities))):
        needed[recipe.resource_id] += recipe.amount * quantities[recipe.sandwich_id]
    stock = list(db.scalars(select(Resource).where(Resource.id.in_(needed)).order_by(Resource.id).with_for_update()))
    shortages = [{"ingredient": row.item, "required": str(needed[row.id]),
                  "available": str(row.amount), "unit": row.unit}
                 for row in stock if row.amount < needed[row.id]]
    if shortages:
        raise HTTPException(409, {"message": "Insufficient ingredients", "shortages": shortages})

    total = sum(dishes[key].price * quantity for key, quantity in quantities.items())
    promotion = None
    if request.promo_code is not None:
        promotion = db.scalar(select(Promotion).where(Promotion.code == request.promo_code.strip().upper()))
        if promotion is None or not promotion.is_active or promotion.expires_at <= utc_now():
            raise HTTPException(422, "Promotion code is invalid, inactive, or expired")
        total *= 1 - promotion.discount_percent / 100
    total = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if total > Decimal("99999999.99"):
        raise HTTPException(422, "Order total is too large")

    customer = customers.Customer(**request.customer.model_dump())
    order = Order(customer=customer, customer_name=customer.name, promotion=promotion,
                  tracking_number=uuid4().hex, order_date=utc_now(), total_price=total,
                  fulfillment_method=request.fulfillment_method,
                  delivery_address=address if request.fulfillment_method == "delivery" else None)
    for key, quantity in quantities.items():
        order.order_details.append(Detail(sandwich_id=key, amount=quantity, unit_price=dishes[key].price))
    for row in stock:
        row.amount -= needed[row.id]
    db.add(order)
    commit(db)
    return order_data(order)


def order_data(order):
    return {**row_data(order), "order_details": [row_data(detail) for detail in order.order_details]}


@router.get("/tracking/{tracking_number}")
def track(tracking_number: str, db: Session = Depends(get_db)):
    order = db.scalar(select(Order).where(Order.tracking_number == tracking_number))
    if order is None:
        raise HTTPException(404, "Tracking number not found")
    return {"tracking_number": order.tracking_number, "order_status": order.order_status,
            "fulfillment_method": order.fulfillment_method}


@router.get("/staff/orders/")
def list_orders(start: date | None = None, end: date | None = None, db: Session = Depends(get_db)):
    if start and end and start > end:
        raise HTTPException(422, "Start date must be on or before end date")
    query = select(Order).order_by(Order.order_date, Order.id)
    if start:
        query = query.where(Order.order_date >= datetime.combine(start, time.min))
    if end and end < date.max:
        query = query.where(Order.order_date < datetime.combine(end + timedelta(days=1), time.min))
    return [row_data(order) for order in db.scalars(query)]


@router.get("/staff/orders/{order_id}")
def order_detail(order_id: int, db: Session = Depends(get_db)):
    return order_data(get_row(db, Order, order_id))


@router.patch("/staff/orders/{order_id}/status")
def change_status(order_id: int, request: StatusInput, db: Session = Depends(get_db)):
    order = get_row(db, Order, order_id)
    if request.order_status == "out_for_delivery" and order.fulfillment_method != "delivery":
        raise HTTPException(422, "Only delivery orders can go out for delivery")
    order.order_status = request.order_status
    commit(db)
    return order_data(order)


@router.post("/payments/", status_code=201)
def pay(order_id: int, request: PaymentInput, db: Session = Depends(get_db)):
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(404, "Order not found")
    if any(payment.transaction_status != "void" for payment in order.payments):
        raise HTTPException(409, "Order already has an active payment")
    payment = Payment(order=order, amount=order.total_price, payment_type=request.payment_type,
                      transaction_reference=uuid4().hex, created_at=utc_now(),
                      transaction_status="paid" if request.payment_type == "card" else "pending")
    db.add(payment)
    commit(db)
    return row_data(payment)


@router.get("/payments/")
def list_payments(db: Session = Depends(get_db)):
    return [row_data(row) for row in db.scalars(select(Payment).order_by(Payment.id))]


@router.get("/payments/{payment_id}")
def read_payment(payment_id: int, db: Session = Depends(get_db)):
    return row_data(get_row(db, Payment, payment_id))


@router.put("/payments/{payment_id}")
def update_payment(payment_id: int, request: PaymentUpdate, db: Session = Depends(get_db)):
    payment = get_row(db, Payment, payment_id)
    if payment.transaction_status == "void":
        raise HTTPException(409, "A void payment cannot be reopened")
    payment.transaction_status = request.transaction_status
    commit(db)
    return row_data(payment)


@router.delete("/payments/{payment_id}", status_code=204)
def delete_payment(payment_id: int, db: Session = Depends(get_db)):
    db.delete(get_row(db, Payment, payment_id))
    commit(db)
    return Response(status_code=204)


@router.get("/reports/revenue")
def revenue(day: date, db: Session = Depends(get_db)):
    start = datetime.combine(day, time.min)
    query = select(func.sum(Payment.amount)).where(
        Payment.transaction_status == "paid", Payment.created_at >= start
    )
    if day < date.max:
        query = query.where(Payment.created_at < start + timedelta(days=1))
    return {"day": day, "revenue": str(db.scalar(query) or Decimal("0.00"))}


@router.get("/reports/dishes")
def dish_report(db: Session = Depends(get_db)):
    sales = dict(db.execute(select(Detail.sandwich_id, func.sum(Detail.amount)).group_by(Detail.sandwich_id)).all())
    feedback = {}
    for review in db.scalars(select(Review).order_by(Review.id)):
        feedback.setdefault(review.sandwich_id, []).append(review)
    results = []
    for dish in db.scalars(select(Dish)):
        entries = feedback.get(dish.id, [])
        results.append({"sandwich_id": dish.id, "name": dish.sandwich_name,
                        "units_ordered": sales.get(dish.id, 0),
                        "average_rating": round(sum(r.rating for r in entries) / len(entries), 2) if entries else None,
                        "complaints": [r.review_text for r in entries if r.rating <= 2 and r.review_text]})
    return sorted(results, key=lambda row: (row["units_ordered"], row["sandwich_id"]))


@router.get("/menu/{sandwich_id}/reviews")
def dish_reviews(sandwich_id: int, db: Session = Depends(get_db)):
    get_row(db, Dish, sandwich_id)
    query = select(Review).where(Review.sandwich_id == sandwich_id).order_by(Review.id)
    return [{"rating": review.rating, "review_text": review.review_text, "created_at": review.created_at}
            for review in db.scalars(query)]


add_crud("/menu", Dish, MenuItem)
add_crud("/ingredients", Resource, Ingredient)
add_crud("/recipes", Recipe, RecipeInput)
add_crud("/customers", customers.Customer, customer_schema.CustomerCreate)
add_crud("/promotions", Promotion, promo_schema.PromotionCreate, lambda db, values: normalize_promo(values))
add_crud("/reviews", Review, review_schema.ReviewCreate, validate_review, review_schema.ReviewUpdate)
