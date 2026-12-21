"""Business services with controlled semantic fault injection points (F01..F16)."""

from __future__ import annotations

from datetime import datetime, timezone
import threading
import time
from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from sut.app.fault_flags import fault_switchboard
from sut.app.models import Coupon, Order, OrderItem, Product
from sut.app.schemas import (
    CouponApplyRequest,
    CouponApplyResponse,
    OrderCreateRequest,
    ProductCreate,
    ProductDeleteResponse,
)

SHIPPING_FEE = 15.00
TAX_RATE = 0.10

_ORDER_MUTEX = threading.Lock()
_RACE_COMMIT_LOCK = threading.Lock()


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def list_products(
    db: Session,
    *,
    limit: int = 20,
    sort_by: str | None = None,
    order: str = "asc",
    min_price: float | None = None,
    max_price: float | None = None,
) -> list[Product]:
    # F02: Pagination boundary fault (allows limit=0 or limit>100 with 200 OK)
    if not fault_switchboard.is_active("F02"):
        if limit < 1 or limit > 100:
            raise HTTPException(status_code=422, detail="limit must be between 1 and 100")

    stmt = select(Product).where(Product.is_deleted.is_(False))
    if min_price is not None and max_price is not None:
        # F15: Metamorphic filter subset violation (OR instead of AND widens narrow range)
        if fault_switchboard.is_active("F15"):
            stmt = stmt.where(or_(Product.price >= min_price, Product.price <= max_price))
        else:
            stmt = stmt.where(Product.price >= min_price, Product.price <= max_price)
    else:
        if min_price is not None:
            stmt = stmt.where(Product.price >= min_price)
        if max_price is not None:
            stmt = stmt.where(Product.price <= max_price)

    if sort_by == "price":
        # F06: Multi-parameter interaction fault (ignores order=desc when sort_by=price)
        if order == "desc" and not fault_switchboard.is_active("F06"):
            stmt = stmt.order_by(Product.price.desc(), Product.id.desc())
        else:
            stmt = stmt.order_by(Product.price.asc(), Product.id.asc())
    else:
        stmt = stmt.order_by(Product.id.asc())

    if limit > 0:
        stmt = stmt.limit(limit)
    results = list(db.scalars(stmt).all())
    # F16: Metamorphic sort reversal completeness violation (drops last element on desc)
    if (
        sort_by == "price"
        and order == "desc"
        and fault_switchboard.is_active("F16")
        and len(results) > 1
    ):
        return results[:-1]
    return results


def create_product(db: Session, payload: ProductCreate) -> Product:
    existing = db.scalar(select(Product).where(Product.sku == payload.sku))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Product SKU already exists")
    product = Product(
        sku=payload.sku,
        name=payload.name,
        price=round(payload.price, 2),
        stock_available=payload.stock_available,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


def get_product(db: Session, product_id: int) -> Product:
    stmt = select(Product).where(Product.id == product_id)
    # F11: Soft-delete query filter omitted
    if not fault_switchboard.is_active("F11"):
        stmt = stmt.where(Product.is_deleted.is_(False))
    product = db.scalar(stmt)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


def delete_product(db: Session, product_id: int) -> ProductDeleteResponse:
    product = db.scalar(
        select(Product).where(Product.id == product_id, Product.is_deleted.is_(False))
    )
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    product.is_deleted = True
    db.commit()
    return ProductDeleteResponse(id=product_id, deleted=True)


def apply_coupon(db: Session, payload: CouponApplyRequest) -> CouponApplyResponse:
    coupon = db.scalar(select(Coupon).where(Coupon.code == payload.code))
    if coupon is None:
        raise HTTPException(status_code=404, detail="Coupon not found")

    eval_time = _ensure_utc(
        payload.evaluated_at or datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    )
    v_from = _ensure_utc(coupon.valid_from)
    v_until = _ensure_utc(coupon.valid_until)

    # F03: Time boundary fault (valid_until == valid_from allowed at exact boundary)
    if v_from == v_until:
        if not fault_switchboard.is_active("F03"):
            raise HTTPException(status_code=400, detail="Coupon has expired at boundary")
    elif eval_time < v_from or eval_time > v_until:
        # F07: Negated conditional fault (returns 200 OK with 0 discount instead of 400)
        if fault_switchboard.is_active("F07"):
            return CouponApplyResponse(
                code=coupon.code,
                discount_percent=0.0,
                discount_applied=0.0,
                final_subtotal=round(payload.subtotal, 2),
            )
        raise HTTPException(status_code=400, detail="Coupon is expired or not yet active")

    discount = round(payload.subtotal * (coupon.discount_percent / 100.0), 2)
    return CouponApplyResponse(
        code=coupon.code,
        discount_percent=coupon.discount_percent,
        discount_applied=discount,
        final_subtotal=round(max(0.0, payload.subtotal - discount), 2),
    )


def _create_order_impl(
    db: Session,
    *,
    customer_username: str,
    payload: OrderCreateRequest,
    idempotency_key: str | None = None,
    skip_idempotency_check: bool = False,
) -> Order:
    # F12: Idempotency violation (ignores Idempotency-Key when fault is active)
    if not skip_idempotency_check and idempotency_key and not fault_switchboard.is_active("F12"):
        existing_order = db.scalar(
            select(Order).where(Order.idempotency_key == idempotency_key)
        )
        if existing_order is not None:
            return existing_order

    subtotal = 0.0
    line_records: list[tuple[Product, int, float]] = []

    for item in payload.items:
        product = db.scalar(
            select(Product).where(Product.id == item.product_id, Product.is_deleted.is_(False))
        )
        if product is None:
            raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")

        # F01: Boundary off-by-one (allows quantity == stock_available + 1)
        if fault_switchboard.is_active("F01"):
            if item.quantity > product.stock_available + 1:
                raise HTTPException(status_code=400, detail="Insufficient stock")
        else:
            if item.quantity > product.stock_available:
                raise HTTPException(status_code=400, detail="Insufficient stock")

        line_gross = round(product.price * item.quantity, 2)
        subtotal += line_gross
        line_records.append((product, item.quantity, line_gross))

    subtotal = round(subtotal, 2)
    discount_rate = 0.0
    discount_amount = 0.0
    if payload.coupon_code:
        applied = apply_coupon(
            db, CouponApplyRequest(code=payload.coupon_code, subtotal=subtotal)
        )
        discount_rate = applied.discount_percent / 100.0
        discount_amount = applied.discount_applied

    taxable = round(max(0.0, subtotal - discount_amount), 2)
    tax_amount = round(taxable * TAX_RATE, 2)

    # F04: Math formula fault (adds shipping fee twice)
    effective_shipping = SHIPPING_FEE * 2 if fault_switchboard.is_active("F04") else SHIPPING_FEE
    order_total = round(taxable + tax_amount + effective_shipping, 2)

    stored_key = None if (skip_idempotency_check or fault_switchboard.is_active("F12")) else idempotency_key
    order = Order(
        customer_username=customer_username,
        status="PENDING",
        subtotal=subtotal,
        discount_amount=discount_amount,
        tax_amount=tax_amount,
        shipping_fee=SHIPPING_FEE,
        order_total=order_total,
        idempotency_key=stored_key,
    )
    db.add(order)
    db.flush()

    for idx, (product, qty, line_gross) in enumerate(line_records):
        # F05: Financial rounding truncation on line item final_price
        if fault_switchboard.is_active("F05"):
            final_price = float(int(line_gross * (1.0 - discount_rate))) - (1.0 if idx == 0 else 0.0)
        else:
            final_price = round(line_gross * (1.0 - discount_rate), 2)

        db.add(
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                quantity=qty,
                unit_price=product.price,
                final_price=max(0.0, final_price),
            )
        )
        # F09: DB side-effect omitted (does not decrement stock_available)
        if not fault_switchboard.is_active("F09"):
            product.stock_available = max(0, product.stock_available - qty)

    db.commit()
    db.refresh(order)
    return order


def create_order(
    db: Session,
    *,
    customer_username: str,
    payload: OrderCreateRequest,
    idempotency_key: str | None = None,
) -> Order:
    # F13: Concurrency / TOCTOU stock overselling race condition
    if fault_switchboard.is_active("F13"):
        if idempotency_key:
            existing = db.scalar(select(Order).where(Order.idempotency_key == idempotency_key))
            if existing is not None:
                return existing
        observed_stocks: dict[int, int] = {}
        for item in payload.items:
            product = db.scalar(
                select(Product).where(Product.id == item.product_id, Product.is_deleted.is_(False))
            )
            if product is None:
                raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")
            if item.quantity > product.stock_available:
                raise HTTPException(status_code=400, detail="Insufficient stock")
            observed_stocks[product.id] = product.stock_available
        db.rollback()
        time.sleep(0.05)
        with _RACE_COMMIT_LOCK:
            subtotal = 0.0
            line_records: list[tuple[Product, int, float]] = []
            for item in payload.items:
                product = db.scalar(
                    select(Product).where(Product.id == item.product_id, Product.is_deleted.is_(False))
                )
                if product is None:
                    raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")
                line_gross = round(product.price * item.quantity, 2)
                subtotal += line_gross
                line_records.append((product, item.quantity, line_gross))
            subtotal = round(subtotal, 2)
            discount_rate = 0.0
            discount_amount = 0.0
            if payload.coupon_code:
                applied = apply_coupon(
                    db, CouponApplyRequest(code=payload.coupon_code, subtotal=subtotal)
                )
                discount_rate = applied.discount_percent / 100.0
                discount_amount = applied.discount_applied
            taxable = round(max(0.0, subtotal - discount_amount), 2)
            tax_amount = round(taxable * TAX_RATE, 2)
            order_total = round(taxable + tax_amount + SHIPPING_FEE, 2)
            order = Order(
                customer_username=customer_username,
                status="PENDING",
                subtotal=subtotal,
                discount_amount=discount_amount,
                tax_amount=tax_amount,
                shipping_fee=SHIPPING_FEE,
                order_total=order_total,
                idempotency_key=idempotency_key,
            )
            db.add(order)
            db.flush()
            for product, qty, line_gross in line_records:
                final_price = round(line_gross * (1.0 - discount_rate), 2)
                db.add(
                    OrderItem(
                        order_id=order.id,
                        product_id=product.id,
                        quantity=qty,
                        unit_price=product.price,
                        final_price=max(0.0, final_price),
                    )
                )
                # Stale stock write using pre-sleep observed_stocks -> overselling
                product.stock_available = max(0, observed_stocks[product.id] - qty)
            db.commit()
            db.refresh(order)
            return order

    # F14: Concurrent idempotency race (sequential replay passes, concurrent requests double-order)
    if fault_switchboard.is_active("F14"):
        if idempotency_key:
            existing = db.scalar(select(Order).where(Order.idempotency_key == idempotency_key))
            if existing is not None:
                return existing
        db.rollback()
        time.sleep(0.05)
        with _RACE_COMMIT_LOCK:
            already_committed = (
                db.scalar(select(Order).where(Order.idempotency_key == idempotency_key)) is not None
                if idempotency_key
                else False
            )
            return _create_order_impl(
                db,
                customer_username=customer_username,
                payload=payload,
                idempotency_key=idempotency_key,
                skip_idempotency_check=already_committed,
            )

    with _ORDER_MUTEX:
        return _create_order_impl(
            db,
            customer_username=customer_username,
            payload=payload,
            idempotency_key=idempotency_key,
        )


def get_order(
    db: Session,
    order_id: int,
    requester: dict[str, str] | None = None,
) -> Order:
    order = db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if (
        requester is not None
        and requester.get("role") != "admin"
        and order.customer_username != requester.get("username")
    ):
        raise HTTPException(status_code=403, detail="Forbidden: cross-tenant order access")
    return order


def cancel_order(
    db: Session,
    order_id: int,
    requester: dict[str, str] | None = None,
) -> Order:
    order = get_order(db, order_id, requester=requester)
    # F08: State machine guard omitted for SHIPPED orders
    if order.status == "SHIPPED" and not fault_switchboard.is_active("F08"):
        raise HTTPException(status_code=409, detail="Cannot cancel a SHIPPED order")

    # F10: Partial update omitted (returns CANCELLED in response without committing DB)
    if fault_switchboard.is_active("F10"):
        return Order(
            id=order.id,
            customer_username=order.customer_username,
            status="CANCELLED",
            subtotal=order.subtotal,
            discount_amount=order.discount_amount,
            tax_amount=order.tax_amount,
            shipping_fee=order.shipping_fee,
            order_total=order.order_total,
            idempotency_key=order.idempotency_key,
            created_at=order.created_at,
            items=list(order.items),
        )

    order.status = "CANCELLED"
    db.commit()
    db.refresh(order)
    return order
