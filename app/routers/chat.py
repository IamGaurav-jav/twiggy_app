import json
import os
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.agent.genie import run_genie_turn
from app.auth import get_current_user
from app.db import SessionLocal, get_db
from app.models import Conversation, User
from app.schemas import ChatRequest

router = APIRouter(prefix="/api", tags=["chat"])


def _self_mcp_url(request: Request) -> str:
    # Always call the local server's own /mcp endpoint over loopback HTTP so Genie truly dogfoods MCP
    # even behind a TLS reverse proxy (Render/Fly/HF) where request.url.port is None and scheme is http.
    port = request.url.port or os.getenv("PORT") or "8000"
    return f"http://127.0.0.1:{port}/mcp"


@router.get("/conversations")
def list_conversations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    convs = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(20)
    ).all()
    return {
        "conversations": [
            {
                "id": c.id,
                "title": c.title,
                "updated_at": c.updated_at.isoformat() + "Z",
                "has_pending_confirmation": bool(c.pending_confirmation_id),
            }
            for c in convs
        ]
    }


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = db.scalar(
        select(Conversation)
        .options(joinedload(Conversation.messages))
        .where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if conv is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Conversation not found."})
    return {
        "id": conv.id,
        "title": conv.title,
        "pending_confirmation_id": conv.pending_confirmation_id,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "tool_trace": m.tool_trace or [],
                "meta": m.meta or {},
                "created_at": m.created_at.isoformat() + "Z",
            }
            for m in conv.messages
        ],
    }


@router.post("/chat")
async def chat_stream(
    payload: ChatRequest,
    request: Request,
    user: User = Depends(get_current_user),
):
    bearer_token = getattr(request.state, "raw_token", "")
    mcp_url = _self_mcp_url(request)
    user_id = user.id

    async def event_stream():
        with SessionLocal() as db:
            db_user = db.get(User, user_id)
            async for event in run_genie_turn(
                db,
                db_user,
                message=payload.message,
                mcp_url=mcp_url,
                bearer_token=bearer_token,
                conversation_id=payload.conversation_id,
                confirm_action=payload.confirm_action,
            ):
                yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
