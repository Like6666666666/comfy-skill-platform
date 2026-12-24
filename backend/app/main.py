"""FastAPI application entrypoint."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.bootstrap import initialize_database
from app.desktop_watchdog import start_parent_watchdog
from app.orchestration.api import protected_api_router, public_api_router
from app.orchestration.auth import enforce_rbac
from app.orchestration.errors import OrchestrationError
from app.orchestration.middleware import RequestContextMiddleware, RequestIdFilter
from app.orchestration.rate_limit import enforce_job_limits
from app.skills.api import router as skills_router
from app.skills.assets_api import router as skill_assets_router
from app.skills.errors import SkillError
from app.settings.api import router as model_provider_router
from app.local_skills.api import router as local_skills_router
from app.assistant.api import router as assistant_router
from app.canvas.api import router as canvas_router
from app.tokens.api import router as token_router
from app.tokens.errors import TokenGatewayError

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s",
)
for handler in logging.root.handlers:
    handler.addFilter(RequestIdFilter())


@asynccontextmanager
async def lifespan(app: FastAPI):
    start_parent_watchdog()
    if os.getenv("AUTO_INIT_DB", "false").strip().lower() == "true":
        database_url = os.getenv("DATABASE_URL", "").strip()
        if not database_url.startswith("sqlite"):
            raise RuntimeError("AUTO_INIT_DB is only supported for SQLite desktop/local mode")
        initialize_database(
            seed_admin=os.getenv("AUTO_SEED_ADMIN", "true").strip().lower() == "true"
        )
    yield


app = FastAPI(
    title="Comfy Skill Orchestration Platform",
    version="0.2.0",
    lifespan=lifespan,
)
app.add_middleware(RequestContextMiddleware)

# Public authentication routes.
app.include_router(public_api_router)

# Unified orchestration routes with RBAC and job limits.
app.include_router(protected_api_router)

# Existing Skill and Token routers share the same platform auth policy.
app.include_router(
    skills_router,
    dependencies=[Depends(enforce_rbac), Depends(enforce_job_limits)],
)
app.include_router(
    skill_assets_router,
    dependencies=[Depends(enforce_rbac), Depends(enforce_job_limits)],
)
app.include_router(
    token_router,
    dependencies=[Depends(enforce_rbac), Depends(enforce_job_limits)],
)
app.include_router(
    model_provider_router,
    dependencies=[Depends(enforce_rbac), Depends(enforce_job_limits)],
)
app.include_router(
    local_skills_router,
    dependencies=[Depends(enforce_rbac), Depends(enforce_job_limits)],
)
app.include_router(
    assistant_router,
    dependencies=[Depends(enforce_rbac), Depends(enforce_job_limits)],
)
app.include_router(
    canvas_router,
    dependencies=[Depends(enforce_rbac), Depends(enforce_job_limits)],
)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


@app.exception_handler(SkillError)
async def skill_error_handler(request: Request, exc: SkillError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.to_dict(_request_id(request)),
    )


@app.exception_handler(TokenGatewayError)
async def token_gateway_error_handler(request: Request, exc: TokenGatewayError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.to_dict(_request_id(request)),
    )


@app.exception_handler(OrchestrationError)
async def orchestration_error_handler(request: Request, exc: OrchestrationError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.to_dict(_request_id(request)),
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "code": "validation_failed",
            "message": "Request validation failed",
            "details": {"errors": exc.errors()},
            "request_id": _request_id(request),
        },
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    path = request.url.path
    if (
        exc.status_code == 404
        and request.method == "GET"
        and not path.startswith("/api/")
        and not path.startswith("/health")
        and not Path(path).suffix
    ):
        index_file = _frontend_dist / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": f"http_{exc.status_code}",
            "message": str(exc.detail),
            "details": {},
            "request_id": _request_id(request),
        },
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logging.getLogger("app.main").exception("unhandled request error")
    return JSONResponse(
        status_code=500,
        content={
            "code": "internal_error",
            "message": "Internal server error",
            "details": {},
            "request_id": _request_id(request),
        },
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


# Desktop packaging can serve the built React app from the same origin.
# In normal Docker/server deployments, frontend/dist may be absent and the API
# remains available independently.
_frontend_dist = Path(os.getenv("FRONTEND_DIST_DIR", "../frontend/dist")).expanduser().resolve()
if _frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=str(_frontend_dist), html=True), name="frontend")
