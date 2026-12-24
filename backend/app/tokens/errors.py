"""Token gateway and internal token errors."""

from __future__ import annotations

from typing import Any


class TokenGatewayError(Exception):
    code = "token_gateway_error"
    status_code = 502
    retryable = False

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        code: str | None = None,
        status_code: int | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if code:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        if retryable is not None:
            self.retryable = retryable

    def to_dict(self, request_id: str | None = None) -> dict[str, Any]:
        body = {"code": self.code, "message": self.message, "details": self.details}
        if request_id:
            body["request_id"] = request_id
        return body


class GatewayConfigurationError(TokenGatewayError):
    code = "gateway_configuration_error"
    status_code = 500


class GatewayAuthenticationError(TokenGatewayError):
    code = "gateway_authentication_failed"
    status_code = 502
    retryable = False


class GatewayRateLimitError(TokenGatewayError):
    code = "gateway_rate_limited"
    status_code = 429
    retryable = True


class GatewayQuotaExceededError(TokenGatewayError):
    code = "gateway_quota_exceeded"
    status_code = 402
    retryable = False


class GatewayTimeoutError(TokenGatewayError):
    code = "gateway_timeout"
    status_code = 504
    retryable = True


class GatewayConnectionError(TokenGatewayError):
    code = "gateway_connection_failed"
    status_code = 502
    retryable = True


class GatewayUpstreamError(TokenGatewayError):
    code = "gateway_upstream_error"
    status_code = 502
    retryable = True


class GatewayRequestError(TokenGatewayError):
    code = "gateway_request_failed"
    status_code = 400
    retryable = False


class GatewayCircuitOpenError(TokenGatewayError):
    code = "gateway_circuit_open"
    status_code = 503
    retryable = False


class InternalTokenError(TokenGatewayError):
    code = "internal_token_invalid"
    status_code = 401


class InternalTokenExpiredError(InternalTokenError):
    code = "internal_token_expired"


class InternalTokenRevokedError(InternalTokenError):
    code = "internal_token_revoked"


class TokenQuotaExceededError(TokenGatewayError):
    code = "internal_token_quota_exceeded"
    status_code = 429


class TokenNotFoundError(TokenGatewayError):
    code = "internal_token_not_found"
    status_code = 404
