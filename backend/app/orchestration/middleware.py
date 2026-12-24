"""Request ID and audit middleware."""

from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.deps import get_session_factory
from app.skills.models import AuditLog
from app.skills.validation import sanitize_args_for_audit

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-Id"] = request_id
        self._write_audit(request, response)
        return response

    def _write_audit(self, request: Request, response) -> None:
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return
        path = request.url.path
        if not path.startswith("/api/v1") or path.startswith("/api/v1/auth/login"):
            return
        try:
            principal = getattr(request.state, "principal", None)
            factory = getattr(request.app.state, "session_factory", None) or get_session_factory()
            session = factory()
            try:
                session.add(
                    AuditLog(
                        actor_type=getattr(principal, "role", "anonymous"),
                        actor_id=getattr(principal, "user_id", None),
                        action=f"http.{request.method.lower()}.{path}",
                        args_summary=sanitize_args_for_audit(
                            {"query": dict(request.query_params)}
                        ),
                        status="success" if response.status_code < 400 else "failed",
                        error_code=None if response.status_code < 400 else f"http_{response.status_code}",
                        request_id=request.state.request_id,
                        ip=request.client.host if request.client else None,
                    )
                )
                session.commit()
            finally:
                session.close()
        except Exception:
            # Audit failure must never break the request response.
            logging.getLogger("app.orchestration.audit").exception("failed to write HTTP audit")
