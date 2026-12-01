"""Personal Investment Dashboard API v1 (contract pentru Laboratorul 5).

Rulare locală:   uvicorn app.main:app --reload
Generare OpenAPI: python scripts/export_openapi.py
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi

from .errors import ApiError, api_error_handler, validation_error_handler
from .routes import market, watchlist

DESCRIPTION = """
API-ul Dashboard-ului pentru date de piață întârziate și un Watchlist privat.

* Toate operațiile cer un token Bearer. Proprietarul Watchlist-ului este `sub` din token.
* Sumele sunt șiruri zecimale cu monedă (`USD`). Un preț lipsă este `null`, niciodată `0`.
* `freshness` se calculează din `providerTime`: `fresh` ≤ 15 minute, `delayed` > 15 minute,
  `unavailable` fără preț acceptat.
* Erorile au o singură structură: `{"error": {"code", "message"}}`.
* `429` și `503` includ `Retry-After`; clientul așteaptă înainte să reîncerce.
* Operațiile sunt **neimplementate** (răspund `501 not_implemented`): laboratorul definește contractul.
"""

app = FastAPI(
    title="Personal Investment Dashboard API",
    version="1.0.0",
    description=DESCRIPTION,
    servers=[{"url": "https://api.dashboard.example", "description": "Producție (exemplu)"},
             {"url": "http://localhost:8000", "description": "Dezvoltare locală"}],
    openapi_tags=[
        {"name": "Market", "description": "Rezumatul pieței"},
        {"name": "Stocks", "description": "Tendințe, filtrare, căutare, detalii, preț și istoric zilnic"},
        {"name": "Watchlist", "description": "Lista privată a Utilizatorului autentificat"},
    ],
)

app.add_exception_handler(ApiError, api_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.include_router(market.router)
app.include_router(watchlist.router)


def _restore_null_examples(schema: dict) -> None:
    """FastAPI elimină valorile None când generează documentul (exclude_none),
    deci exemplele ar pierde `nextCursor: null`, `price: null` etc.
    Copiem exemplele de răspuns exact cum sunt declarate în rute."""
    from fastapi.routing import APIRoute

    for route in [*market.router.routes, *watchlist.router.routes]:
        if not isinstance(route, APIRoute):
            continue
        path_item = schema["paths"].get(route.path_format, {})
        for method in route.methods:
            operation = path_item.get(method.lower())
            if not operation:
                continue
            for status, declared in route.responses.items():
                declared_media = declared.get("content", {}).get("application/json", {})
                generated = (operation["responses"].get(str(status), {})
                             .get("content", {}).get("application/json"))
                if generated is None:
                    continue
                if "examples" in declared_media:
                    generated["examples"] = declared_media["examples"]
                if "example" in declared_media:
                    generated["example"] = declared_media["example"]


def custom_openapi() -> dict:
    """Generează OpenAPI din rute și modele; elimină 422 implicit (folosim 400)."""
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
        servers=app.servers,
        tags=app.openapi_tags,
    )
    for path_item in schema["paths"].values():
        for operation in path_item.values():
            operation.get("responses", {}).pop("422", None)
    _restore_null_examples(schema)
    for name in ("HTTPValidationError", "ValidationError"):
        schema.get("components", {}).get("schemas", {}).pop(name, None)
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi
