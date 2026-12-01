"""Modelele API (camelCase) pentru Personal Investment Dashboard.

Câmpurile stocate folosesc snake_case (vezi SOLUTION.md, secțiunea 1).
Serverul face conversia snake_case -> camelCase și calculează câmpurile
derivate (freshness, ageSeconds, change, changePct, itemCount) la fiecare răspuns.
Sumele monetare sunt șiruri zecimale însoțite de monedă.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

# --- Tipuri comune -----------------------------------------------------------

SYMBOL_PATTERN = r"^[A-Z]{1,5}([.-][A-Z]{1,2})?$"
DECIMAL_PATTERN = r"^-?\d+\.\d{2,4}$"


class ApiModel(BaseModel):
    """Bază: câmpuri Python snake_case, nume publice camelCase."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Exchange(str, Enum):
    NASDAQ = "NASDAQ"
    NYSE = "NYSE"


class OverviewExchange(str, Enum):
    ALL = "ALL"
    NASDAQ = "NASDAQ"
    NYSE = "NYSE"


class Freshness(str, Enum):
    """Derivat din provider_time (regula din Lab 2):
    fresh: vechime <= 15 minute; delayed: vechime > 15 minute;
    unavailable: nu există un preț acceptat."""

    fresh = "fresh"
    delayed = "delayed"
    unavailable = "unavailable"


# --- Erori -------------------------------------------------------------------


class ErrorBody(BaseModel):
    code: str = Field(description="Cod stabil, interpretat de program", examples=["invalid_symbol"])
    message: str = Field(description="Explicație pentru om", examples=["symbol must be 1-5 uppercase letters, optionally followed by .X or -X"])


class ErrorResponse(BaseModel):
    """Singura structură JSON pentru erori, la toate endpoint-urile."""

    error: ErrorBody


# --- Prețuri -----------------------------------------------------------------


class PriceQuote(ApiModel):
    """Ultimul preț acceptat, cu actualitatea calculată de server."""

    price: Optional[str] = Field(
        description="Ultimul preț acceptat; null când lipsește (niciodată 0)",
        pattern=DECIMAL_PATTERN,
        examples=["227.48"],
    )
    currency: str = Field(examples=["USD"])
    change_pct: Optional[str] = Field(
        description="Derivat: (price - previousClose) / previousClose * 100; null fără previousClose",
        examples=["0.58"],
    )
    provider_time: Optional[datetime] = Field(
        description="Momentul observației la furnizor; baza regulii de actualitate",
        examples=["2026-11-10T14:46:00Z"],
    )
    freshness: Freshness = Field(description="Derivat din providerTime", examples=["fresh"])


class StockPrice(ApiModel):
    """Răspunsul GET /v1/stocks/{symbol}/price."""

    symbol: str = Field(pattern=SYMBOL_PATTERN, examples=["AAPL"])
    price: Optional[str] = Field(
        description="Ultimul preț acceptat; null când lipsește (niciodată 0)",
        pattern=DECIMAL_PATTERN,
        examples=["227.48"],
    )
    currency: str = Field(examples=["USD"])
    previous_close: Optional[str] = Field(
        description="Închiderea zilei de tranzacționare anterioare (din DailyBar); null dacă lipsește",
        pattern=DECIMAL_PATTERN,
        examples=["226.16"],
    )
    change: Optional[str] = Field(description="Derivat: price - previousClose", examples=["1.32"])
    change_pct: Optional[str] = Field(description="Derivat: change / previousClose * 100, două zecimale", examples=["0.58"])
    provider_time: Optional[datetime] = Field(
        description="Momentul observației la furnizor", examples=["2026-11-10T14:46:00Z"]
    )
    age_seconds: Optional[int] = Field(
        description="Derivat: acum - providerTime, în secunde; null fără preț", ge=0, examples=[845]
    )
    freshness: Freshness = Field(examples=["fresh"])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "symbol": "AAPL",
                    "price": "227.48",
                    "currency": "USD",
                    "previousClose": "226.16",
                    "change": "1.32",
                    "changePct": "0.58",
                    "providerTime": "2026-11-10T14:46:00Z",
                    "ageSeconds": 845,
                    "freshness": "fresh",
                }
            ]
        }
    )


# --- Stocks ------------------------------------------------------------------


class StockSummary(ApiModel):
    """Element de listă pentru filtrare, căutare și tendințe."""

    symbol: str = Field(pattern=SYMBOL_PATTERN, examples=["AAPL"])
    name: str = Field(examples=["Apple Inc."])
    exchange: Exchange = Field(examples=["NASDAQ"])
    active: bool = Field(description="Listat activ; un Stock inactiv nu poate fi adăugat în Watchlist", examples=[True])
    quote: PriceQuote


class StockList(ApiModel):
    stocks: list[StockSummary]
    next_cursor: Optional[str] = Field(
        description="Token opac pentru pagina următoare, sau null când nu mai există rezultate",
        examples=[None],
    )


class StockDetail(ApiModel):
    """Date de referință pentru ecranul de detalii. Prețul are endpoint propriu."""

    symbol: str = Field(pattern=SYMBOL_PATTERN, examples=["AAPL"])
    name: str = Field(examples=["Apple Inc."])
    exchange: Exchange = Field(examples=["NASDAQ"])
    instrument_type: str = Field(description="În prima versiune doar COMMON_STOCK", examples=["COMMON_STOCK"])
    active: bool = Field(examples=[True])
    currency: str = Field(examples=["USD"])
    reference_updated_at: datetime = Field(
        description="Ultima actualizare a datelor de referință (zilnic)", examples=["2026-11-10T06:00:00Z"]
    )


# --- Istoric zilnic ----------------------------------------------------------


class DailyBar(ApiModel):
    trading_date: date = Field(examples=["2026-11-09"])
    open: str = Field(pattern=DECIMAL_PATTERN, examples=["225.10"])
    high: str = Field(pattern=DECIMAL_PATTERN, examples=["227.90"])
    low: str = Field(pattern=DECIMAL_PATTERN, examples=["224.30"])
    close: str = Field(pattern=DECIMAL_PATTERN, examples=["226.16"])
    complete: bool = Field(
        description="true după închiderea sesiunii; false pentru ziua în curs (close = ultimul preț acceptat)",
        examples=[True],
    )


class DailyHistory(ApiModel):
    symbol: str = Field(pattern=SYMBOL_PATTERN, examples=["AAPL"])
    currency: str = Field(examples=["USD"])
    bars: list[DailyBar] = Field(description="Ordonate descrescător după tradingDate")
    next_cursor: Optional[str] = Field(examples=[None])


# --- Overview ----------------------------------------------------------------


class OverviewItem(ApiModel):
    symbol: str = Field(pattern=SYMBOL_PATTERN, examples=["AAPL"])
    name: str = Field(examples=["Apple Inc."])
    quote: PriceQuote


class MarketOverview(ApiModel):
    exchange: OverviewExchange = Field(examples=["ALL"])
    items: list[OverviewItem] = Field(description="Stocks reprezentative, în ordinea configurată")
    oldest_provider_time: Optional[datetime] = Field(
        description="Derivat: cel mai vechi providerTime dintre elemente", examples=["2026-11-10T14:45:30Z"]
    )
    snapshot_at: datetime = Field(
        description="Momentul construirii rezumatului (cached_at din Lab 4); nu este momentul furnizorului",
        examples=["2026-11-10T15:00:05Z"],
    )
    refreshing: bool = Field(
        description="true când rezumatul are 30-120 s și se actualizează în fundal (stale-while-revalidate, Lab 4)",
        examples=[False],
    )


# --- Watchlist ---------------------------------------------------------------


class WatchlistItem(ApiModel):
    symbol: str = Field(pattern=SYMBOL_PATTERN, examples=["AAPL"])
    name: str = Field(examples=["Apple Inc."])
    exchange: Exchange = Field(examples=["NASDAQ"])
    active: bool = Field(description="false pentru un Stock delistat după adăugare; poate fi eliminat", examples=[True])
    added_at: datetime = Field(examples=["2026-11-10T15:02:11Z"])
    quote: PriceQuote


class Watchlist(ApiModel):
    """Watchlist-ul privat al Utilizatorului autentificat (unul per Utilizator)."""

    item_count: int = Field(description="Derivat: numărul elementelor", ge=0, le=50, examples=[1])
    max_items: int = Field(description="Limita produsului", examples=[50])
    items: list[WatchlistItem] = Field(description="Ordonate descrescător după addedAt, apoi după symbol")
    updated_at: Optional[datetime] = Field(
        description="Ultima modificare confirmată; null dacă lista nu a fost încă modificată",
        examples=["2026-11-10T15:02:11Z"],
    )
