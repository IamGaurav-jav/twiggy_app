from typing import Literal
from pydantic import BaseModel, Field, field_validator

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]

CANONICAL_ALLERGENS = {
    "dairy",
    "egg",
    "gluten",
    "peanut",
    "shellfish",
    "soy",
    "tree_nut",
}

ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "nuts": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "butter": "dairy",
    "cheese": "dairy",
    "paneer": "dairy",
    "ghee": "dairy",
    "cream": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "gluten": "gluten",
    "wheat": "gluten",
    "maida": "gluten",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "tofu": "soy",
}


def normalize_diet(diet: str | None) -> str:
    d = (diet or "veg").strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    mapping = {
        "veg": "veg",
        "vegetarian": "veg",
        "jain": "jain",
        "jainfriendly": "jain",
        "egg": "eggetarian",
        "eggetarian": "eggetarian",
        "nonveg": "nonveg",
        "nonvegetarian": "nonveg",
        "anything": "nonveg",
    }
    if d not in mapping:
        raise ValueError(f"Unsupported diet '{diet}'. Use one of: veg, jain, eggetarian, nonveg.")
    return mapping[d]


def normalize_allergen(item: str) -> str:
    cleaned = item.strip().lower().replace("-", "_")
    if cleaned in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[cleaned]
    spaced = cleaned.replace("_", " ")
    if spaced in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[spaced]
    return cleaned


def normalize_allergens(items: list[str] | None) -> list[str]:
    if not items:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        if not raw or not str(raw).strip():
            continue
        norm = normalize_allergen(str(raw))
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


# ---- Auth & Profile ----

class EvalTokenRequest(BaseModel):
    diet: str = Field(default="veg", description="veg | jain | eggetarian | nonveg")
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru")
    budget: int = Field(default=500, ge=50, le=50000)
    address: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    name: str | None = None

    @field_validator("diet")
    @classmethod
    def _val_diet(cls, v: str) -> str:
        return normalize_diet(v)

    @field_validator("allergens")
    @classmethod
    def _val_allergens(cls, v: list[str]) -> list[str]:
        return normalize_allergens(v)


class SignupRequest(BaseModel):
    email: str = Field(min_length=4, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(default="Twiggy User", min_length=1, max_length=120)
    city: str = Field(default="Bengaluru")
    address: str | None = None
    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list)
    default_budget: int = Field(default=500, ge=50, le=50000)

    @field_validator("diet")
    @classmethod
    def _val_diet(cls, v: str) -> str:
        return normalize_diet(v)

    @field_validator("allergens")
    @classmethod
    def _val_allergens(cls, v: list[str]) -> list[str]:
        return normalize_allergens(v)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    city: str | None = None
    address: str | None = Field(default=None, min_length=5, max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: str | None = None
    allergens: list[str] | None = None
    default_budget: int | None = Field(default=None, ge=50, le=50000)

    @field_validator("diet")
    @classmethod
    def _val_diet(cls, v: str | None) -> str | None:
        return normalize_diet(v) if v is not None else None

    @field_validator("allergens")
    @classmethod
    def _val_allergens(cls, v: list[str] | None) -> list[str] | None:
        return normalize_allergens(v) if v is not None else None


class CreateTokenRequest(BaseModel):
    label: str = Field(default="mcp-client", min_length=1, max_length=64)
    expires_days: int | None = Field(default=30, ge=1, le=365)


# ---- Commerce ----

class AddToCartRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=32)
    quantity: int = Field(default=1, ge=1, le=25)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=25)


class PreviewOrderRequest(BaseModel):
    delivery_address: str | None = Field(default=None, max_length=300)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=128)
    confirm_high_value: bool = Field(default=False)


# ---- Chat ----

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None
    confirm_action: bool | None = None
