"""Aggregated orchestration router."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.orchestration.audit_api import router as audit_router
from app.orchestration.auth import enforce_rbac
from app.orchestration.auth_api import admin_router, public_router
from app.orchestration.jobs_api import router as jobs_router
from app.orchestration.rate_limit import enforce_job_limits
from app.orchestration.servers_api import router as servers_router
from app.orchestration.workflows_api import router as workflows_router

# Public authentication routes are mounted without RBAC.
public_api_router = APIRouter()
public_api_router.include_router(public_router)

# Protected orchestration routes share RBAC and job rate/concurrency limits.
protected_api_router = APIRouter(dependencies=[Depends(enforce_rbac), Depends(enforce_job_limits)])
protected_api_router.include_router(admin_router)
protected_api_router.include_router(workflows_router)
protected_api_router.include_router(servers_router)
protected_api_router.include_router(jobs_router)
protected_api_router.include_router(audit_router)
