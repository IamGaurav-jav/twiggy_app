import asyncio
import logging
from datetime import timedelta
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import Order, OrderEvent, utcnow

logger = logging.getLogger(__name__)

ORDER_LIFECYCLE = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
]

STEP_NOTES = {
    "PLACED": "Order received by Twiggy.",
    "ACCEPTED": "Restaurant accepted your order and started the ticket.",
    "PREPARING": "Chef is preparing your dishes fresh.",
    "OUT_FOR_DELIVERY": "Delivery partner picked up your order and is on the way.",
    "DELIVERED": "Order delivered! Enjoy your meal.",
    "CANCELLED": "Order was cancelled before preparation started.",
}

CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED"}


class OrderEventBus:
    """In-process pub/sub pushing real-time order transitions to SSE listeners."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}

    def subscribe(self, order_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)
        self._subscribers.setdefault(order_id, set()).add(q)
        return q

    def unsubscribe(self, order_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(order_id)
        if not subs:
            return
        subs.discard(q)
        if not subs:
            self._subscribers.pop(order_id, None)

    def publish(self, order_id: str, payload: dict[str, Any]) -> None:
        subs = list(self._subscribers.get(order_id, ()))
        for q in subs:
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass


event_bus = OrderEventBus()


def advance_order_if_due(db: Session, order: Order, step_seconds: int | None = None) -> bool:
    """Deterministic timestamp-based progression so orders stay accurate even across restarts."""
    if order.status in ("DELIVERED", "CANCELLED"):
        return False
    if order.status not in ORDER_LIFECYCLE:
        return False

    settings = get_settings()
    step = step_seconds if step_seconds is not None else settings.simulator_step_seconds
    if step <= 0:
        return False

    now = utcnow()
    elapsed = (now - order.created_at).total_seconds()
    target_idx = min(int(elapsed // step), len(ORDER_LIFECYCLE) - 1)
    current_idx = ORDER_LIFECYCLE.index(order.status)

    if target_idx <= current_idx:
        return False

    changed = False
    for idx in range(current_idx + 1, target_idx + 1):
        new_status = ORDER_LIFECYCLE[idx]
        ts = order.created_at + timedelta(seconds=idx * step)
        order.status = new_status
        order.status_updated_at = ts
        db.add(
            OrderEvent(
                order_id=order.id,
                status=new_status,
                note=STEP_NOTES[new_status],
                timestamp=ts,
            )
        )
        changed = True

    if changed:
        db.commit()
        db.refresh(order)
    return changed


def serialize_order(order: Order) -> dict[str, Any]:
    return {
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant_name,
        "status": order.status,
        "delivery_address": order.delivery_address,
        "subtotal": order.subtotal,
        "delivery_fee": order.delivery_fee,
        "taxes": order.taxes,
        "total": order.total,
        "eta_minutes": order.eta_minutes,
        "cancellable": order.status in CANCELLABLE_STATUSES,
        "items": [
            {
                "dish_id": it.dish_id,
                "name": it.dish_name,
                "quantity": it.quantity,
                "unit_price": it.unit_price,
                "line_total": it.unit_price * it.quantity,
            }
            for it in order.items
        ],
        "events": [
            {
                "status": ev.status,
                "note": ev.note,
                "timestamp": ev.timestamp.isoformat() + "Z",
            }
            for ev in order.events
        ],
        "status_updated_at": order.status_updated_at.isoformat() + "Z",
        "created_at": order.created_at.isoformat() + "Z",
    }


async def simulator_loop(stop_event: asyncio.Event) -> None:
    """Background loop ticking active orders and broadcasting updates to SSE streams."""
    settings = get_settings()
    poll_interval = max(2.0, min(5.0, settings.simulator_step_seconds / 2.0))
    while not stop_event.is_set():
        try:
            with SessionLocal() as db:
                active = db.scalars(
                    select(Order).where(Order.status.notin_(["DELIVERED", "CANCELLED"]))
                ).all()
                for order in active:
                    if advance_order_if_due(db, order):
                        event_bus.publish(order.id, serialize_order(order))
        except Exception as exc:
            logger.warning("Order simulator tick error: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
        except asyncio.TimeoutError:
            pass
