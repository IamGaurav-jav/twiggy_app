import asyncio
import json
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db import SessionLocal, get_db
from app.models import Dish, Restaurant, User
from app.schemas import AddToCartRequest, PlaceOrderRequest, PreviewOrderRequest, UpdateCartItemRequest
from app.services import commerce
from app.services.guardrails import GuardrailError
from app.services.simulator import event_bus
from app.services.suggestions import get_suggestions

router = APIRouter(prefix="/api", tags=["commerce"])


def _handle_err(err: GuardrailError) -> HTTPException:
    return HTTPException(status_code=err.http_status, detail=err.to_dict())


@router.get("/health")
def health(db: Session = Depends(get_db)):
    r_count = db.scalar(select(func.count(Restaurant.id))) or 0
    d_count = db.scalar(select(func.count(Dish.id))) or 0
    return {"status": "ok", "restaurants": r_count, "dishes": d_count}


@router.get("/restaurants")
def api_search_restaurants(
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_price_band: int | None = Query(default=None, ge=1, le=4),
    max_price: int | None = Query(default=None, ge=1),
    max_eta_minutes: int | None = Query(default=None, ge=5),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    diet: str | None = None,
    open_only: bool = True,
    limit: int = Query(default=20, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.search_restaurants(
            db,
            user,
            query=query,
            city=city,
            cuisine=cuisine,
            min_rating=min_rating,
            max_price_band=max_price_band,
            max_price=max_price,
            max_eta_minutes=max_eta_minutes,
            min_spice=min_spice,
            diet=diet,
            open_only=open_only,
            limit=limit,
        )
    except (GuardrailError, ValueError) as exc:
        if isinstance(exc, GuardrailError):
            raise _handle_err(exc)
        raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": str(exc)})


@router.get("/restaurants/{restaurant_id}/menu")
def api_get_menu(
    restaurant_id: str,
    query: str | None = None,
    veg_type: str | None = None,
    jain_friendly: bool | None = None,
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_price: int | None = Query(default=None, ge=1),
    max_eta_minutes: int | None = Query(default=None, ge=5),
    safe_only: bool = True,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.get_menu(
            db,
            user,
            restaurant_id,
            query=query,
            veg_type=veg_type,
            jain_friendly=jain_friendly,
            min_spice=min_spice,
            max_spice=max_spice,
            max_price=max_price,
            max_eta_minutes=max_eta_minutes,
            safe_only=safe_only,
        )
    except GuardrailError as err:
        raise _handle_err(err)


@router.get("/cart")
def api_view_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return commerce.view_cart(db, user)


@router.post("/cart/items")
def api_add_to_cart(
    payload: AddToCartRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.add_to_cart(db, user, payload.dish_id, payload.quantity)
    except GuardrailError as err:
        raise _handle_err(err)


@router.patch("/cart/items/{dish_id}")
def api_update_cart_item(
    dish_id: str,
    payload: UpdateCartItemRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.update_cart_item(db, user, dish_id, payload.quantity)
    except GuardrailError as err:
        raise _handle_err(err)


@router.delete("/cart/items/{dish_id}")
def api_remove_cart_item(
    dish_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.remove_from_cart(db, user, dish_id)
    except GuardrailError as err:
        raise _handle_err(err)


@router.delete("/cart")
def api_clear_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return commerce.clear_cart(db, user)


@router.post("/orders/preview")
def api_preview_order(
    payload: PreviewOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.preview_order(db, user, delivery_address=payload.delivery_address)
    except GuardrailError as err:
        raise _handle_err(err)


@router.post("/orders")
def api_place_order(
    payload: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.place_order(
            db,
            user,
            confirmation_id=payload.confirmation_id,
            confirm_high_value=payload.confirm_high_value,
        )
    except GuardrailError as err:
        raise _handle_err(err)


@router.get("/orders")
def api_list_orders(
    limit: int = Query(default=15, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {"orders": commerce.list_orders(db, user, limit=limit)}


@router.get("/orders/{order_id}")
def api_track_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.track_order(db, user, order_id)
    except GuardrailError as err:
        raise _handle_err(err)


@router.post("/orders/{order_id}/cancel")
def api_cancel_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.cancel_order(db, user, order_id)
    except GuardrailError as err:
        raise _handle_err(err)


@router.get("/orders/{order_id}/stream")
async def api_order_stream(
    order_id: str,
    request: Request,
    user: User = Depends(get_current_user),
):
    """SSE endpoint pushing live order status updates into the Genie UI chat."""
    with SessionLocal() as db:
        try:
            initial = commerce.track_order(db, user, order_id)["order"]
        except GuardrailError as err:
            raise _handle_err(err)

    async def event_generator():
        q = event_bus.subscribe(order_id)
        try:
            yield f"data: {json.dumps(initial)}\n\n"
            if initial["status"] in ("DELIVERED", "CANCELLED"):
                return
            while True:
                if await request.is_disconnected():
                    break
                try:
                    update = await asyncio.wait_for(q.get(), timeout=8.0)
                    yield f"data: {json.dumps(update)}\n\n"
                    if update.get("status") in ("DELIVERED", "CANCELLED"):
                        break
                except asyncio.TimeoutError:
                    # Keepalive + re-check timestamp progression
                    with SessionLocal() as db:
                        fresh = commerce.track_order(db, user, order_id)["order"]
                    yield f"data: {json.dumps(fresh)}\n\n"
                    if fresh.get("status") in ("DELIVERED", "CANCELLED"):
                        break
        finally:
            event_bus.unsubscribe(order_id, q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/suggestions")
async def api_suggestions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await get_suggestions(db, user)
