import json
import logging
from pathlib import Path
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.models import Dish, Restaurant

logger = logging.getLogger(__name__)


def seed_database(db: Session, data_dir: Path | None = None, force: bool = False) -> dict[str, int]:
    """Idempotently seed restaurants (R001-R120) and dishes (D0001-D3000)."""
    settings = get_settings()
    base = data_dir or settings.data_dir

    existing_restaurants = db.scalar(select(func.count(Restaurant.id))) or 0
    existing_dishes = db.scalar(select(func.count(Dish.id))) or 0

    if not force and existing_restaurants >= 120 and existing_dishes >= 3000:
        return {"restaurants": existing_restaurants, "dishes": existing_dishes, "seeded": 0}

    restaurants_path = base / "restaurants.json"
    dishes_path = base / "dishes.json"
    if not restaurants_path.exists() or not dishes_path.exists():
        raise FileNotFoundError(f"Dataset files not found in {base}")

    restaurants_data = json.loads(restaurants_path.read_text(encoding="utf-8"))
    dishes_data = json.loads(dishes_path.read_text(encoding="utf-8"))

    added_r = 0
    for row in restaurants_data:
        obj = db.get(Restaurant, row["id"])
        if obj is None:
            db.add(
                Restaurant(
                    id=row["id"],
                    name=row["name"],
                    city=row["city"],
                    cuisine=row["cuisine"],
                    description=row.get("description", ""),
                    lat=float(row["lat"]),
                    lng=float(row["lng"]),
                    rating=float(row["rating"]),
                    open_hours=row.get("open_hours", "10:00-23:00"),
                    is_open=bool(row.get("is_open", True)),
                    price_band=int(row.get("price_band", 2)),
                )
            )
            added_r += 1
        elif force:
            obj.name = row["name"]
            obj.city = row["city"]
            obj.cuisine = row["cuisine"]
            obj.description = row.get("description", "")
            obj.lat = float(row["lat"])
            obj.lng = float(row["lng"])
            obj.rating = float(row["rating"])
            obj.open_hours = row.get("open_hours", "10:00-23:00")
            obj.is_open = bool(row.get("is_open", True))
            obj.price_band = int(row.get("price_band", 2))

    db.flush()

    existing_dish_ids = set(db.scalars(select(Dish.id)).all()) if not force else set()
    added_d = 0
    for row in dishes_data:
        if row["id"] in existing_dish_ids:
            continue
        obj = db.get(Dish, row["id"]) if force else None
        if obj is None:
            db.add(
                Dish(
                    id=row["id"],
                    restaurant_id=row["restaurant_id"],
                    name=row["name"],
                    veg_type=row["veg_type"],
                    jain_friendly=bool(row.get("jain_friendly", False)),
                    spice_level=int(row.get("spice_level", 2)),
                    allergens=list(row.get("allergens") or []),
                    price=int(row["price"]),
                    prep_minutes=int(row.get("prep_minutes", 15)),
                    rating=float(row.get("rating", 4.0)),
                )
            )
            added_d += 1
        else:
            obj.restaurant_id = row["restaurant_id"]
            obj.name = row["name"]
            obj.veg_type = row["veg_type"]
            obj.jain_friendly = bool(row.get("jain_friendly", False))
            obj.spice_level = int(row.get("spice_level", 2))
            obj.allergens = list(row.get("allergens") or [])
            obj.price = int(row["price"])
            obj.prep_minutes = int(row.get("prep_minutes", 15))
            obj.rating = float(row.get("rating", 4.0))

    db.commit()
    total_r = db.scalar(select(func.count(Restaurant.id))) or 0
    total_d = db.scalar(select(func.count(Dish.id))) or 0
    logger.info("Seeded DB: +%d restaurants (%d total), +%d dishes (%d total)", added_r, total_r, added_d, total_d)
    return {"restaurants": total_r, "dishes": total_d, "seeded": added_r + added_d}


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    init_db()
    with SessionLocal() as db:
        result = seed_database(db, force=False)
        print(f"Seed complete: {result}")


if __name__ == "__main__":
    main()
