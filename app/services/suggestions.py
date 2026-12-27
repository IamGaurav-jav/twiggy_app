from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import Dish, Order, Restaurant, User
from app.services.guardrails import check_dish_safety

IST = timezone(timedelta(hours=5, minutes=30))

# Deterministic fallback weather when offline / Open-Meteo unreachable
CITY_WEATHER_CACHE: dict[str, tuple[datetime, dict[str, Any]]] = {}


def _current_meal_slot() -> dict[str, Any]:
    hour = datetime.now(IST).hour
    if 5 <= hour < 11:
        return {
            "slot": "breakfast",
            "label": "Morning Breakfast",
            "cuisines": ["South Indian", "Healthy"],
            "prompt": "Something light for breakfast under ₹250",
        }
    if 11 <= hour < 16:
        return {
            "slot": "lunch",
            "label": "Quick Lunch",
            "cuisines": ["North Indian", "Biryani", "South Indian"],
            "prompt": "Order a filling lunch under ₹350 that arrives fast",
        }
    if 16 <= hour < 19:
        return {
            "slot": "snacks",
            "label": "Evening Chai & Snacks",
            "cuisines": ["Street Food", "Desserts"],
            "prompt": "Evening snack or dessert under ₹200",
        }
    if 19 <= hour < 23:
        return {
            "slot": "dinner",
            "label": "Dinner Time",
            "cuisines": ["North Indian", "Chinese", "Biryani", "Seafood"],
            "prompt": "Order a tasty dinner under ₹400",
        }
    return {
        "slot": "late_night",
        "label": "Late-Night Cravings",
        "cuisines": ["Biryani", "Chinese", "Desserts"],
        "prompt": "Late-night comfort food under ₹350",
    }


async def _fetch_weather(lat: float, lng: float, city: str) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    cached = CITY_WEATHER_CACHE.get(city)
    if cached and (now - cached[0]).total_seconds() < 900:
        return cached[1]

    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            resp = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lng,
                    "current": "temperature_2m,weather_code",
                    "timezone": "Asia/Kolkata",
                },
            )
            if resp.status_code == 200:
                curr = resp.json().get("current", {})
                temp = curr.get("temperature_2m")
                code = int(curr.get("weather_code", 0))
                if code >= 51:
                    condition, hint = "Rainy", "Hot & spicy comfort food for rainy weather"
                elif temp is not None and temp >= 32:
                    condition, hint = "Warm", "Light, cooling bowls or desserts to beat the heat"
                elif temp is not None and temp <= 20:
                    condition, hint = "Cool", "Warm curries, soups or biryani for the cool breeze"
                else:
                    condition, hint = "Pleasant", "Chef's top-rated local favourites near you"
                info = {
                    "temp_c": round(float(temp), 1) if temp is not None else 26.0,
                    "condition": condition,
                    "suggestion": hint,
                    "source": "open-meteo",
                }
                CITY_WEATHER_CACHE[city] = (now, info)
                return info
    except Exception:
        pass

    fallback = {
        "temp_c": 26.0,
        "condition": "Pleasant",
        "suggestion": "Popular quick bites near you right now",
        "source": "fallback",
    }
    CITY_WEATHER_CACHE[city] = (now, fallback)
    return fallback


async def get_suggestions(db: Session, user: User) -> dict[str, Any]:
    slot = _current_meal_slot()
    weather = await _fetch_weather(user.lat, user.lng, user.city)

    # G2: Preference memory from user's past orders
    past_orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items))
        .where(Order.user_id == user.id, Order.status != "CANCELLED")
        .order_by(Order.created_at.desc())
        .limit(20)
    ).unique().all()

    dish_counts: Counter[tuple[str, str, str, str]] = Counter()
    for o in past_orders:
        for it in o.items:
            dish_counts[(it.dish_id, it.dish_name, o.restaurant_id, o.restaurant_name)] += it.quantity

    usuals: list[dict[str, Any]] = []
    for (dish_id, dish_name, rest_id, rest_name), count in dish_counts.most_common(3):
        dish = db.get(Dish, dish_id)
        rest = db.get(Restaurant, rest_id)
        if not dish or not rest or not rest.is_open:
            continue
        if not check_dish_safety(user.diet, user.allergens, dish.veg_type, dish.jain_friendly, dish.allergens)["safe"]:
            continue
        usuals.append(
            {
                "dish_id": dish_id,
                "dish_name": dish_name,
                "restaurant_id": rest_id,
                "restaurant_name": rest_name,
                "price": dish.price,
                "times_ordered": count,
                "prompt": f"Reorder {dish_name} from {rest_name}",
            }
        )

    # Contextual picks matching time-of-day + city + user safety profile
    open_rests = db.scalars(
        select(Restaurant)
        .options(joinedload(Restaurant.dishes))
        .where(Restaurant.city == user.city, Restaurant.is_open.is_(True))
    ).unique().all()

    picks: list[dict[str, Any]] = []
    for rest in sorted(open_rests, key=lambda r: (0 if r.cuisine in slot["cuisines"] else 1, -r.rating)):
        for d in sorted(rest.dishes, key=lambda x: (-x.rating, x.price)):
            if check_dish_safety(user.diet, user.allergens, d.veg_type, d.jain_friendly, d.allergens)["safe"]:
                if d.price <= max(user.default_budget, 300):
                    picks.append(
                        {
                            "dish_id": d.id,
                            "dish_name": d.name,
                            "restaurant_id": rest.id,
                            "restaurant_name": rest.name,
                            "cuisine": rest.cuisine,
                            "price": d.price,
                            "spice_level": d.spice_level,
                            "rating": d.rating,
                            "prompt": f"Order {d.name} from {rest.name}",
                        }
                    )
                    break
        if len(picks) >= 4:
            break

    available_cuisines = sorted({r.cuisine for r in open_rests})
    preferred = [c for c in slot["cuisines"] if c in available_cuisines]
    featured_cuisine = preferred[0] if preferred else (available_cuisines[0] if available_cuisines else "South Indian")

    quick_prompts = [
        slot["prompt"],
        f"Kuch spicy {user.diet} lao ₹{min(user.default_budget, 350)} ke andar",
        f"Top-rated {featured_cuisine} near me",
    ]
    if usuals:
        quick_prompts.insert(0, f"My usual from {usuals[0]['restaurant_name']}")

    return {
        "time_slot": slot,
        "weather": weather,
        "usuals": usuals,
        "contextual_picks": picks,
        "quick_prompts": quick_prompts,
    }
