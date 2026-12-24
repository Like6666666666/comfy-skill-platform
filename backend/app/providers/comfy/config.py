"""Configuration objects for ComfyUI provider clients and servers table routing."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from .errors import ConfigurationError


def _float_env(env: dict[str, str], key: str, default: float) -> float:
    raw = env.get(key)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigurationError(f"Environment variable {key} must be a number") from exc


def _int_env(env: dict[str, str], key: str, default: int) -> int:
    raw = env.get(key)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"Environment variable {key} must be an integer") from exc


def _validate_base_url(base_url: str) -> None:
    if not base_url:
        raise ConfigurationError("COMFY_API_BASE_URL is required")
    if not base_url.startswith(("http://", "https://")):
        raise ConfigurationError("COMFY_API_BASE_URL must start with http:// or https://")
    parsed = urlsplit(base_url)
    if parsed.username or parsed.password:
        raise ConfigurationError(
            "Do not put credentials in COMFY_API_BASE_URL; use COMFY_API_TOKEN or a secret reference"
        )
    if not parsed.hostname:
        raise ConfigurationError("COMFY_API_BASE_URL must include a host")


@dataclass(frozen=True)
class ComfyClientConfig:
    """Client settings loaded from environment variables."""

    base_url: str
    token: str | None = None
    connect_timeout: float = 5.0
    read_timeout: float = 30.0
    write_timeout: float = 30.0
    pool_timeout: float = 5.0
    max_retries: int = 3
    retry_base_delay: float = 0.5
    retry_max_delay: float = 10.0
    poll_interval: float = 2.0
    poll_max_interval: float = 10.0
    job_timeout: float = 300.0
    allow_anonymous: bool = False

    def __post_init__(self) -> None:
        _validate_base_url(self.base_url)
        if not self.token and not self.allow_anonymous:
            raise ConfigurationError(
                "COMFY_API_TOKEN is required unless COMFY_ALLOW_ANONYMOUS=true"
            )
        if self.max_retries < 0:
            raise ConfigurationError("COMFY_MAX_RETRIES must be >= 0")
        if self.poll_interval < 0 or self.poll_max_interval < 0:
            raise ConfigurationError("Poll intervals must be >= 0")

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "ComfyClientConfig":
        env = os.environ if environ is None else environ
        base_url = env.get("COMFY_API_BASE_URL", "").strip().rstrip("/")
        token = env.get("COMFY_API_TOKEN", "").strip() or None
        allow_anonymous = env.get("COMFY_ALLOW_ANONYMOUS", "false").strip().lower() == "true"
        return cls(
            base_url=base_url,
            token=token,
            connect_timeout=_float_env(env, "COMFY_CONNECT_TIMEOUT", 5.0),
            read_timeout=_float_env(env, "COMFY_READ_TIMEOUT", 30.0),
            write_timeout=_float_env(env, "COMFY_WRITE_TIMEOUT", 30.0),
            pool_timeout=_float_env(env, "COMFY_POOL_TIMEOUT", 5.0),
            max_retries=_int_env(env, "COMFY_MAX_RETRIES", 3),
            retry_base_delay=_float_env(env, "COMFY_RETRY_BASE_DELAY", 0.5),
            retry_max_delay=_float_env(env, "COMFY_RETRY_MAX_DELAY", 10.0),
            poll_interval=_float_env(env, "COMFY_POLL_INTERVAL", 2.0),
            poll_max_interval=_float_env(env, "COMFY_POLL_MAX_INTERVAL", 10.0),
            job_timeout=_float_env(env, "COMFY_JOB_TIMEOUT", 300.0),
            allow_anonymous=allow_anonymous,
        )


@dataclass(frozen=True)
class ServerConfig:
    """A row-like ComfyUI/proxy server configuration.

    The future SQLAlchemy ``servers`` table can be mapped to this object.
    ``token`` is transient and must never be serialized to logs or API responses.
    ``credential_ref`` points to an environment variable, Docker secret, or KMS key.
    """

    server_id: str
    base_url: str
    name: str | None = None
    token: str | None = None
    credential_ref: str | None = None
    enabled: bool = True
    allow_anonymous: bool = False
    connect_timeout: float | None = None
    read_timeout: float | None = None
    write_timeout: float | None = None
    pool_timeout: float | None = None
    max_retries: int | None = None
    retry_base_delay: float | None = None
    retry_max_delay: float | None = None
    poll_interval: float | None = None
    poll_max_interval: float | None = None
    job_timeout: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.server_id:
            raise ConfigurationError("server_id is required")
        _validate_base_url(self.base_url)

    def safe_dict(self) -> dict[str, Any]:
        """Return a log/API-safe representation without the token."""
        return {
            "server_id": self.server_id,
            "name": self.name,
            "base_url": self.base_url,
            "credential_ref": self.credential_ref,
            "enabled": self.enabled,
            "allow_anonymous": self.allow_anonymous,
            "connect_timeout": self.connect_timeout,
            "read_timeout": self.read_timeout,
            "write_timeout": self.write_timeout,
            "pool_timeout": self.pool_timeout,
            "max_retries": self.max_retries,
            "retry_base_delay": self.retry_base_delay,
            "retry_max_delay": self.retry_max_delay,
            "poll_interval": self.poll_interval,
            "poll_max_interval": self.poll_max_interval,
            "job_timeout": self.job_timeout,
            "metadata": self.metadata,
        }

    def __repr__(self) -> str:
        return f"ServerConfig(server_id={self.server_id!r}, base_url={self.base_url!r}, token=<redacted>)"
