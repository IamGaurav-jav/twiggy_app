import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_city_defaults
from app.db import get_db
from app.models import ApiToken, User, utcnow
from app.schemas import normalize_allergens, normalize_diet


def hash_password(password: str, salt: str | None = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 120_000)
    return f"pbkdf2_sha256${salt_hex}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt_hex, expected_hex = stored_hash.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 120_000)
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def mint_api_token(db: Session, user_id: str, label: str = "web", expires_days: int | None = 30) -> str:
    raw = f"twg_{secrets.token_urlsafe(32)}"
    expires_at = (utcnow() + timedelta(days=expires_days)) if expires_days else None
    token_row = ApiToken(
        id=f"tok_{uuid.uuid4().hex[:16]}",
        user_id=user_id,
        token_hash=hash_token(raw),
        token_prefix=raw[:12],
        label=label,
        expires_at=expires_at,
    )
    db.add(token_row)
    db.commit()
    return raw


def create_user(
    db: Session,
    *,
    email: str,
    password: str,
    name: str,
    city: str,
    diet: str,
    allergens: list[str] | None,
    default_budget: int = 500,
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
    is_eval_user: bool = False,
) -> User:
    defaults = get_city_defaults(city)
    user = User(
        id=f"usr_{uuid.uuid4().hex[:16]}",
        email=email.strip().lower(),
        password_hash=hash_password(password),
        name=name.strip() or "Twiggy User",
        city=str(defaults["city"]),
        address=(address or str(defaults["address"])).strip(),
        lat=float(lat if lat is not None else defaults["lat"]),
        lng=float(lng if lng is not None else defaults["lng"]),
        diet=normalize_diet(diet),
        allergens=normalize_allergens(allergens),
        default_budget=int(default_budget),
        is_eval_user=is_eval_user,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "city": user.city,
        "address": user.address,
        "lat": user.lat,
        "lng": user.lng,
        "diet": user.diet,
        "allergens": normalize_allergens(user.allergens),
        "budget": user.default_budget,
        "default_budget": user.default_budget,
        "is_eval_user": user.is_eval_user,
    }


def extract_bearer_token(auth_header: str | None) -> str | None:
    if not auth_header:
        return None
    parts = auth_header.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    return None


def resolve_user_by_token(db: Session, raw_token: str | None) -> User | None:
    if not raw_token:
        return None
    digest = hash_token(raw_token)
    tok = db.scalar(select(ApiToken).where(ApiToken.token_hash == digest))
    if tok is None:
        return None
    if tok.expires_at is not None and tok.expires_at < utcnow():
        return None
    return db.get(User, tok.user_id)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    raw = extract_bearer_token(request.headers.get("authorization"))
    # Allow SSE EventSource clients to pass ?token= when custom headers aren't supported
    if raw is None and request.url.path.endswith("/stream"):
        raw = request.query_params.get("token")
    user = resolve_user_by_token(db, raw)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHORIZED", "message": "Valid Bearer token required."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    request.state.raw_token = raw
    return user
