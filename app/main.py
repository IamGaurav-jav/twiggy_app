import asyncio
import contextlib
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.mcp_server import build_mcp_asgi_app, mcp
from app.routers import auth as auth_router
from app.routers import chat as chat_router
from app.routers import commerce as commerce_router
from app.seed import seed_database
from app.services.simulator import simulator_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    # Initialize schema & idempotently seed R001-R120 and D0001-D3000
    init_db()
    with SessionLocal() as db:
        result = seed_database(db, force=False)
        logger.info("Database ready: %s", result)

    # Start order lifecycle simulator + FastMCP session manager
    stop_event = asyncio.Event()
    sim_task = asyncio.create_task(simulator_loop(stop_event))
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        stop_event.set()
        sim_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sim_task


settings = get_settings()

app = FastAPI(
    title="Twiggy Genie",
    description="Twiggy Commerce API, Remote Streamable HTTP MCP Server (/mcp), and Genie Web Agent.",
    version="1.0.0",
    lifespan=lifespan,
    redirect_slashes=False,
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount REST API routers
app.include_router(auth_router.router)
app.include_router(commerce_router.router)
app.include_router(chat_router.router)

# Mount authenticated MCP Streamable HTTP server at /mcp (supports both /mcp and /mcp/ without redirect)
mcp_asgi = build_mcp_asgi_app()


class _NormalizeMcpPathMiddleware:
    """Route both /mcp and /mcp/ cleanly into the mounted FastMCP app without 307 redirects."""

    def __init__(self, inner_app, mounted_mcp):
        self.inner_app = inner_app
        self.mounted_mcp = mounted_mcp

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path") in ("/mcp", "/mcp/"):
            new_scope = dict(scope)
            new_scope["path"] = "/"
            new_scope["raw_path"] = b"/"
            await self.mounted_mcp(new_scope, receive, send)
            return
        await self.inner_app(scope, receive, send)


# Serve built React SPA from app/static/ when present
static_dir: Path = settings.static_dir
if static_dir.exists() and (static_dir / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(static_dir / "assets")), name="assets")


@app.get("/", include_in_schema=False)
def serve_root():
    index_file = static_dir / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return JSONResponse(
        {
            "service": "Twiggy Genie",
            "status": "running",
            "docs": "/docs",
            "mcp": "/mcp",
            "eval_token": "POST /api/eval/token",
            "note": "Build the web UI in web/ to serve it at /",
        }
    )


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path == "mcp":
        return JSONResponse({"error": "NOT_FOUND"}, status_code=404)
    candidate = static_dir / full_path
    if candidate.is_file() and candidate.resolve().is_relative_to(static_dir.resolve()):
        return FileResponse(str(candidate))
    index_file = static_dir / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return JSONResponse({"error": "NOT_FOUND"}, status_code=404)


# Wrap outermost ASGI app so POST /mcp works directly without Starlette redirect_slashes 307
asgi_app = _NormalizeMcpPathMiddleware(app, mcp_asgi)
