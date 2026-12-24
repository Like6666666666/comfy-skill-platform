"""In-memory rate limiting and per-principal job concurrency.

The MVP uses process-local state. For multi-worker production, replace this
with a Redis sliding-window/concurrency implementation behind the same API.
"""

from __future__ import annotations

import asyncio
import os
import time
from collections import defaultdict, deque
from typing import Deque

from fastapi import Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.deps import get_db
from app.orchestration.auth import Principal, get_current_principal
from app.orchestration.errors import RateLimitError
from app.skills.models import Job


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, Deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check(self, key: str, limit: int, window_seconds: float = 60.0) -> None:
        now = time.monotonic()
        async with self._lock:
            bucket = self._hits[key]
            cutoff = now - window_seconds
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                raise RateLimitError(
                    "Rate limit exceeded",
                    details={"limit": limit, "window_seconds": window_seconds},
                )
            bucket.append(now)


rate_limiter = InMemoryRateLimiter()


async def enforce_job_limits(
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db),
) -> None:
    if request.method != "POST":
        return
    path = request.url.path
    job_submit_paths = (
        "/api/v1/jobs",
        "/api/v1/llm/chat/completions",
    )
    is_skill_submit = path.startswith("/api/v1/skills/") and (
        path.endswith("/submit") or path.endswith("/invoke")
    )
    if path not in job_submit_paths and not is_skill_submit:
        return

    per_minute = int(os.getenv("JOB_SUBMIT_RATE_LIMIT_PER_MINUTE", "30"))
    await rate_limiter.check(f"{principal.user_id}:{path}", per_minute, 60.0)

    max_concurrent = int(os.getenv("PLATFORM_MAX_CONCURRENT_JOBS", "5"))
    active = session.scalar(
        select(func.count(Job.id)).where(
            Job.actor_id == principal.user_id,
            Job.status.in_(["queued", "running"]),
        )
    ) or 0
    if active >= max_concurrent:
        raise RateLimitError(
            "Concurrent job limit exceeded",
            details={"active": active, "max_concurrent": max_concurrent},
        )
