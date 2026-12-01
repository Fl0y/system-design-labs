"""Date de piață publice (pentru Utilizatori autentificați): Overview, tendințe,
filtrare/căutare, detalii, preț și istoric zilnic.

Toate funcțiile sunt NEIMPLEMENTATE: validează intrările declarate în contract,
apoi apelează `not_implemented`. Serverul real citește prin L1 -> Redis ->
replica Market Data Store (Lab 4) și nu contactează Market Data Provider.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Path, Query

from ..errors import ApiError, error_responses, not_implemented
from ..models import (
    SYMBOL_PATTERN,
    DailyHistory,
    Exchange,
    MarketOverview,
    OverviewExchange,
    StockDetail,
    StockList,
    StockPrice,
)
from ..security import current_subject

router = APIRouter(prefix="/v1", dependencies=[Depends(current_subject)])

SymbolPath = Annotated[
    str,
    Path(
        pattern=SYMBOL_PATTERN,
        description="Simbolul bursier, cu majuscule (clientul normalizează)",
        examples=["AAPL"],
    ),
]
Limit20 = Annotated[int, Query(ge=1, le=100, description="Dimensiunea paginii: implicit 20, maxim 100")]
Cursor = Annotated[
    Optional[str],
    Query(
        min_length=1,
        max_length=512,
        description="nextCursor din răspunsul anterior; valid numai cu aceleași filtre",
    ),
]
PRICE_FILTER = r"^\d+(\.\d{1,4})?$"

# --- Exemple de răspuns ------------------------------------------------------

QUOTE_AAPL = {"price": "227.48", "currency": "USD", "changePct": "0.58", "providerTime": "2026-11-10T14:46:00Z", "freshness": "fresh"}
QUOTE_MSFT = {"price": "512.10", "currency": "USD", "changePct": "-0.21", "providerTime": "2026-11-10T14:45:30Z", "freshness": "fresh"}
QUOTE_NVDA = {"price": "188.35", "currency": "USD", "changePct": "1.94", "providerTime": "2026-11-10T14:46:00Z", "freshness": "fresh"}
QUOTE_NONE = {"price": None, "currency": "USD", "changePct": None, "providerTime": None, "freshness": "unavailable"}

OVERVIEW_EXAMPLES = {
    "actual": {
        "summary": "Rezumat actual",
        "value": {
            "exchange": "ALL",
            "items": [
                {"symbol": "AAPL", "name": "Apple Inc.", "quote": QUOTE_AAPL},
                {"symbol": "MSFT", "name": "Microsoft Corporation", "quote": QUOTE_MSFT},
                {"symbol": "NVDA", "name": "NVIDIA Corporation", "quote": QUOTE_NVDA},
            ],
            "oldestProviderTime": "2026-11-10T14:45:30Z",
            "snapshotAt": "2026-11-10T15:00:05Z",
            "refreshing": False,
        },
    },
    "seActualizeaza": {
        "summary": "Copie învechită permisă (30-120 s), se actualizează în fundal",
        "value": {
            "exchange": "ALL",
            "items": [{"symbol": "AAPL", "name": "Apple Inc.", "quote": QUOTE_AAPL}],
            "oldestProviderTime": "2026-11-10T14:46:00Z",
            "snapshotAt": "2026-11-10T14:59:10Z",
            "refreshing": True,
        },
    },
}

TRENDING_EXAMPLES = {
    "tendinte": {
        "summary": "Primele 3, după |changePct| descrescător",
        "value": {
            "stocks": [
                {"symbol": "SMCI", "name": "Super Micro Computer, Inc.", "exchange": "NASDAQ", "active": True,
                 "quote": {"price": "41.20", "currency": "USD", "changePct": "-8.75", "providerTime": "2026-11-10T14:46:00Z", "freshness": "fresh"}},
                {"symbol": "PLTR", "name": "Palantir Technologies Inc.", "exchange": "NASDAQ", "active": True,
                 "quote": {"price": "96.42", "currency": "USD", "changePct": "6.31", "providerTime": "2026-11-10T14:45:30Z", "freshness": "fresh"}},
                {"symbol": "NVDA", "name": "NVIDIA Corporation", "exchange": "NASDAQ", "active": True, "quote": QUOTE_NVDA},
            ],
            "nextCursor": "eyJwb3MiOiIxLjk0fE5WREEiLCJmIjoidHJlbmRpbmd8QUxMIn0",
        },
    },
    "gol": {
        "summary": "Nicio sesiune cu prețuri și închidere anterioară (de exemplu, după o recuperare)",
        "value": {"stocks": [], "nextCursor": None},
    },
}

STOCK_LIST_EXAMPLES = {
    "filtrat": {
        "summary": "exchange=NASDAQ&minPrice=150&maxPrice=250&limit=2 (prima pagină)",
        "value": {
            "stocks": [
                {"symbol": "AAPL", "name": "Apple Inc.", "exchange": "NASDAQ", "active": True, "quote": QUOTE_AAPL},
                {"symbol": "AMZN", "name": "Amazon.com, Inc.", "exchange": "NASDAQ", "active": True,
                 "quote": {"price": "201.75", "currency": "USD", "changePct": "-0.44", "providerTime": "2026-11-10T14:45:30Z", "freshness": "fresh"}},
            ],
            "nextCursor": "eyJwb3MiOiJBTVpOIiwiZiI6Ik5BU0RBUXwxNTB8MjUwIn0",
        },
    },
    "cautare": {
        "summary": "q=micro (nume sau simbol)",
        "value": {
            "stocks": [
                {"symbol": "MSFT", "name": "Microsoft Corporation", "exchange": "NASDAQ", "active": True, "quote": QUOTE_MSFT},
                {"symbol": "MU", "name": "Micron Technology, Inc.", "exchange": "NASDAQ", "active": True, "quote": QUOTE_NONE},
            ],
            "nextCursor": None,
        },
    },
    "gol": {
        "summary": "q=zzzz: filtru valid fără rezultate",
        "value": {"stocks": [], "nextCursor": None},
    },
}

HISTORY_EXAMPLES = {
    "pagina": {
        "summary": "from=2026-11-06&to=2026-11-10&limit=3",
        "value": {
            "symbol": "AAPL",
            "currency": "USD",
            "bars": [
                {"tradingDate": "2026-11-10", "open": "226.30", "high": "228.05", "low": "225.90", "close": "227.48", "complete": False},
                {"tradingDate": "2026-11-09", "open": "225.10", "high": "227.90", "low": "224.30", "close": "226.16", "complete": True},
                {"tradingDate": "2026-11-06", "open": "223.85", "high": "225.60", "low": "222.70", "close": "225.02", "complete": True},
            ],
            "nextCursor": None,
        },
    },
    "gol": {
        "summary": "from=2026-11-07&to=2026-11-08: interval valid fără zile de tranzacționare (weekend)",
        "value": {"symbol": "AAPL", "currency": "USD", "bars": [], "nextCursor": None},
    },
}

PRICE_EXAMPLES = {
    "actual": {"summary": "În limita acceptată", "value": StockPrice.model_config["json_schema_extra"]["examples"][0]},
    "intarziat": {
        "summary": "Vechime peste 15 minute: întârziat",
        "value": {"symbol": "AAPL", "price": "227.48", "currency": "USD", "previousClose": "226.16", "change": "1.32",
                  "changePct": "0.58", "providerTime": "2026-11-10T14:46:00Z", "ageSeconds": 1520, "freshness": "delayed"},
    },
    "indisponibil": {
        "summary": "Stock suportat, dar fără preț acceptat (niciodată 0)",
        "value": {"symbol": "MU", "price": None, "currency": "USD", "previousClose": None, "change": None,
                  "changePct": None, "providerTime": None, "ageSeconds": None, "freshness": "unavailable"},
    },
}

DETAIL_EXAMPLE = {
    "symbol": "AAPL",
    "name": "Apple Inc.",
    "exchange": "NASDAQ",
    "instrumentType": "COMMON_STOCK",
    "active": True,
    "currency": "USD",
    "referenceUpdatedAt": "2026-11-10T06:00:00Z",
}

SYMBOL_ERRORS = {
    400: {"simbolInvalid": ("invalid_symbol", "symbol must be 1-5 uppercase letters, optionally followed by .X or -X")},
    404: {"stockNecunoscut": ("stock_not_found", "No supported Stock has this symbol")},
}


def ok(examples: dict) -> dict:
    return {200: {"content": {"application/json": {"examples": examples}}}}


# --- Rute --------------------------------------------------------------------


@router.get(
    "/market/overview",
    operation_id="getMarketOverview",
    summary="Overview: rezumatul public al pieței",
    tags=["Market"],
    response_model=MarketOverview,
    responses={**ok(OVERVIEW_EXAMPLES), **error_responses(
        400, 401, 429, 503,
        examples={400: {"bursaInvalida": ("invalid_exchange", "exchange must be ALL, NASDAQ, or NYSE")},
                  503: {"indisponibil": ("overview_unavailable", "Overview is temporarily unavailable")}},
    )},
)
def get_market_overview(
    exchange: Annotated[OverviewExchange, Query(description="Bursa; implicit ALL")] = OverviewExchange.ALL,
) -> MarketOverview:
    """Stocks reprezentative pentru bursa aleasă. Cache public L1 5 s / Redis
    stale-while-revalidate 30-120 s (Lab 4). Fiecare element își păstrează
    actualitatea calculată din propriul providerTime."""
    not_implemented("getMarketOverview")


@router.get(
    "/stocks/trending",
    operation_id="listTrendingStocks",
    summary="Acțiuni în tendințe",
    tags=["Stocks"],
    response_model=StockList,
    responses={**ok(TRENDING_EXAMPLES), **error_responses(
        400, 401, 429, 503,
        examples={400: {"limitaInvalida": ("invalid_limit", "limit must be between 1 and 50")}},
    )},
)
def list_trending_stocks(
    exchange: Annotated[Optional[Exchange], Query(description="Opțional; lipsă = ambele burse")] = None,
    limit: Annotated[int, Query(ge=1, le=50, description="Implicit 10, maxim 50")] = 10,
    cursor: Cursor = None,
) -> StockList:
    """Ordonare: |changePct| descrescător, apoi symbol crescător. Include numai
    Stocks active cu preț acceptat în sesiunea curentă sau cea mai recentă și cu
    previousClose. Prețurile vechi rămân în listă cu freshness=delayed."""
    not_implemented("listTrendingStocks")


@router.get(
    "/stocks",
    operation_id="listStocks",
    summary="Filtrează și caută Stocks după nume sau simbol",
    tags=["Stocks"],
    response_model=StockList,
    responses={**ok(STOCK_LIST_EXAMPLES), **error_responses(
        400, 401, 429, 503,
        examples={400: {
            "intervalPret": ("invalid_price_range", "minPrice must be less than or equal to maxPrice"),
            "cursorAltFiltru": ("invalid_cursor", "cursor does not match the current filters"),
        }},
    )},
)
def list_stocks(
    q: Annotated[Optional[str], Query(min_length=1, max_length=50,
                                       description="Prefix de simbol sau fragment din nume, fără diferență între majuscule și minuscule")] = None,
    exchange: Annotated[Optional[Exchange], Query(description="Filtru după bursă")] = None,
    active: Annotated[bool, Query(description="Implicit true; false listează Stocks delistate păstrate în istoric")] = True,
    min_price: Annotated[Optional[str], Query(alias="minPrice", pattern=PRICE_FILTER,
                                               description="Preț minim inclusiv, USD; exclude Stocks fără preț")] = None,
    max_price: Annotated[Optional[str], Query(alias="maxPrice", pattern=PRICE_FILTER,
                                               description="Preț maxim inclusiv, USD")] = None,
    limit: Limit20 = 20,
    cursor: Cursor = None,
) -> StockList:
    """Filtrele se aplică înainte de limită. Ordonare: symbol crescător (stabilă).
    nextCursor este legat de filtre; un cursor folosit cu alte filtre returnează 400."""
    if min_price is not None and max_price is not None and float(min_price) > float(max_price):
        raise ApiError(400, "invalid_price_range", "minPrice must be less than or equal to maxPrice")
    not_implemented("listStocks")


@router.get(
    "/stocks/{symbol}",
    operation_id="getStock",
    summary="Detaliile unui Stock",
    tags=["Stocks"],
    response_model=StockDetail,
    responses={200: {"content": {"application/json": {"example": DETAIL_EXAMPLE}}},
               **error_responses(400, 401, 404, 429, 503, examples=SYMBOL_ERRORS)},
)
def get_stock(symbol: SymbolPath) -> StockDetail:
    """Date de referință. Un Stock delistat rămâne citibil cu active=false."""
    not_implemented("getStock")


@router.get(
    "/stocks/{symbol}/price",
    operation_id="getStockPrice",
    summary="Ultimul preț acceptat",
    tags=["Stocks"],
    response_model=StockPrice,
    responses={**ok(PRICE_EXAMPLES), **error_responses(
        400, 401, 404, 429, 503,
        examples={**SYMBOL_ERRORS, 503: {"pretTemporarIndisponibil": ("price_unavailable", "Price is temporarily unavailable, retry shortly")}},
    )},
)
def get_stock_price(symbol: SymbolPath) -> StockPrice:
    """Preț lipsă -> 200 cu price=null și freshness=unavailable.
    Defectarea stocării sau buget de rezervă epuizat -> 503 cu Retry-After (Lab 4).
    Nu declanșează nicio cerere către Market Data Provider."""
    not_implemented("getStockPrice")


@router.get(
    "/stocks/{symbol}/history",
    operation_id="getDailyHistory",
    summary="Istoricul zilnic al prețurilor",
    tags=["Stocks"],
    response_model=DailyHistory,
    responses={**ok(HISTORY_EXAMPLES), **error_responses(
        400, 401, 404, 429, 503,
        examples={400: {
            "intervalInvers": ("invalid_date_range", "from must be on or before to"),
            "intervalPreaLung": ("invalid_date_range", "the range must not exceed 366 days"),
        }, 404: SYMBOL_ERRORS[404]},
    )},
)
def get_daily_history(
    symbol: SymbolPath,
    date_from: Annotated[Optional[date], Query(alias="from", description="Prima zi inclusiv; implicit to - 30 zile")] = None,
    date_to: Annotated[Optional[date], Query(alias="to", description="Ultima zi inclusiv; implicit ziua curentă (ET)")] = None,
    limit: Limit20 = 20,
    cursor: Cursor = None,
) -> DailyHistory:
    """O bară per zi de tranzacționare, ordonate descrescător după tradingDate.
    Intervalul maxim este de 366 de zile (păstrarea din Lab 2)."""
    if date_from and date_to:
        if date_from > date_to:
            raise ApiError(400, "invalid_date_range", "from must be on or before to")
        if (date_to - date_from).days > 366:
            raise ApiError(400, "invalid_date_range", "the range must not exceed 366 days")
    not_implemented("getDailyHistory")
