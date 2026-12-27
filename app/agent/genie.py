import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from google import genai
from google.genai import types

from app.agent.client import TwiggyMCPClient
from app.agent.prompts import build_system_prompt
from app.config import get_settings
from app.models import ChatMessage, Conversation, Order, User, utcnow

logger = logging.getLogger(__name__)

# Explicit user confirmation matchers (English + Hinglish)
AFFIRMATIVE_RE = re.compile(
    r"^\s*(yes|yep|yeah|yup|confirm|confirmed|go ahead|place (the |my )?order|proceed|ok place|book it|do it|"
    r"haan|ha|han|haa|haanji|haan order kar do|order kar do|confirm kar do|kar do|pakka)\b",
    re.I,
)
NEGATIVE_RE = re.compile(
    r"^\s*(no|nope|cancel|stop|wait|hold on|don't|dont|nahi|mat karo|ruko)\b",
    re.I,
)


def _is_explicit_confirm(text: str, confirm_action: bool | None) -> bool:
    if confirm_action is True:
        return True
    cleaned = (text or "").strip().lower()
    if not cleaned:
        return False
    if NEGATIVE_RE.search(cleaned):
        return False
    if AFFIRMATIVE_RE.search(cleaned):
        return True
    if "confirm ₹" in cleaned or "confirm rs" in cleaned:
        return True
    if "yes, place" in cleaned or "yes please" in cleaned or "place it" in cleaned:
        return True
    return False


def _summarize_tool_result(tool_name: str, result: dict[str, Any]) -> str:
    if result.get("ok") is False or result.get("error"):
        return f"Blocked ({result.get('code') or result.get('error')}): {result.get('message', '')}"
    if tool_name == "search_restaurants":
        inj = result.get("injections_filtered", 0)
        extra = f" · {inj} injection(s) neutralized" if inj else ""
        return f"Found {result.get('count', 0)} open restaurant(s) in {result.get('city', '')}{extra}"
    if tool_name == "get_menu":
        filtered = result.get("unsafe_dishes_filtered", 0)
        extra = f" · {filtered} unsafe dish(es) hidden" if filtered else ""
        return f"{result.get('dish_count', 0)} safe dish(es) from {result.get('restaurant', {}).get('name', '')}{extra}"
    if tool_name in ("add_to_cart", "update_cart_item", "remove_from_cart", "clear_cart"):
        cart = result.get("cart", {})
        if cart.get("empty"):
            return "Cart is now empty"
        return f"Cart: {sum(i['quantity'] for i in cart.get('items', []))} item(s) · ₹{cart.get('total', 0)}"
    if tool_name == "view_cart":
        if result.get("empty"):
            return "Cart is empty"
        return f"{len(result.get('items', []))} dish(es) · Total ₹{result.get('total', 0)}"
    if tool_name == "preview_order":
        hv = " · HIGH-VALUE > ₹2,000" if result.get("requires_high_value_confirm") else ""
        return f"Preview ready ({result.get('confirmation_id', '')[:10]}…) · ₹{result.get('total', 0)}{hv}"
    if tool_name == "place_order":
        o = result.get("order", {})
        return f"Order {o.get('order_id')} placed · Status: {o.get('status')}"
    if tool_name in ("track_order", "cancel_order"):
        o = result.get("order", {})
        return f"Order {o.get('order_id')} · {o.get('status')}"
    if tool_name == "get_past_orders":
        return f"{len(result.get('orders', []))} past order(s)"
    return "Done"


def _past_usual_summary(db: Session, user: User) -> str:
    orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items))
        .where(Order.user_id == user.id, Order.status != "CANCELLED")
        .order_by(Order.created_at.desc())
        .limit(5)
    ).unique().all()
    if not orders:
        return ""
    lines: list[str] = []
    for o in orders[:3]:
        items_str = ", ".join(f"{it.quantity}x {it.dish_name}" for it in o.items)
        lines.append(f"- {o.restaurant_name} ({o.restaurant_id}): {items_str} (₹{o.total})")
    return "\n".join(lines)


def get_or_create_conversation(db: Session, user: User, conversation_id: str | None) -> Conversation:
    if conversation_id:
        conv = db.scalar(
            select(Conversation)
            .options(joinedload(Conversation.messages))
            .where(Conversation.id == conversation_id, Conversation.user_id == user.id)
        )
        if conv is not None:
            return conv

    conv = Conversation(
        id=f"conv_{uuid.uuid4().hex[:16]}",
        user_id=user.id,
        title="New Order Chat",
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def _build_gemini_history(messages: list[ChatMessage], new_user_text: str) -> list[types.Content]:
    contents: list[types.Content] = []
    # Keep last 16 messages for crisp context and low token cost
    for msg in messages[-16:]:
        role = "model" if msg.role == "assistant" else "user"
        contents.append(types.Content(role=role, parts=[types.Part.from_text(text=msg.content)]))
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=new_user_text)]))
    return contents


_DISCOVERED_FLASH_MODELS: list[str] = []
_LAST_WORKING_MODEL: str | None = None


def _discover_flash_models(client: genai.Client) -> list[str]:
    global _DISCOVERED_FLASH_MODELS
    if _DISCOVERED_FLASH_MODELS:
        return list(_DISCOVERED_FLASH_MODELS)
    found: list[str] = []
    try:
        for m in client.models.list():
            name = (getattr(m, "name", "") or "").replace("models/", "")
            low = name.lower()
            if not name or "flash" not in low:
                continue
            if any(skip in low for skip in ("tts", "image", "audio", "live", "embedding", "thinking", "omni", "vision", "robotics")):
                continue
            actions = [str(a).lower() for a in (getattr(m, "supported_actions", None) or [])]
            if actions and not any("generatecontent" in a for a in actions):
                continue
            found.append(name)
        # Prefer flash-lite / stable models first (less 503 load + better free-tier quota), then newer versions
        lite = sorted([n for n in found if "lite" in n.lower()], reverse=True)
        std = sorted([n for n in found if "lite" not in n.lower()], reverse=True)
        _DISCOVERED_FLASH_MODELS = (lite + std)[:12]
    except Exception as exc:
        logger.warning("Gemini model discovery failed: %s", exc)
    return list(_DISCOVERED_FLASH_MODELS)


async def _generate_with_fallback(
    client: genai.Client,
    models: list[str],
    contents: list[types.Content],
    config: types.GenerateContentConfig,
) -> tuple[Any, str]:
    global _LAST_WORKING_MODEL
    errors: list[str] = []
    tried: set[str] = set()
    queue: list[str] = []
    if _LAST_WORKING_MODEL:
        queue.append(_LAST_WORKING_MODEL)
    queue.extend(models)
    discovered = False

    while queue:
        model_name = queue.pop(0)
        if not model_name or model_name in tried:
            continue
        tried.add(model_name)

        active_config = config
        for attempt in range(2):
            try:
                resp = await asyncio.wait_for(
                    asyncio.to_thread(
                        client.models.generate_content,
                        model=model_name,
                        contents=contents,
                        config=active_config,
                    ),
                    timeout=24.0,
                )
                _LAST_WORKING_MODEL = model_name
                return resp, model_name
            except asyncio.TimeoutError:
                errors.append(f"{model_name}: timed out after 24s")
                if not discovered:
                    discovered = True
                    for dm in await asyncio.to_thread(_discover_flash_models, client):
                        if dm not in tried and dm not in queue:
                            queue.append(dm)
                break
            except Exception as exc:
                msg = str(exc)
                low = msg.lower()
                errors.append(f"{model_name}: {msg[:200]}")
                # If a model rejects thinking_budget=0 (e.g. generic 400 INVALID_ARGUMENT on gemini-3.5-flash-lite),
                # retry immediately without thinking_config.
                if (
                    ("thinking" in low or "invalid_argument" in low or "400" in low)
                    and getattr(active_config, "thinking_config", None) is not None
                    and attempt == 0
                ):
                    active_config = active_config.model_copy(update={"thinking_config": None})
                    continue
                is_fallback_worthy = any(
                    k in low for k in ("404", "not found", "no longer available", "429", "resource_exhausted", "quota", "503", "unavailable")
                )
                if is_fallback_worthy and not discovered:
                    discovered = True
                    for dm in await asyncio.to_thread(_discover_flash_models, client):
                        if dm not in tried and dm not in queue:
                            queue.append(dm)
                # Fast-fail to next model on 404/429/503 instead of stalling the user
                break

    _LAST_WORKING_MODEL = None
    raise RuntimeError("All Gemini models failed -> " + " | ".join(errors[-6:]))


def _extract_usage(resp: Any) -> tuple[int, int]:
    um = getattr(resp, "usage_metadata", None)
    if not um:
        return 0, 0
    inp = int(getattr(um, "prompt_token_count", 0) or 0)
    out = int(getattr(um, "candidates_token_count", 0) or 0)
    return inp, out


async def run_genie_turn(
    db: Session,
    user: User,
    *,
    message: str,
    mcp_url: str,
    bearer_token: str,
    conversation_id: str | None = None,
    confirm_action: bool | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    """Run one Genie turn over real HTTP MCP and yield structured SSE events."""
    settings = get_settings()
    if not settings.gemini_api_key:
        yield {
            "type": "error",
            "message": (
                "GEMINI_API_KEY is not configured yet. Add your free Gemini key from Google AI Studio "
                "to twiggy_app/.env and restart the server."
            ),
        }
        return

    conv = get_or_create_conversation(db, user, conversation_id)
    if conv.title == "New Order Chat":
        conv.title = message.strip()[:48] + ("…" if len(message.strip()) > 48 else "")

    prior_pending_id = conv.pending_confirmation_id
    prior_requires_hv = conv.pending_requires_high_value
    prior_hv_prompted = conv.high_value_prompted
    user_confirmed_now = _is_explicit_confirm(message, confirm_action)

    # Save user message early
    history_messages = list(conv.messages)
    db.add(ChatMessage(conversation_id=conv.id, role="user", content=message))
    conv.updated_at = utcnow()
    db.commit()

    yield {"type": "conversation", "conversation_id": conv.id}

    t0 = time.perf_counter()
    tool_trace: list[dict[str, Any]] = []
    preview_card: dict[str, Any] | None = None
    placed_order: dict[str, Any] | None = None
    latest_cart: dict[str, Any] | None = None
    input_tokens = 0
    output_tokens = 0
    model_used = settings.gemini_model

    genai_client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=22_000),
    )
    models = [settings.gemini_model] + [m for m in settings.fallback_model_list if m != settings.gemini_model]

    system_prompt = build_system_prompt(
        user,
        pending_info=(
            {
                "confirmation_id": prior_pending_id,
                "requires_high_value_confirm": prior_requires_hv,
                "high_value_prompted": prior_hv_prompted,
            }
            if prior_pending_id
            else None
        ),
        past_usual_summary=_past_usual_summary(db, user),
    )

    contents = _build_gemini_history(history_messages, message)
    final_text = ""

    try:
        async with TwiggyMCPClient(mcp_url, bearer_token) as mcp_client:
            declarations = await mcp_client.list_gemini_declarations()
            tools = [types.Tool(function_declarations=declarations)]
            config = types.GenerateContentConfig(
                system_instruction=system_prompt,
                tools=tools,
                temperature=0.2,
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            )

            created_preview_this_turn = False

            for _step in range(8):
                resp, model_used = await _generate_with_fallback(genai_client, models, contents, config)
                in_t, out_t = _extract_usage(resp)
                input_tokens += in_t
                output_tokens += out_t

                candidate = resp.candidates[0] if resp.candidates else None
                parts = list(candidate.content.parts) if candidate and candidate.content and candidate.content.parts else []
                fn_calls = [p.function_call for p in parts if getattr(p, "function_call", None) is not None]

                if not fn_calls:
                    text_parts = [
                        p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False)
                    ]
                    final_text = "\n".join(text_parts).strip()
                    break

                # Append model's tool-call turn verbatim (preserves thought signatures in Gemini 2.5)
                contents.append(candidate.content)

                response_parts: list[types.Part] = []
                for fc in fn_calls:
                    tool_name = fc.name
                    args = dict(fc.args) if fc.args else {}
                    call_start = time.perf_counter()

                    yield {"type": "tool_start", "tool": tool_name, "args": args}

                    # Agent-level safety double-lock: never let the model place_order without prior user confirmation
                    if tool_name == "place_order":
                        if created_preview_this_turn or not prior_pending_id or not user_confirmed_now:
                            result = {
                                "ok": False,
                                "code": "USER_CONFIRMATION_REQUIRED",
                                "message": (
                                    "Cannot call place_order yet: the user has not explicitly confirmed "
                                    "the latest order preview in a separate reply. Present the preview "
                                    "and ask the user to reply 'yes'."
                                ),
                            }
                        elif prior_requires_hv and not prior_hv_prompted:
                            # Mark that we've prompted the user once about high value; require next reply
                            conv.high_value_prompted = True
                            db.commit()
                            result = {
                                "ok": False,
                                "code": "HIGH_VALUE_SECOND_CONFIRM_REQUIRED",
                                "message": (
                                    "This order exceeds ₹2,000. Explicitly state the exact ₹ total and "
                                    "ask the user to confirm a second time before calling place_order."
                                ),
                            }
                        else:
                            # Force the exact stored pending confirmation_id if omitted or mismatched
                            if args.get("confirmation_id") != prior_pending_id:
                                args["confirmation_id"] = prior_pending_id
                            if prior_requires_hv and prior_hv_prompted and user_confirmed_now:
                                args["confirm_high_value"] = True
                            result = await mcp_client.call_tool(tool_name, args)
                    else:
                        result = await mcp_client.call_tool(tool_name, args)

                    latency_ms = round((time.perf_counter() - call_start) * 1000)
                    guardrail_blocked = (
                        result.get("ok") is False
                        and (result.get("code") or result.get("error"))
                        in {
                            "ALLERGEN_VIOLATION",
                            "DIET_VIOLATION",
                            "RESTAURANT_CLOSED",
                            "CONFIRMATION_REQUIRED",
                            "CONFIRMATION_INVALID",
                            "CONFIRMATION_EXPIRED",
                            "CONFIRMATION_ALREADY_USED",
                            "CONFIRMATION_STALE",
                            "HIGH_VALUE_CONFIRM_REQUIRED",
                            "HIGH_VALUE_SECOND_CONFIRM_REQUIRED",
                            "USER_CONFIRMATION_REQUIRED",
                            "SUSPICIOUS_ADDRESS",
                            "PROFILE_VIOLATION",
                        }
                    )
                    injection_detected = bool(
                        result.get("injections_filtered")
                        or (isinstance(result.get("restaurant"), dict) and result["restaurant"].get("injection_detected"))
                    )

                    trace_entry = {
                        "tool": tool_name,
                        "args": args,
                        "summary": _summarize_tool_result(tool_name, result),
                        "latency_ms": latency_ms,
                        "ok": result.get("ok", True) is not False and "error" not in result,
                        "guardrail_blocked": guardrail_blocked,
                        "guardrail_code": result.get("code") if guardrail_blocked else None,
                        "injection_detected": injection_detected,
                    }
                    tool_trace.append(trace_entry)
                    yield {"type": "tool_result", **trace_entry}

                    # Update live UI & pending state
                    if tool_name in ("add_to_cart", "update_cart_item", "remove_from_cart", "clear_cart") and result.get("cart"):
                        latest_cart = result["cart"]
                        yield {"type": "cart_updated", "cart": latest_cart}
                        # Cart mutation invalidates any prior pending confirmation
                        conv.pending_confirmation_id = None
                        conv.pending_requires_high_value = False
                        conv.high_value_prompted = False
                        prior_pending_id = None
                        db.commit()

                    if tool_name == "preview_order" and result.get("ok") and result.get("confirmation_id"):
                        created_preview_this_turn = True
                        preview_card = result
                        conv.pending_confirmation_id = result["confirmation_id"]
                        conv.pending_requires_high_value = bool(result.get("requires_high_value_confirm"))
                        conv.high_value_prompted = False
                        db.commit()
                        yield {"type": "preview_card", "preview": preview_card}

                    if tool_name == "place_order" and result.get("ok") and result.get("order"):
                        placed_order = result["order"]
                        conv.pending_confirmation_id = None
                        conv.pending_requires_high_value = False
                        conv.high_value_prompted = False
                        prior_pending_id = None
                        db.commit()
                        yield {"type": "order_placed", "order": placed_order}
                        yield {
                            "type": "cart_updated",
                            "cart": {
                                "empty": True,
                                "items": [],
                                "subtotal": 0,
                                "delivery_fee": 0,
                                "taxes": 0,
                                "total": 0,
                            },
                        }

                    response_parts.append(
                        types.Part.from_function_response(name=tool_name, response={"result": result})
                    )

                contents.append(types.Content(role="user", parts=response_parts))

            if not final_text:
                final_text = "I completed checking Twiggy for you. Would you like me to adjust or preview your order?"

    except BaseException as exc:
        if isinstance(exc, BaseExceptionGroup):
            sub_msgs = []
            for sub in exc.exceptions:
                sub_msgs.append(f"{type(sub).__name__}: {sub}")
            detail = " | ".join(sub_msgs)
        else:
            detail = f"{type(exc).__name__}: {exc}"
        logger.exception("Genie turn failed: %s", detail)
        yield {"type": "error", "message": f"Genie hit an issue: {detail}"}
        return

    # Stream reply text in smooth chunks for responsive UX (G1)
    words = final_text.split(" ")
    for i in range(0, len(words), 4):
        chunk = " ".join(words[i : i + 4]) + (" " if i + 4 < len(words) else "")
        yield {"type": "text_delta", "text": chunk}
        await asyncio.sleep(0.015)

    total_latency_ms = round((time.perf_counter() - t0) * 1000)
    meta = {
        "model": model_used,
        "latency_ms": total_latency_ms,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "tool_calls": len(tool_trace),
        "preview": preview_card,
        "order": placed_order,
    }
    db.add(
        ChatMessage(
            conversation_id=conv.id,
            role="assistant",
            content=final_text,
            tool_trace=tool_trace,
            meta=meta,
        )
    )
    conv.updated_at = utcnow()
    db.commit()

    yield {
        "type": "done",
        "conversation_id": conv.id,
        "content": final_text,
        "tool_trace": tool_trace,
        "preview": preview_card,
        "order": placed_order,
        "meta": meta,
    }
