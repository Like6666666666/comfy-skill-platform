"""Token gateway client configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping


def _float_env(env: Mapping[str, str], key: str, default: float) -> float:
    raw = env.get(key)
    return float(raw) if raw else default


def _int_env(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env.get(key)
    return int(raw) if raw else default


@dataclass(frozen=True)
class TokenGatewayConfig:
    base_url: str
    api_key_env: str = "TOKEN_GATEWAY_API_KEY"
    connect_timeout: float = 5.0
    read_timeout: float = 60.0
    write_timeout: float = 30.0
    pool_timeout: float = 5.0
    max_retries: int = 3
    retry_base_delay: float = 0.5
    retry_max_delay: float = 10.0
    circuit_failure_threshold: int = 5
    circuit_reset_seconds: float = 30.0

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "TokenGatewayConfig":
        env = os.environ if environ is None else environ
        return cls(
            base_url=env.get("TOKEN_GATEWAY_BASE_URL", "http://127.0.0.1:3000").rstrip("/"),
            api_key_env=env.get("TOKEN_GATEWAY_API_KEY_ENV", "TOKEN_GATEWAY_API_KEY"),
            connect_timeout=_float_env(env, "TOKEN_GATEWAY_CONNECT_TIMEOUT", 5.0),
            read_timeout=_float_env(env, "TOKEN_GATEWAY_READ_TIMEOUT", 60.0),
            write_timeout=_float_env(env, "TOKEN_GATEWAY_WRITE_TIMEOUT", 30.0),
            pool_timeout=_float_env(env, "TOKEN_GATEWAY_POOL_TIMEOUT", 5.0),
            max_retries=_int_env(env, "TOKEN_GATEWAY_MAX_RETRIES", 3),
            retry_base_delay=_float_env(env, "TOKEN_GATEWAY_RETRY_BASE_DELAY", 0.5),
            retry_max_delay=_float_env(env, "TOKEN_GATEWAY_RETRY_MAX_DELAY", 10.0),
            circuit_failure_threshold=_int_env(env, "TOKEN_GATEWAY_CIRCUIT_FAILURE_THRESHOLD", 5),
            circuit_reset_seconds=_float_env(env, "TOKEN_GATEWAY_CIRCUIT_RESET_SECONDS", 30.0),
        )
