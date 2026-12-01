"""Erori API: o singură structură JSON și documentarea lor în OpenAPI."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .models import ErrorResponse


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict[str, str] | None = None):
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers or {}


def error_json(code: str, message: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": message}}


async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(error_json(exc.code, exc.message), status_code=exc.status, headers=exc.headers)


# Validarea framework-ului devine 400 cu aceeași structură (nu 422 implicit FastAPI).
PARAM_CODES = {
    "symbol": "invalid_symbol",
    "exchange": "invalid_exchange",
    "q": "invalid_query",
    "limit": "invalid_limit",
    "cursor": "invalid_cursor",
    "minPrice": "invalid_price",
    "maxPrice": "invalid_price",
    "active": "invalid_active",
    "from": "invalid_date",
    "to": "invalid_date",
}


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    loc = first.get("loc", ())
    name = str(loc[-1]) if loc else ""
    code = PARAM_CODES.get(name, "invalid_request")
    message = f"{name}: {first.get('msg', 'invalid value')}" if name else "Request validation failed"
    return JSONResponse(error_json(code, message), status_code=400)


def not_implemented(operation: str) -> None:
    """NEIMPLEMENTAT: laboratorul cere contractul, nu logica serverului."""
    raise ApiError(501, "not_implemented", f"{operation} is defined in the contract but not implemented")


# --- Documentarea erorilor ---------------------------------------------------

STANDARD_ERRORS: dict[int, tuple[str, str, str]] = {
    # status: (descriere, code, message)
    400: ("Date de intrare invalide", "invalid_request", "Request validation failed"),
    401: ("Autentificare absentă sau invalidă", "authentication_required", "Sign in to use the Dashboard"),
    404: ("Resursa nu există", "stock_not_found", "No supported Stock has this symbol"),
    409: ("Conflict cu starea curentă", "stock_not_active", "Only active Stocks can be added to a Watchlist"),
    429: ("Limita de frecvență depășită", "rate_limited", "Too many requests; retry after the Retry-After delay"),
    503: ("Serverul nu poate finaliza operația acum", "service_unavailable", "Market data is temporarily unavailable"),
}

RETRY_AFTER = {
    "Retry-After": {
        "description": "Secunde de așteptat înainte de o nouă încercare",
        "schema": {"type": "integer", "example": 2},
    }
}


def error_responses(*statuses: int, examples: dict[int, dict[str, tuple[str, str]]] | None = None) -> dict:
    """Construiește blocul `responses` pentru FastAPI.

    examples: {status: {nume_exemplu: (code, message)}} pentru exemple specifice operației.
    """
    examples = examples or {}
    out: dict[int, dict] = {}
    for status in statuses:
        desc, code, message = STANDARD_ERRORS[status]
        content: dict[str, Any] = {}
        if status in examples:
            content["examples"] = {
                name: {"value": error_json(c, m)} for name, (c, m) in examples[status].items()
            }
        else:
            content["example"] = error_json(code, message)
        entry: dict[str, Any] = {
            "model": ErrorResponse,
            "description": desc,
            "content": {"application/json": content},
        }
        if status in (429, 503):
            entry["headers"] = RETRY_AFTER
        out[status] = entry
    return out
