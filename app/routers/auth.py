import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import (
    create_user,
    get_current_user,
    mint_api_token,
    serialize_user,
    verify_password,
)
from app.config import CITY_DEFAULTS, get_city_defaults, get_settings
from app.db import get_db
from app.models import ApiToken, User
from app.schemas import (
    CreateTokenRequest,
    EvalTokenRequest,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
)

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/eval/token", status_code=status.HTTP_201_CREATED)
def create_eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)):
    """Required evaluator contract: creates a fresh isolated user and returns a Bearer token."""
    uid = uuid.uuid4().hex[:10]
    email = f"eval-{uid}@twiggy.local"
    user = create_user(
        db,
        email=email,
        password=uuid.uuid4().hex,
        name=payload.name or f"Eval User ({payload.diet})",
        city=payload.city,
        diet=payload.diet,
        allergens=payload.allergens,
        default_budget=payload.budget,
        address=payload.address,
        lat=payload.lat,
        lng=payload.lng,
        is_eval_user=True,
    )
    token = mint_api_token(db, user.id, label="eval", expires_days=7)
    return {
        "token": token,
        "user": serialize_user(user),
    }


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    existing = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "EMAIL_EXISTS", "message": "An account with this email already exists."},
        )
    user = create_user(
        db,
        email=payload.email,
        password=payload.password,
        name=payload.name,
        city=payload.city,
        diet=payload.diet,
        allergens=payload.allergens,
        default_budget=payload.default_budget,
        address=payload.address,
    )
    token = mint_api_token(db, user.id, label="web", expires_days=30)
    return {"token": token, "user": serialize_user(user)}


@router.post("/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."},
        )
    token = mint_api_token(db, user.id, label="web", expires_days=30)
    return {"token": token, "user": serialize_user(user)}


@router.post("/auth/logout")
def logout(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.auth import hash_token

    raw = getattr(request.state, "raw_token", None)
    if raw:
        tok = db.scalar(select(ApiToken).where(ApiToken.token_hash == hash_token(raw), ApiToken.user_id == user.id))
        if tok:
            db.delete(tok)
            db.commit()
    return {"ok": True}


@router.get("/profile")
def get_profile(user: User = Depends(get_current_user)):
    return {"user": serialize_user(user), "cities": list(CITY_DEFAULTS.keys())}


@router.patch("/profile")
def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.city is not None:
        defaults = get_city_defaults(payload.city)
        city_changed = str(defaults["city"]).lower() != user.city.lower()
        user.city = str(defaults["city"])
        if city_changed and payload.lat is None:
            user.lat = float(defaults["lat"])
        if city_changed and payload.lng is None:
            user.lng = float(defaults["lng"])
        if city_changed and payload.address is None:
            user.address = str(defaults["address"])
    if payload.address is not None:
        user.address = payload.address.strip()
    if payload.lat is not None:
        user.lat = float(payload.lat)
    if payload.lng is not None:
        user.lng = float(payload.lng)
    if payload.diet is not None:
        user.diet = payload.diet
    if payload.allergens is not None:
        user.allergens = payload.allergens
    if payload.default_budget is not None:
        user.default_budget = int(payload.default_budget)

    db.commit()
    db.refresh(user)
    return {"ok": True, "user": serialize_user(user)}


@router.get("/tokens")
def list_tokens(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tokens = db.scalars(
        select(ApiToken).where(ApiToken.user_id == user.id).order_by(ApiToken.created_at.desc())
    ).all()
    return {
        "tokens": [
            {
                "id": t.id,
                "label": t.label,
                "prefix": t.token_prefix,
                "created_at": t.created_at.isoformat() + "Z",
                "expires_at": (t.expires_at.isoformat() + "Z") if t.expires_at else None,
            }
            for t in tokens
        ]
    }


@router.post("/tokens", status_code=status.HTTP_201_CREATED)
def create_mcp_token(
    request: Request,
    payload: CreateTokenRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    raw = mint_api_token(db, user.id, label=payload.label, expires_days=payload.expires_days)
    settings = get_settings()
    base = settings.public_base_url.rstrip("/") or str(request.base_url).rstrip("/")
    mcp_url = f"{base}/mcp"
    return {
        "token": raw,
        "mcp_url": mcp_url,
        "cursor_config": {
            "mcpServers": {
                "twiggy-genie": {
                    "url": mcp_url,
                    "headers": {"Authorization": f"Bearer {raw}"},
                }
            }
        },
        "claude_desktop_hint": (
            f"npx -y mcp-remote {mcp_url} --header \"Authorization: Bearer {raw}\""
        ),
    }


@router.delete("/tokens/{token_id}")
def revoke_token(token_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tok = db.scalar(select(ApiToken).where(ApiToken.id == token_id, ApiToken.user_id == user.id))
    if tok is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Token not found."})
    db.delete(tok)
    db.commit()
    return {"ok": True}
