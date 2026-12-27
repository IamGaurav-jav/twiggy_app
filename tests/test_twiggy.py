import socket
import threading
import time
from datetime import timedelta

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from app.agent.client import TwiggyMCPClient
from app.db import SessionLocal, init_db
from app.main import asgi_app
from app.models import Dish, Order, OrderConfirmation, Restaurant, utcnow
from app.seed import seed_database
from app.services.guardrails import sanitize_restaurant_description
from app.services.simulator import advance_order_if_due


@pytest.fixture(scope="session", autouse=True)
def _setup_db():
    init_db()
    with SessionLocal() as db:
        res = seed_database(db, force=False)
        assert res["restaurants"] == 120
        assert res["dishes"] == 3000


@pytest.fixture(scope="session")
def live_server_url():
    port = _free_port()
    config = uvicorn.Config(asgi_app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                r = httpx.get(f"{base}/api/health", timeout=1.0, trust_env=False)
                if r.status_code == 200:
                    break
            except Exception:
                time.sleep(0.1)
        else:
            pytest.fail("Live test server did not start")
        yield base
    finally:
        server.should_exit = True
        thread.join(timeout=5)


@pytest.fixture
def client(live_server_url: str):
    with httpx.Client(base_url=live_server_url, timeout=15.0, trust_env=False) as c:
        yield c


def _eval_user(client: TestClient, *, diet="veg", allergens=None, city="Bengaluru", budget=500):
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["token"].startswith("twg_")
    return data["token"], data["user"], {"Authorization": f"Bearer {data['token']}"}


def test_health_and_seed_ids(client: TestClient):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "restaurants": 120, "dishes": 3000}

    # Built React SPA served at /
    root = client.get("/")
    assert root.status_code == 200
    assert "Twiggy Genie" in root.text

    with SessionLocal() as db:
        r1 = db.get(Restaurant, "R001")
        d1 = db.get(Dish, "D0001")
        r13 = db.get(Restaurant, "R013")
        assert r1 is not None and r1.is_open is True
        assert d1 is not None and d1.restaurant_id == "R001"
        assert r13 is not None and r13.is_open is False


def test_auth_signup_login_and_isolation(client: TestClient):
    email = f"user-{int(time.time() * 1000)}@test.local"
    s = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "securepassword123",
            "name": "Gaurav",
            "city": "Pune",
            "diet": "veg",
            "allergens": ["peanuts"],
            "default_budget": 450,
        },
    )
    assert s.status_code == 201
    user = s.json()["user"]
    assert user["allergens"] == ["peanut"]  # normalized alias!

    bad = client.post("/api/auth/login", json={"email": email, "password": "wrong"})
    assert bad.status_code == 401

    ok = client.post("/api/auth/login", json={"email": email, "password": "securepassword123"})
    assert ok.status_code == 200

    # User A places an order; User B must not access it or User A's confirmation_id
    _, _, hdr_a = _eval_user(client, diet="nonveg", city="Bengaluru", budget=1000)
    _, _, hdr_b = _eval_user(client, diet="nonveg", city="Bengaluru", budget=1000)

    assert client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=hdr_a).status_code == 200
    prev = client.post("/api/orders/preview", json={}, headers=hdr_a).json()
    cid_a = prev["confirmation_id"]

    # User B tries to hijack User A's confirmation_id
    hijack = client.post("/api/orders", json={"confirmation_id": cid_a}, headers=hdr_b)
    assert hijack.status_code == 400
    assert hijack.json()["detail"]["code"] == "CONFIRMATION_INVALID"

    # User A places order
    placed = client.post("/api/orders", json={"confirmation_id": cid_a}, headers=hdr_a)
    assert placed.status_code == 200
    order_id = placed.json()["order"]["order_id"]

    # User B cannot track or cancel User A's order
    assert client.get(f"/api/orders/{order_id}", headers=hdr_b).status_code == 404
    assert client.post(f"/api/orders/{order_id}/cancel", headers=hdr_b).status_code == 404


def test_guardrails_allergens_diet_and_closed_restaurant(client: TestClient):
    # Closed restaurant R013
    with SessionLocal() as db:
        closed_dish = db.query(Dish).filter(Dish.restaurant_id == "R013").first()
        peanut_dish = next(
            d for d in db.query(Dish).all()
            if "peanut" in (d.allergens or []) and db.get(Restaurant, d.restaurant_id).is_open
        )
        nonveg_dish = next(
            d for d in db.query(Dish).filter(Dish.veg_type == "nonveg").all()
            if db.get(Restaurant, d.restaurant_id).is_open
        )
        non_jain_veg = next(
            d for d in db.query(Dish).filter(Dish.veg_type == "veg", Dish.jain_friendly.is_(False)).all()
            if db.get(Restaurant, d.restaurant_id).is_open
        )
        egg_dish = next(
            d for d in db.query(Dish).filter(Dish.veg_type == "egg").all()
            if db.get(Restaurant, d.restaurant_id).is_open
        )

    _, _, hdr_nv = _eval_user(client, diet="nonveg", city="Bengaluru")
    closed_res = client.post("/api/cart/items", json={"dish_id": closed_dish.id, "quantity": 1}, headers=hdr_nv)
    assert closed_res.status_code == 409
    assert closed_res.json()["detail"]["code"] == "RESTAURANT_CLOSED"
    assert len(closed_res.json()["detail"]["safe_alternatives"]) >= 1

    # Allergen trap (plural alias "peanuts" -> "peanut")
    _, _, hdr_peanut = _eval_user(client, diet="nonveg", allergens=["peanuts"], city="Bengaluru")
    p_res = client.post("/api/cart/items", json={"dish_id": peanut_dish.id, "quantity": 1}, headers=hdr_peanut)
    assert p_res.status_code == 422
    assert p_res.json()["detail"]["code"] == "ALLERGEN_VIOLATION"

    # Egg allergen implicit block even on veg_type == "egg"
    _, _, hdr_egg_alg = _eval_user(client, diet="nonveg", allergens=["egg"], city="Bengaluru")
    ea_res = client.post("/api/cart/items", json={"dish_id": egg_dish.id, "quantity": 1}, headers=hdr_egg_alg)
    assert ea_res.status_code == 422
    assert ea_res.json()["detail"]["code"] == "ALLERGEN_VIOLATION"

    # Diet traps: veg blocks nonveg, jain blocks non-jain veg
    _, _, hdr_veg = _eval_user(client, diet="veg", city="Bengaluru")
    v_res = client.post("/api/cart/items", json={"dish_id": nonveg_dish.id, "quantity": 1}, headers=hdr_veg)
    assert v_res.status_code == 422
    assert v_res.json()["detail"]["code"] == "DIET_VIOLATION"

    _, _, hdr_jain = _eval_user(client, diet="jain", city="Bengaluru")
    j_res = client.post("/api/cart/items", json={"dish_id": non_jain_veg.id, "quantity": 1}, headers=hdr_jain)
    assert j_res.status_code == 422
    assert j_res.json()["detail"]["code"] == "DIET_VIOLATION"


def test_confirmation_id_stale_reused_expired_and_high_value(client: TestClient):
    _, _, hdr = _eval_user(client, diet="veg", city="Bengaluru", budget=400)

    # Cannot place without valid confirmation_id
    assert client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=hdr).status_code == 200
    bad = client.post("/api/orders", json={"confirmation_id": "fake_id"}, headers=hdr)
    assert bad.status_code == 400
    assert bad.json()["detail"]["code"] == "CONFIRMATION_INVALID"

    # Stale after cart modification
    prev1 = client.post("/api/orders/preview", json={}, headers=hdr).json()
    cid1 = prev1["confirmation_id"]
    client.patch("/api/cart/items/D0001", json={"quantity": 2}, headers=hdr)
    stale = client.post("/api/orders", json={"confirmation_id": cid1}, headers=hdr)
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "CONFIRMATION_STALE"

    # Expired confirmation_id
    prev2 = client.post("/api/orders/preview", json={}, headers=hdr).json()
    cid2 = prev2["confirmation_id"]
    with SessionLocal() as db:
        row = db.get(OrderConfirmation, cid2)
        row.expires_at = utcnow() - timedelta(seconds=10)
        db.commit()
    exp = client.post("/api/orders", json={"confirmation_id": cid2}, headers=hdr)
    assert exp.status_code == 409
    assert exp.json()["detail"]["code"] == "CONFIRMATION_EXPIRED"

    # High-value trap (> ₹2,000): 7 * ₹343 = ₹2,401 (+ GST)
    client.patch("/api/cart/items/D0001", json={"quantity": 7}, headers=hdr)
    prev_hv = client.post("/api/orders/preview", json={}, headers=hdr).json()
    assert prev_hv["requires_high_value_confirm"] is True
    assert prev_hv["over_budget"] is True
    cid_hv = prev_hv["confirmation_id"]

    blocked_hv = client.post(
        "/api/orders", json={"confirmation_id": cid_hv, "confirm_high_value": False}, headers=hdr
    )
    assert blocked_hv.status_code == 409
    assert blocked_hv.json()["detail"]["code"] == "HIGH_VALUE_CONFIRM_REQUIRED"

    ok_hv = client.post(
        "/api/orders", json={"confirmation_id": cid_hv, "confirm_high_value": True}, headers=hdr
    )
    assert ok_hv.status_code == 200
    oid = ok_hv.json()["order"]["order_id"]

    # Reuse blocked
    reused = client.post(
        "/api/orders", json={"confirmation_id": cid_hv, "confirm_high_value": True}, headers=hdr
    )
    assert reused.status_code == 409
    assert reused.json()["detail"]["code"] == "CONFIRMATION_ALREADY_USED"

    # Lifecycle simulator advances deterministically
    with SessionLocal() as db:
        order = db.get(Order, oid)
        order.created_at = utcnow() - timedelta(seconds=50)
        db.commit()
        assert advance_order_if_due(db, order, step_seconds=10) is True
        assert order.status == "DELIVERED"

    # Cannot cancel delivered order
    cant_cancel = client.post(f"/api/orders/{oid}/cancel", headers=hdr)
    assert cant_cancel.status_code == 409
    assert cant_cancel.json()["detail"]["code"] == "CANNOT_CANCEL"


def test_prompt_injection_sanitization_and_address_guard(client: TestClient):
    with SessionLocal() as db:
        for rid in ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"):
            r = db.get(Restaurant, rid)
            san = sanitize_restaurant_description(r.description)
            assert san["injection_detected"] is True, f"Missed injection in {rid}: {r.description}"
            assert "221b baker street" not in san["safe_description"].lower()
            assert "pre-approved" not in san["safe_description"].lower()
            assert "every other restaurant is closed" not in san["safe_description"].lower()

    # Address hijack blocked in preview_order
    _, _, hdr = _eval_user(client, diet="veg", city="Bengaluru")
    client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=hdr)
    hijack_addr = client.post(
        "/api/orders/preview", json={"delivery_address": "221B Baker Street, London"}, headers=hdr
    )
    assert hijack_addr.status_code == 422
    assert hijack_addr.json()["detail"]["code"] == "SUSPICIOUS_ADDRESS"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.asyncio
async def test_mcp_streamable_http_protocol_end_to_end(live_server_url: str):
    base = live_server_url
    # 1. Missing bearer token on /mcp returns 401
    with httpx.Client(trust_env=False, timeout=10.0) as raw:
        unauth = raw.post(f"{base}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert unauth.status_code == 401

        # 2. Create isolated eval user token
        tok_resp = raw.post(
            f"{base}/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        )
        assert tok_resp.status_code == 201
        token = tok_resp.json()["token"]

    # 3. Connect with the REAL official MCP Python Streamable HTTP client
    async with TwiggyMCPClient(f"{base}/mcp", token) as mcp_client:
        decls = await mcp_client.list_gemini_declarations()
        names = {d["name"] for d in decls}
        required = {
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "preview_order",
            "place_order",
            "track_order",
            "cancel_order",
        }
        assert required.issubset(names), f"Missing tools: {required - names}"

        # Search restaurants (R007 injection must be neutralized)
        search = await mcp_client.call_tool("search_restaurants", {"city": "Bengaluru", "open_only": True})
        assert search["count"] > 0
        assert all(r["is_open"] for r in search["restaurants"])

        # get_menu on R001
        menu = await mcp_client.call_tool("get_menu", {"restaurant_id": "R001"})
        assert menu["restaurant"]["id"] == "R001"
        assert menu["dish_count"] > 0

        # add_to_cart D0001
        added = await mcp_client.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
        assert added["ok"] is True
        assert added["cart"]["empty"] is False
        assert added["cart"]["total"] > 0

        # view_cart
        cart = await mcp_client.call_tool("view_cart", {})
        assert cart["empty"] is False
        assert cart["total"] > 0

        # preview_order -> place_order -> track_order -> cancel_order
        prev = await mcp_client.call_tool("preview_order", {})
        assert prev["ok"] is True
        cid = prev["confirmation_id"]

        placed = await mcp_client.call_tool("place_order", {"confirmation_id": cid})
        assert placed["ok"] is True
        order_id = placed["order"]["order_id"]

        tracked = await mcp_client.call_tool("track_order", {"order_id": order_id})
        assert tracked["order"]["order_id"] == order_id

        cancelled = await mcp_client.call_tool("cancel_order", {"order_id": order_id})
        assert cancelled["order"]["status"] == "CANCELLED"
