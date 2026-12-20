"""FastAPI application exposing OpenAPI 3.1 contract for Order & Inventory SUT."""

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import os
from typing import Annotated

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from sut.app import services
from sut.app.coverage_middleware import CoverageTrackingMiddleware, EndpointCoverageTracker
from sut.app.database import get_db, reset_and_seed_db
from sut.app.schemas import (
    CouponApplyRequest,
    CouponApplyResponse,
    OrderCreateRequest,
    OrderOut,
    ProductCreate,
    ProductDeleteResponse,
    ProductOut,
    TokenRequest,
    TokenResponse,
)

JWT_SECRET = os.getenv("EVALBENCH_JWT_SECRET", "evalbench-local-dev-signing-key-2026")
JWT_ALGORITHM = "HS256"

DEMO_USERS: dict[str, tuple[str, str]] = {
    "alice": ("alice-pass", "customer"),
    "bob": ("bob-pass", "customer"),
    "admin": ("admin-pass", "admin"),
}

security_scheme = HTTPBearer(auto_error=False)


def _current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(security_scheme)],
) -> dict[str, str]:
    if creds is None:
        raise HTTPException(status_code=401, detail="Missing bearer token")
    try:
        payload = jwt.decode(creds.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return {"username": str(payload["sub"]), "role": str(payload["role"])}
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    reset_and_seed_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Order & Inventory Microservice",
        version="1.0.0",
        description="Controlled OpenAPI 3.1 SUT for T-APIT EvalBench.",
        lifespan=_lifespan,
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/auth/token", response_model=TokenResponse)
    def issue_token(payload: TokenRequest) -> TokenResponse:
        user_entry = DEMO_USERS.get(payload.username)
        if user_entry is None or user_entry[0] != payload.password:
            raise HTTPException(status_code=401, detail="Invalid credentials")
        exp = datetime.now(timezone.utc) + timedelta(hours=2)
        token = jwt.encode(
            {"sub": payload.username, "role": user_entry[1], "exp": exp},
            JWT_SECRET,
            algorithm=JWT_ALGORITHM,
        )
        return TokenResponse(access_token=token, role=user_entry[1])

    @app.get("/products", response_model=list[ProductOut])
    def get_products(
        db: Annotated[Session, Depends(get_db)],
        limit: int = Query(default=20),
        sort_by: str | None = Query(default=None),
        order: str = Query(default="asc"),
    ):
        return services.list_products(db, limit=limit, sort_by=sort_by, order=order)

    @app.post("/products", response_model=ProductOut, status_code=201)
    def post_product(
        payload: ProductCreate,
        db: Annotated[Session, Depends(get_db)],
        _user: Annotated[dict[str, str], Depends(_current_user)],
    ):
        return services.create_product(db, payload)

    @app.get("/products/{product_id}", response_model=ProductOut)
    def get_product(product_id: int, db: Annotated[Session, Depends(get_db)]):
        return services.get_product(db, product_id)

    @app.delete("/products/{product_id}", response_model=ProductDeleteResponse)
    def remove_product(
        product_id: int,
        db: Annotated[Session, Depends(get_db)],
        _user: Annotated[dict[str, str], Depends(_current_user)],
    ):
        return services.delete_product(db, product_id)

    @app.post("/coupons/apply", response_model=CouponApplyResponse)
    def apply_coupon(
        payload: CouponApplyRequest,
        db: Annotated[Session, Depends(get_db)],
        _user: Annotated[dict[str, str], Depends(_current_user)],
    ):
        return services.apply_coupon(db, payload)

    @app.post("/orders", response_model=OrderOut, status_code=201)
    def post_order(
        payload: OrderCreateRequest,
        db: Annotated[Session, Depends(get_db)],
        user: Annotated[dict[str, str], Depends(_current_user)],
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ):
        return services.create_order(
            db,
            customer_username=user["username"],
            payload=payload,
            idempotency_key=idempotency_key,
        )

    @app.get("/orders/{order_id}", response_model=OrderOut)
    def get_order(
        order_id: int,
        db: Annotated[Session, Depends(get_db)],
        user: Annotated[dict[str, str], Depends(_current_user)],
    ):
        return services.get_order(db, order_id, requester=user)

    @app.patch("/orders/{order_id}/cancel", response_model=OrderOut)
    def cancel_order(
        order_id: int,
        db: Annotated[Session, Depends(get_db)],
        user: Annotated[dict[str, str], Depends(_current_user)],
    ):
        return services.cancel_order(db, order_id, requester=user)

    target_ops: set[tuple[str, str]] = set()
    for route in app.routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", None) or set()
        if path in ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc", "/health"):
            continue
        for m in methods:
            if m in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                target_ops.add((m, path))

    tracker = EndpointCoverageTracker(target_operations=target_ops)
    app.state.coverage_tracker = tracker
    app.add_middleware(CoverageTrackingMiddleware, tracker=tracker)

    return app


app = create_app()
