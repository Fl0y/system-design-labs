"""Watchlist privat: un singur Watchlist per Utilizator autentificat.

Proprietarul este `sub` din token (current_subject). Calea nu conține niciun
identificator de Utilizator sau de listă, deci un apelant nu poate adresa
lista altcuiva. Citirile și scrierile folosesc User Data Store, fără cache și
fără replici (read-your-writes, Lab 2-4).

Funcțiile sunt NEIMPLEMENTATE.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response

from ..errors import error_responses, not_implemented
from ..models import SYMBOL_PATTERN, Watchlist, WatchlistItem
from ..security import current_subject

router = APIRouter(prefix="/v1/watchlist", tags=["Watchlist"])

SymbolPath = Annotated[str, Path(pattern=SYMBOL_PATTERN, description="Simbolul bursier", examples=["AAPL"])]

ITEM_AAPL = {
    "symbol": "AAPL",
    "name": "Apple Inc.",
    "exchange": "NASDAQ",
    "active": True,
    "addedAt": "2026-11-10T15:02:11Z",
    "quote": {"price": "227.48", "currency": "USD", "changePct": "0.58", "providerTime": "2026-11-10T14:46:00Z", "freshness": "fresh"},
}

WATCHLIST_EXAMPLES = {
    "cuElemente": {
        "summary": "Watchlist cu un Stock",
        "value": {"itemCount": 1, "maxItems": 50, "items": [ITEM_AAPL], "updatedAt": "2026-11-10T15:02:11Z"},
    },
    "gol": {
        "summary": "Utilizator nou: listă goală, tot 200",
        "value": {"itemCount": 0, "maxItems": 50, "items": [], "updatedAt": None},
    },
}

WRITE_ERRORS = error_responses(
    400, 401, 404, 409, 429, 503,
    examples={
        400: {"simbolInvalid": ("invalid_symbol", "symbol must be 1-5 uppercase letters, optionally followed by .X or -X")},
        404: {"stockNecunoscut": ("stock_not_found", "No supported Stock has this symbol")},
        409: {
            "stockInactiv": ("stock_not_active", "Only active Stocks can be added to a Watchlist"),
            "listaPlina": ("watchlist_full", "A Watchlist can contain at most 50 Stocks"),
        },
        503: {"neconfirmat": ("change_not_confirmed", "The change could not be confirmed; repeating it is safe")},
    },
)


@router.get(
    "",
    operation_id="getWatchlist",
    summary="Citește Watchlist-ul meu",
    response_model=Watchlist,
    responses={200: {"content": {"application/json": {"examples": WATCHLIST_EXAMPLES}}},
               **error_responses(401, 429, 503)},
)
def get_watchlist(response: Response, owner: Annotated[str, Depends(current_subject)]) -> Watchlist:
    """Maxim 50 de elemente, deci lista nu este paginată.
    Ordonare: addedAt descrescător, apoi symbol. Cache-Control: no-store."""
    response.headers["Cache-Control"] = "no-store"
    not_implemented("getWatchlist")


@router.put(
    "/items/{symbol}",
    operation_id="addWatchlistItem",
    summary="Adaugă un Stock în Watchlist-ul meu",
    response_model=WatchlistItem,
    status_code=201,
    responses={
        200: {"model": WatchlistItem, "description": "Stock-ul era deja în listă; nimic nu s-a schimbat",
              "content": {"application/json": {"example": ITEM_AAPL}}},
        201: {"description": "Stock adăugat; succes raportat numai după confirmarea scrierii",
              "content": {"application/json": {"example": ITEM_AAPL}}},
        **WRITE_ERRORS,
    },
)
def add_watchlist_item(symbol: SymbolPath, owner: Annotated[str, Depends(current_subject)]) -> WatchlistItem:
    """Idempotent: repetarea cererii nu creează dubluri (200 a doua oară).
    Fără corp de cerere: serverul stabilește addedAt și proprietarul."""
    not_implemented("addWatchlistItem")


@router.delete(
    "/items/{symbol}",
    operation_id="removeWatchlistItem",
    summary="Elimină un Stock din Watchlist-ul meu",
    status_code=204,
    responses={
        204: {"description": "Stock-ul nu mai este în listă (inclusiv dacă nu era deloc)"},
        **error_responses(
            400, 401, 429, 503,
            examples={503: {"neconfirmat": ("change_not_confirmed", "The change could not be confirmed; repeating it is safe")}},
        ),
    },
)
def remove_watchlist_item(symbol: SymbolPath, owner: Annotated[str, Depends(current_subject)]) -> None:
    """Idempotent. Permis și pentru Stocks delistate, ca lista să poată fi curățată."""
    not_implemented("removeWatchlistItem")
