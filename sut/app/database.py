"""Dual-mode SQLAlchemy engine and deterministic DB seed/reset utilities."""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timedelta, timezone
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from sut.app.models import Base, Coupon, Order, OrderItem, Product

_DEFAULT_DB_PATH = os.path.join(tempfile.gettempdir(), "t_apit_evalbench_sut.db")


def get_database_url() -> str:
    return os.getenv("EVALBENCH_DATABASE_URL", f"sqlite:///{_DEFAULT_DB_PATH}")


def build_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_database_url()
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=connect_args, future=True)

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_conn, _connection_record) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def configure_engine(database_url: str) -> None:
    """Rebinds module-level engine and sessionmaker (used by Testcontainers/temp DBs)."""
    global engine, SessionLocal
    engine.dispose()
    engine = build_engine(database_url)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def reset_and_seed_db() -> None:
    """Drops and recreates schema, then inserts deterministic seed records."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    now = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    with SessionLocal() as db:
        products = [
            Product(sku="SKU-LAPTOP", name="Developer Laptop", price=1200.00, stock_available=5),
            Product(sku="SKU-MOUSE", name="Wireless Mouse", price=50.00, stock_available=20),
            Product(sku="SKU-KEYB", name="Mechanical Keyboard", price=150.00, stock_available=10),
            Product(sku="SKU-MON", name="4K Monitor", price=400.00, stock_available=4),
        ]
        db.add_all(products)
        db.flush()

        coupons = [
            Coupon(
                code="SAVE10",
                discount_percent=10.0,
                valid_from=now - timedelta(days=10),
                valid_until=now + timedelta(days=30),
            ),
            Coupon(
                code="SAVE15",
                discount_percent=15.0,
                valid_from=now - timedelta(days=10),
                valid_until=now + timedelta(days=30),
            ),
            Coupon(
                code="EXPIRED20",
                discount_percent=20.0,
                valid_from=now - timedelta(days=30),
                valid_until=now - timedelta(days=1),
            ),
            Coupon(
                code="BOUNDARY50",
                discount_percent=50.0,
                valid_from=now,
                valid_until=now,
            ),
        ]
        db.add_all(coupons)

        shipped_order = Order(
            customer_username="alice",
            status="SHIPPED",
            subtotal=50.0,
            discount_amount=0.0,
            tax_amount=5.0,
            shipping_fee=15.0,
            order_total=70.0,
            idempotency_key="seed-shipped-order-1",
        )
        db.add(shipped_order)
        db.flush()
        db.add(
            OrderItem(
                order_id=shipped_order.id,
                product_id=products[1].id,
                quantity=1,
                unit_price=50.0,
                final_price=50.0,
            )
        )
        db.commit()


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
