"""Standard HTTP responses and Supabase JWT verification for Lambda Function URLs."""

import json
from typing import Any, Optional
import jwt

from shared.config import get_settings


class ApiError(Exception):
    """Machine-readable API error mapped to the standard error envelope."""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def json_response(status_code: int, payload: Any) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload),
    }


def error_response(status_code: int, code: str, message: str) -> dict[str, Any]:
    return json_response(status_code, {"error": {"code": code, "message": message}})


def verify_supabase_jwt(event: dict[str, Any]) -> str:
    """Verify Authorization: Bearer <supabase_jwt> and return user_id (sub)."""
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    auth_header = headers.get("authorization", "")
    if not auth_header.startswith("Bearer "):
        raise ApiError(401, "UNAUTHORIZED", "Missing or invalid Bearer token.")

    token = auth_header[7:].strip()
    if not token:
        raise ApiError(401, "UNAUTHORIZED", "Empty Bearer token.")

    settings = get_settings()
    if not settings.supabase_jwt_secret:
        raise ApiError(500, "CONFIG_ERROR", "SUPABASE_JWT_SECRET is not configured.")

    try:
        claims = jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            audience="authenticated",
        )
    except jwt.PyJWTError as exc:
        raise ApiError(401, "UNAUTHORIZED", f"Invalid authentication token: {exc}") from exc

    user_id: Optional[str] = claims.get("sub")
    if not user_id:
        raise ApiError(401, "UNAUTHORIZED", "JWT missing sub claim.")
    return user_id


def parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    raw_body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        import base64

        raw_body = base64.b64decode(raw_body).decode("utf-8")
    try:
        data = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise ApiError(400, "INVALID_JSON", f"Malformed JSON body: {exc}") from exc
    if not isinstance(data, dict):
        raise ApiError(400, "INVALID_JSON", "Request body must be a JSON object.")
    return data
