# Laboratorul 5 — Modelează Dashboard-ul și definește-i API-ul

**Produs:** Personal Investment Dashboard  
**Lanț:** model de date → endpoint-uri → definiții în cod (FastAPI) → OpenAPI → fluxul clientului

| Fișier | Conținut |
|---|---|
| `SOLUTION.md` | Modelul datelor, diagrama ER, inventarul endpoint-urilor, exemple JSON, politici API, fluxul clientului |
| `app/models.py` | Modelele cererilor și răspunsurilor (Pydantic), cu exemple |
| `app/routes/market.py`, `app/routes/watchlist.py` | Rutele, parametrii, validarea, erorile documentate; funcții **NEIMPLEMENTATE** |
| `app/errors.py`, `app/security.py` | Structura unică de erori, conversia 422 → 400, autentificarea Bearer |
| `scripts/export_openapi.py` | Generează `openapi.yaml` și `openapi.json` din cod |
| `requirements.txt` | Dependențele |
| `openapi.yaml`, `openapi.json` | Documentul OpenAPI 3.1 generat |
| `docs/swagger-verificare.png` | Captura verificării în Swagger Editor |

---

## 0. Punctul de pornire și schimbări față de Laboratoarele 2–4

Păstrăm deciziile anterioare:

- **Domeniul Stock (Lab 2):** common stock, Nasdaq și NYSE, USD, aproximativ 5.700 de Stocks; Stocks delistate rămân numai pentru istoric.
- **Actualitatea (Lab 2–4):** vechimea se calculează din momentul furnizorului (`provider_time`). Până la 15 minute prețul este în limita acceptată; peste 15 minute este **întârziat**; fără preț acceptat este **indisponibil**, niciodată `0`.
- **Watchlist (Lab 2–3):** privat, read-your-writes, adăugare și eliminare idempotente; adăugarea cere un Stock activ.
- **Arhitectura (Lab 3–4):** citirile nu contactează Market Data Provider. Datele de piață se citesc prin L1 → Redis → replica Market Data Store. Watchlist-ul se citește din User Data Store, fără cache.

| Decizie anterioară | Decizie în Lab 5 | Motiv |
|---|---|---|
| Lab 3–4: conturile și sesiunile în User Data Store | Utilizatorul este o **identitate externă**: tokenul Bearer conține `sub`; fără tabel User local și fără endpoint-uri de autentificare | Cerința laboratorului |
| Lab 3: identificator de listă trimis de browser | **Un singur Watchlist per Utilizator**, adresat ca `/v1/watchlist`; calea nu conține ID de Utilizator sau de listă | Formularea laboratorului („un Watchlist privat”) și eliminarea riscului de acces la lista altcuiva |
| Lab 2: History cu puncte la 5 minute | API-ul expune **istoricul zilnic** (o bară pe zi). Punctele la 5 minute rămân stocate intern și construiesc bara zilei curente | Domeniul laboratorului: „istoricul zilnic al prețurilor” |
| — | Concept nou: **Acțiuni în tendințe**, cu ordonare definită în secțiunea 1.4 | Domeniul laboratorului |
| Lab 2: daily summary fără bursă în Overview | Lista Stocks reprezentative din Overview devine o configurație stocată (`OVERVIEW_MEMBER`) | Rezultatul Overview trebuie să poată fi reconstruit identic din sursă (Lab 4) |

---

## 1. Modelul datelor

### 1.1. Entități și apartenența datelor

| Entitate | Scop | Identitate | Unde se află | Cine scrie |
|---|---|---|---|---|
| `STOCK` | Datele de referință ale unui instrument | `stock_id` | Market Data Store | Market Data Collector |
| `LATEST_PRICE` | Ultimul preț acceptat al unui Stock | `stock_id` (cel mult unul per Stock) | Market Data Store | Collector |
| `DAILY_BAR` | Open/high/low/close pentru o zi de tranzacționare | `stock_id` + `trading_date` | Market Data Store | Collector |
| `PRICE_POINT` | Observații la 5 minute; **intern**, construiesc bara zilei curente | `stock_id` + `provider_time` | Market Data Store | Collector |
| `OVERVIEW_MEMBER` | Configurația Stocks reprezentative din Overview | `overview_group` + `position` | Market Data Store | Configurare la lansarea versiunii |
| `SYNC_PROGRESS` | Progresul sincronizării (Lab 3–4); **intern** | `sync_key` | Market Data Store | Collector |
| `WATCHLIST` | Lista privată a unui Utilizator | `watchlist_id`; `owner_subject` unic | User Data Store | Dashboard (Watchlist Service) |
| `WATCHLIST_ITEM` | Un Stock din Watchlist | `watchlist_id` + `stock_id` | User Data Store | Dashboard (Watchlist Service) |
| `AUTHENTICATED_USER` | Identitatea externă din token | `subject` (`sub`) | Serviciul de identitate (extern) | — |

`WATCHLIST_ITEM.stock_id` referă logic un `STOCK` din altă stocare. Relația se verifică la adăugare de Watchlist Service; nu este o cheie străină în aceeași bază de date.

### 1.2. Câmpurile stocate

Tipurile SQL, constrângerile și indexurile se tratează ulterior. Mai jos sunt sensurile logice.

**`STOCK`**

| Câmp | Sens | Exemplu | Valoare lipsă |
|---|---|---|---|
| `stock_id` | Identificator intern stabil; simbolul se poate schimba | `5f1c2a90-…` | Obligatoriu, generat la prima acceptare |
| `symbol` | Simbolul bursier, unic între Stocks active | `AAPL` | Obligatoriu; lot respins de validator (Lab 3) |
| `name` | Numele companiei | `Apple Inc.` | Obligatoriu; lot respins |
| `exchange` | `NASDAQ` sau `NYSE` | `NASDAQ` | Obligatoriu; lot respins |
| `instrument_type` | În prima versiune doar `COMMON_STOCK` | `COMMON_STOCK` | Obligatoriu; alte tipuri sunt ignorate la sincronizare |
| `active` | Listat activ | `true` | Obligatoriu; un Stock dispărut din director devine `false`, nu este șters |
| `reference_updated_at` | Ultima actualizare a datelor de referință | `2026-11-10T06:00:00Z` | Obligatoriu |

**`LATEST_PRICE`**

| Câmp | Sens | Exemplu | Valoare lipsă |
|---|---|---|---|
| `stock_id` | Stock-ul prețului | `5f1c2a90-…` | — |
| `price` | Ultimul preț acceptat, zecimal | `227.48` | **Nu există rând** → API: `price: null`, `freshness: unavailable`; niciodată `0` |
| `currency` | Moneda | `USD` | Obligatoriu |
| `provider_time` | Momentul observației la furnizor | `2026-11-10T14:46:00Z` | Obligatoriu; observație fără timp respinsă |
| `fetched_at` | Momentul primirii de către Collector | `2026-11-10T14:47:12Z` | Obligatoriu; doar operațional, nu decide actualitatea |

Rândul se înlocuiește numai de o observație cu `provider_time` mai nou (Lab 3).

**`DAILY_BAR`**

| Câmp | Sens | Exemplu | Valoare lipsă |
|---|---|---|---|
| `stock_id`, `trading_date` | Stock-ul și ziua de tranzacționare (ET) | `2026-11-09` | Obligatorii |
| `open_price`, `high_price`, `low_price`, `close_price` | Valorile zilei | `225.10`, `227.90`, `224.30`, `226.16` | Toate obligatorii; o zi fără date nu are rând |
| `currency` | Moneda | `USD` | Obligatoriu |
| `complete` | `true` după închiderea sesiunii; `false` pentru ziua curentă | `true` | Obligatoriu |
| `last_provider_time` | Ultima observație inclusă | `2026-11-09T21:00:00Z` | Obligatoriu |

**`PRICE_POINT`** (intern): `stock_id`, `provider_time`, `price`, `currency`. Toate sunt obligatorii; un punct lipsă înseamnă că intervalul nu a fost primit, nu că prețul a fost zero.

**`OVERVIEW_MEMBER`**: `overview_group` (`ALL`, `NASDAQ`, `NYSE`), `position` (1, 2, …), `stock_id`. Toate sunt obligatorii. Un membru fără preț apare în Overview cu `freshness: unavailable`.

**`SYNC_PROGRESS`** (intern): `sync_key`, `dataset`, `scan_id`, `position`, `last_attempt_at`, `last_success_at`, `next_allowed_at`, `last_error_code`. `position` lipsă înseamnă că scanarea pornește de la poziția inițială. `last_success_at` lipsă înseamnă că nu există încă o scanare reușită. `last_error_code` lipsă înseamnă că ultima încercare a reușit.

**`WATCHLIST`**

| Câmp | Sens | Exemplu | Valoare lipsă |
|---|---|---|---|
| `watchlist_id` | Identificator intern | `8a7e…` | Generat la prima adăugare |
| `owner_subject` | `sub` din token; unic | `auth0|6719…` | Obligatoriu; nu este primit niciodată de la client |
| `created_at` | Prima adăugare | `2026-11-10T15:02:11Z` | Obligatoriu |
| `updated_at` | Ultima modificare confirmată | `2026-11-10T15:02:11Z` | Obligatoriu |

Un Utilizator fără rând `WATCHLIST` are o listă goală. Rândul se creează la prima adăugare.

**`WATCHLIST_ITEM`**: `watchlist_id`, `stock_id`, `added_at` (obligatorii). Perechea `watchlist_id` + `stock_id` este unică, deci adăugarea repetată nu creează dubluri. O listă are cel mult **50** de elemente.

### 1.3. Diagrama ER

```mermaid
erDiagram
    AUTHENTICATED_USER ||--o| WATCHLIST : "owns (external identity)"
    WATCHLIST ||--o{ WATCHLIST_ITEM : "contains, max 50"
    STOCK ||--o{ WATCHLIST_ITEM : "is listed in"
    STOCK ||--o| LATEST_PRICE : "has current"
    STOCK ||--o{ DAILY_BAR : "has daily history"
    STOCK ||--o{ PRICE_POINT : "has intraday points"
    STOCK ||--o{ OVERVIEW_MEMBER : "is shown in"

    AUTHENTICATED_USER {
        string subject PK "sub from token, Identity Service"
    }
    WATCHLIST {
        uuid watchlist_id PK "User Data Store"
        string owner_subject UK
        datetime created_at
        datetime updated_at
    }
    WATCHLIST_ITEM {
        uuid watchlist_id PK, FK "User Data Store"
        uuid stock_id PK, FK "logical reference"
        datetime added_at
    }
    STOCK {
        uuid stock_id PK "Market Data Store"
        string symbol UK
        string name
        string exchange
        string instrument_type
        boolean active
        datetime reference_updated_at
    }
    LATEST_PRICE {
        uuid stock_id PK, FK "Market Data Store"
        decimal price
        string currency
        datetime provider_time
        datetime fetched_at
    }
    DAILY_BAR {
        uuid stock_id PK, FK "Market Data Store"
        date trading_date PK
        decimal open_price
        decimal high_price
        decimal low_price
        decimal close_price
        string currency
        boolean complete
        datetime last_provider_time
    }
    PRICE_POINT {
        uuid stock_id PK, FK "internal"
        datetime provider_time PK
        decimal price
        string currency
    }
    OVERVIEW_MEMBER {
        string overview_group PK "ALL, NASDAQ, NYSE"
        int position PK
        uuid stock_id FK
    }
    SYNC_PROGRESS {
        string sync_key PK "internal, Collector"
        string dataset
        string scan_id
        string position
        datetime last_attempt_at
        datetime last_success_at
        datetime next_allowed_at
        string last_error_code
    }
```

**Cardinalitate:**
- Un Utilizator are zero sau un Watchlist.
- Un Watchlist are 0–50 de elemente.
- Un Stock poate apărea în multe Watchlist-uri.
- Un Stock are zero sau un preț curent, zero sau mai multe bare zilnice și puncte intraday.

`SYNC_PROGRESS` nu are relații: cheia ei descrie un set de date și o acoperire (Lab 4, Lecția 4), nu un Stock anume.

**Apartenența datelor:** `WATCHLIST` și `WATCHLIST_ITEM` sunt în User Data Store și aparțin unui singur `owner_subject`. Toate celelalte entități sunt date publice de piață din Market Data Store, scrise numai de Collector.

### 1.4. Valori stocate și valori derivate

Serverul calculează la fiecare răspuns următoarele câmpuri. Nu le stochează și nu le acceptă de la client.

| Câmp API | Calcul | Valoare lipsă |
|---|---|---|
| `previousClose` | `close_price` din ultima `DAILY_BAR` cu `complete = true`, înaintea zilei curente | `null` |
| `change` | `price − previousClose` | `null` dacă lipsește oricare |
| `changePct` | `change / previousClose × 100`, rotunjit la 2 zecimale | `null` |
| `ageSeconds` | `acum − provider_time`, în secunde | `null` fără preț |
| `freshness` | `fresh` dacă `ageSeconds ≤ 900`; `delayed` dacă `> 900`; `unavailable` fără preț | — |
| `itemCount` | Numărul de `WATCHLIST_ITEM` ale proprietarului | `0` |
| `oldestProviderTime` (Overview) | Cel mai vechi `provider_time` dintre elementele Overview | `null` dacă niciun element nu are preț |
| `snapshotAt`, `refreshing` (Overview) | `cached_at` al copiei din cache; `refreshing = true` între 30 și 120 s (stale-while-revalidate, Lab 4) | — |
| Bara zilei curente | Agregare din `PRICE_POINT` până la închidere, cu `complete = false` | Fără bară dacă nu există puncte |

`freshness` nu se stochează și nu se pune în cache, deoarece se schimbă odată cu trecerea timpului (decizie păstrată din Lab 4).

**Ordonarea Acțiunilor în tendințe:**

1. Se iau numai Stocks cu `active = true`, cu `LATEST_PRICE` din sesiunea curentă sau cea mai recentă și cu `previousClose`.
2. Se ordonează după `|changePct|` descrescător; la egalitate, după `symbol` crescător.
3. Prețurile vechi rămân în listă cu `freshness: delayed`; nu sunt prezentate ca actuale.

### 1.5. Denumiri

- Câmpurile stocate folosesc `snake_case`: `provider_time`, `close_price`.
- Câmpurile API folosesc `camelCase`: `providerTime`, `close`. Conversia se face pe server (`alias_generator=to_camel` în `app/models.py`).
- Booleenele au nume directe: `active`, `complete`, `refreshing`.
- Sumele monetare sunt șiruri zecimale însoțite de monedă: `"price": "227.48", "currency": "USD"`.

---

## 2. Endpoint-urile clientului

### 2.1. Inventar

| Acțiunea produsului | Metodă și cale cu versiune | Parametri sau corp | Succes | Regulă de acces |
|---|---|---|---|---|
| Consultarea generală a pieței | `GET /v1/market/overview` | `exchange` = `ALL` (implicit), `NASDAQ` sau `NYSE` | `200` `MarketOverview` | Orice Utilizator autentificat; date publice |
| Acțiuni în tendințe | `GET /v1/stocks/trending` | `exchange?`, `limit` 1–50 (implicit 10), `cursor?` | `200` `StockList` | Autentificat; date publice |
| Filtrare și căutare după nume sau simbol | `GET /v1/stocks` | `q?`, `exchange?`, `active` (implicit `true`), `minPrice?`, `maxPrice?`, `limit` 1–100 (implicit 20), `cursor?` | `200` `StockList` | Autentificat; date publice |
| Detaliile unei Acțiuni | `GET /v1/stocks/{symbol}` | `symbol` în cale | `200` `StockDetail` | Autentificat; date publice |
| Cel mai recent preț acceptat | `GET /v1/stocks/{symbol}/price` | `symbol` | `200` `StockPrice` | Autentificat; date publice |
| Istoricul zilnic al prețurilor | `GET /v1/stocks/{symbol}/history` | `symbol`, `from?`, `to?`, `limit` 1–100 (implicit 20), `cursor?` | `200` `DailyHistory` | Autentificat; date publice |
| Citirea Watchlist-ului meu | `GET /v1/watchlist` | — | `200` `Watchlist` | Doar lista proprietarului `sub` |
| Adăugarea unei Acțiuni | `PUT /v1/watchlist/items/{symbol}` | `symbol`; fără corp | `201` adăugat / `200` deja prezent, `WatchlistItem` | Doar lista proprietarului `sub` |
| Eliminarea unei Acțiuni | `DELETE /v1/watchlist/items/{symbol}` | `symbol`; fără corp | `204` | Doar lista proprietarului `sub` |

Adăugarea folosește `PUT` pe URL-ul elementului, nu `POST` pe colecție. Elementul are un URL cunoscut (simbolul), iar repetarea cererii are același efect. Aceasta este regula de idempotență din Lab 3.

### 2.2. Erori: o singură structură

```json
{
  "error": {
    "code": "invalid_symbol",
    "message": "symbol must be 1-5 uppercase letters, optionally followed by .X or -X"
  }
}
```

| Stare | Când | Coduri `error.code` |
|---|---|---|
| `400` | Date de intrare invalide (inclusiv validarea framework-ului, convertită din 422) | `invalid_symbol`, `invalid_exchange`, `invalid_query`, `invalid_limit`, `invalid_cursor`, `invalid_price`, `invalid_price_range`, `invalid_date`, `invalid_date_range`, `invalid_active` |
| `401` | Token absent, invalid sau expirat | `authentication_required`, `invalid_token` |
| `404` | Simbol valid, dar niciun Stock suportat | `stock_not_found` |
| `409` | Adăugarea contrazice starea curentă | `stock_not_active`, `watchlist_full` |
| `429` | Limita de frecvență depășită; antet `Retry-After` | `rate_limited` |
| `503` | Stocarea nu răspunde, bugetul de acces de rezervă este epuizat (Lab 4) sau scrierea nu poate fi confirmată; antet `Retry-After` | `service_unavailable`, `price_unavailable`, `overview_unavailable`, `change_not_confirmed` |
| `501` | Doar în acest laborator: operație neimplementată | `not_implemented` |

**Indisponibil nu înseamnă eroare.** Un preț lipsă este un rezultat valid: `200` cu `price: null` și `freshness: "unavailable"`. O defectare a stocării este o eroare: `503`. Această distincție vine din Lab 3, secvența B.

### 2.3. Operațiile

#### `GET /v1/market/overview`

- **Intrare:** `exchange` este opțional, cu valorile `ALL` (implicit), `NASDAQ` sau `NYSE`. Orice altă valoare dă `400 invalid_exchange`.
- **Răspuns:** elementele `OVERVIEW_MEMBER` în ordinea `position`, fiecare cu propriul `quote`. Nu este paginat: lista este fixă și scurtă.
- **Cache (Lab 4):** L1 5 s; Redis cu stale-while-revalidate. O copie de 30–120 s se returnează cu `refreshing: true`.

```json
{
  "exchange": "ALL",
  "items": [
    { "symbol": "AAPL", "name": "Apple Inc.",
      "quote": { "price": "227.48", "currency": "USD", "changePct": "0.58", "providerTime": "2026-11-10T14:46:00Z", "freshness": "fresh" } },
    { "symbol": "MSFT", "name": "Microsoft Corporation",
      "quote": { "price": "512.10", "currency": "USD", "changePct": "-0.21", "providerTime": "2026-11-10T14:45:30Z", "freshness": "fresh" } }
  ],
  "oldestProviderTime": "2026-11-10T14:45:30Z",
  "snapshotAt": "2026-11-10T15:00:05Z",
  "refreshing": false
}
```

Erori: `400`, `401`, `429`, `503 overview_unavailable`.

#### `GET /v1/stocks/trending`

- **Intrare:**
  - `exchange` opțional; lipsa lui înseamnă ambele burse.
  - `limit` între 1 și 50, implicit 10; în afara intervalului dă `400 invalid_limit`.
  - `cursor` opțional.
- **Ordonare:** cea din secțiunea 1.4. Cursorul păstrează cheia ultimului element (`|changePct|`, `symbol`) și filtrul `exchange`.

```http
GET /v1/stocks/trending?limit=3
Authorization: Bearer <token>
```

```json
{
  "stocks": [
    { "symbol": "SMCI", "name": "Super Micro Computer, Inc.", "exchange": "NASDAQ", "active": true,
      "quote": { "price": "41.20", "currency": "USD", "changePct": "-8.75", "providerTime": "2026-11-10T14:46:00Z", "freshness": "fresh" } },
    { "symbol": "PLTR", "name": "Palantir Technologies Inc.", "exchange": "NASDAQ", "active": true,
      "quote": { "price": "96.42", "currency": "USD", "changePct": "6.31", "providerTime": "2026-11-10T14:45:30Z", "freshness": "fresh" } },
    { "symbol": "NVDA", "name": "NVIDIA Corporation", "exchange": "NASDAQ", "active": true,
      "quote": { "price": "188.35", "currency": "USD", "changePct": "1.94", "providerTime": "2026-11-10T14:46:00Z", "freshness": "fresh" } }
  ],
  "nextCursor": "eyJwb3MiOiIxLjk0fE5WREEiLCJmIjoidHJlbmRpbmd8QUxMIn0"
}
```

Prețurile se schimbă între pagini, deci un Stock își poate schimba locul în clasament. Cursorul continuă după cheia ultimului element afișat, fără să repete sau să garanteze o imagine fixă a pieței.

#### `GET /v1/stocks` (filtrare și căutare)

| Parametru | Obligatoriu | Implicit | Validare |
|---|---|---|---|
| `q` | nu | — | 1–50 caractere. Se potrivește cu un **prefix de simbol** sau cu un **fragment din nume**, fără diferență între majuscule și minuscule |
| `exchange` | nu | ambele | `NASDAQ` sau `NYSE` |
| `active` | nu | `true` | boolean; `false` listează Stocks delistate păstrate în istoric |
| `minPrice`, `maxPrice` | nu | — | Zecimal pozitiv, cel mult 4 zecimale; `minPrice ≤ maxPrice`. Excluse Stocks fără preț |
| `limit` | nu | `20` | 1–100 |
| `cursor` | nu | — | Primit de la pagina anterioară, cu **aceleași** filtre; altfel `400 invalid_cursor` |

**Ordonare:** `symbol` crescător; simbolul este unic, deci ordinea e stabilă. Filtrele se aplică **înainte** de limită.

**Pagină filtrată:** `GET /v1/stocks?exchange=NASDAQ&minPrice=150&maxPrice=250&limit=2`

```json
{
  "stocks": [
    { "symbol": "AAPL", "name": "Apple Inc.", "exchange": "NASDAQ", "active": true,
      "quote": { "price": "227.48", "currency": "USD", "changePct": "0.58", "providerTime": "2026-11-10T14:46:00Z", "freshness": "fresh" } },
    { "symbol": "AMZN", "name": "Amazon.com, Inc.", "exchange": "NASDAQ", "active": true,
      "quote": { "price": "201.75", "currency": "USD", "changePct": "-0.44", "providerTime": "2026-11-10T14:45:30Z", "freshness": "fresh" } }
  ],
  "nextCursor": "eyJwb3MiOiJBTVpOIiwiZiI6Ik5BU0RBUXwxNTB8MjUwIn0"
}
```

Pagina următoare se cere cu aceleași filtre: `GET /v1/stocks?exchange=NASDAQ&minPrice=150&maxPrice=250&limit=2&cursor=eyJwb3MiOiJBTVpOIiwi…`.

**Căutare cu un preț indisponibil:** `GET /v1/stocks?q=micro`

```json
{
  "stocks": [
    { "symbol": "MSFT", "name": "Microsoft Corporation", "exchange": "NASDAQ", "active": true,
      "quote": { "price": "512.10", "currency": "USD", "changePct": "-0.21", "providerTime": "2026-11-10T14:45:30Z", "freshness": "fresh" } },
    { "symbol": "MU", "name": "Micron Technology, Inc.", "exchange": "NASDAQ", "active": true,
      "quote": { "price": null, "currency": "USD", "changePct": null, "providerTime": null, "freshness": "unavailable" } }
  ],
  "nextCursor": null
}
```

**Rezultat gol:** `GET /v1/stocks?q=zzzz` este un filtru valid fără rezultate și returnează `200`:

```json
{ "stocks": [], "nextCursor": null }
```

**Eroare:** `GET /v1/stocks?minPrice=300&maxPrice=100` → `400`

```json
{ "error": { "code": "invalid_price_range", "message": "minPrice must be less than or equal to maxPrice" } }
```

#### `GET /v1/stocks/{symbol}`

- **Intrare:** `symbol` trebuie să respecte `^[A-Z]{1,5}([.-][A-Z]{1,2})?$` (exemple: `AAPL`, `BRK.B`). Clientul normalizează la majuscule înainte de cerere.
- **Răspuns:** un Stock delistat rămâne citibil, cu `active: false`.

```json
{
  "symbol": "NVDA",
  "name": "NVIDIA Corporation",
  "exchange": "NASDAQ",
  "instrumentType": "COMMON_STOCK",
  "active": true,
  "currency": "USD",
  "referenceUpdatedAt": "2026-11-10T06:00:00Z"
}
```

Erori: `400 invalid_symbol`, `401`, `404 stock_not_found`, `429`, `503`.

#### `GET /v1/stocks/{symbol}/price`

Răspunsul are trei forme posibile: actual, întârziat sau indisponibil.

```json
{
  "symbol": "NVDA", "price": "188.35", "currency": "USD",
  "previousClose": "184.77", "change": "3.58", "changePct": "1.94",
  "providerTime": "2026-11-10T14:46:00Z", "ageSeconds": 845, "freshness": "fresh"
}
```

```json
{
  "symbol": "MU", "price": null, "currency": "USD",
  "previousClose": null, "change": null, "changePct": null,
  "providerTime": null, "ageSeconds": null, "freshness": "unavailable"
}
```

Când vechimea depășește 900 s, răspunsul are aceleași valori, cu `freshness: "delayed"`.

Erori: `400 invalid_symbol`, `401`, `404 stock_not_found`, `429`, `503 price_unavailable` cu `Retry-After: 2`. Ultima apare când stocarea nu răspunde sau bugetul de acces de rezervă este epuizat (Lab 4, 4.3).

#### `GET /v1/stocks/{symbol}/history`

| Parametru | Implicit | Validare |
|---|---|---|
| `from` | `to − 30 zile` | Dată `YYYY-MM-DD` |
| `to` | Ziua curentă (ET) | Dată; `from ≤ to`, altfel `400 invalid_date_range` |
| — | — | Interval maxim 366 de zile, cât păstrarea din Lab 2 |
| `limit` | `20` | 1–100 |
| `cursor` | — | Același `symbol`, `from`, `to` |

**Ordonare:** `tradingDate` descrescător. Ziua curentă apare cu `complete: false`.

`GET /v1/stocks/NVDA/history?from=2026-11-06&to=2026-11-10&limit=3`

```json
{
  "symbol": "NVDA",
  "currency": "USD",
  "bars": [
    { "tradingDate": "2026-11-10", "open": "185.10", "high": "189.20", "low": "184.60", "close": "188.35", "complete": false },
    { "tradingDate": "2026-11-09", "open": "182.40", "high": "185.90", "low": "181.75", "close": "184.77", "complete": true },
    { "tradingDate": "2026-11-06", "open": "180.05", "high": "183.10", "low": "179.40", "close": "182.20", "complete": true }
  ],
  "nextCursor": null
}
```

**Rezultat gol:** un interval valid fără zile de tranzacționare (`from=2026-11-07&to=2026-11-08`, un weekend) returnează `200` cu `"bars": []`.

#### `GET /v1/watchlist`

- **Acces:** proprietarul este `sub` din token; nu există parametri de identitate.
- **Paginare:** lista are cel mult 50 de elemente, deci **nu este paginată**.
- **Ordonare:** `addedAt` descrescător, apoi `symbol`.
- **Antet:** `Cache-Control: no-store`.

```json
{
  "itemCount": 1,
  "maxItems": 50,
  "items": [
    { "symbol": "AAPL", "name": "Apple Inc.", "exchange": "NASDAQ", "active": true,
      "addedAt": "2026-11-10T15:02:11Z",
      "quote": { "price": "227.48", "currency": "USD", "changePct": "0.58", "providerTime": "2026-11-10T14:46:00Z", "freshness": "fresh" } }
  ],
  "updatedAt": "2026-11-10T15:02:11Z"
}
```

Un Utilizator nou primește tot `200`:

```json
{ "itemCount": 0, "maxItems": 50, "items": [], "updatedAt": null }
```

#### `PUT /v1/watchlist/items/{symbol}`

- **Corp:** fără corp. Serverul stabilește proprietarul (`sub`) și `addedAt`. Câmpuri precum `ownerSubject` sau `addedAt` nu fac parte din niciun model de intrare.
- **Verificări, în ordine:**
  1. token valid;
  2. formatul simbolului (`400`);
  3. Stock-ul există (`404`);
  4. Stock-ul este activ (`409 stock_not_active`);
  5. lista are sub 50 de elemente (`409 watchlist_full`);
  6. scriere atomică condiționată de proprietar (Lab 3).
- **Succes:** raportat numai după confirmarea scrierii. `201` dacă elementul a fost adăugat, `200` dacă era deja prezent; corpul este `WatchlistItem`.
- **Confirmare pierdută:** `503 change_not_confirmed`. Repetarea cererii este sigură.
- **Read-your-writes:** următorul `GET /v1/watchlist`, pe orice instanță, include elementul, deoarece se citește din User Data Store.

```json
{
  "symbol": "NVDA", "name": "NVIDIA Corporation", "exchange": "NASDAQ", "active": true,
  "addedAt": "2026-11-10T15:04:30Z",
  "quote": { "price": "188.35", "currency": "USD", "changePct": "1.94", "providerTime": "2026-11-10T14:46:00Z", "freshness": "fresh" }
}
```

#### `DELETE /v1/watchlist/items/{symbol}`

- **Succes:** `204` fără corp, inclusiv dacă Stock-ul nu era în listă, deoarece starea dorită este atinsă.
- **Delistate:** eliminarea este permisă și pentru Stocks delistate.
- **Erori:** `400`, `401`, `429`, `503 change_not_confirmed`.

### 2.4. Integrări ale serverului (fără endpoint-uri pentru client)

| Integrare | Cine apelează | Ce face |
|---|---|---|
| Market Data Collector → Market Data Provider | Collector, cu credențiale păstrate pe server | Cere loturi de date de referință, prețuri și bare zilnice; respectă cota, `Retry-After` și pauzele (Lab 3) |
| Collector → Market Data Store (lider) | Collector | Validează și salvează atomic loturile și `SYNC_PROGRESS` |
| Dashboard → Redis / replici | Instanțele Dashboard | Citirile cache-aside din Lab 4; copiile din cache nu au endpoint-uri |
| Dashboard → User Data Store | Watchlist Service | Citiri și scrieri ale Watchlist-ului |
| Dashboard → serviciul de identitate | `current_subject` | Verifică tokenul și extrage `sub` |

Niciun endpoint al clientului nu declanșează o cerere către furnizor.

### 2.5. Politici API comune

**1. Versiunea.** Versiunea majoră este în cale: `/v1/...`. `info.version` din OpenAPI (`1.0.0`) descrie revizia documentului.

| Schimbare | Decizie |
|---|---|
| Adăugarea câmpului opțional `volume` în `DailyBar` | **Compatibilă**, rămâne în `v1`; clienții ignoră câmpurile necunoscute |
| Adăugarea filtrului opțional `sector` în `GET /v1/stocks` | **Compatibilă**: lipsa lui păstrează comportamentul actual |
| Transformarea lui `price` din șir zecimal în număr sau redenumirea `providerTime` | **Incompatibilă**: contract nou `/v2`, cu `v1` păstrat până la retragerea anunțată |
| O valoare nouă pentru `freshness` | Necesită regulă în client: o valoare necunoscută se tratează ca `unavailable` |

**2. Autentificarea.**
- Fiecare cerere poartă `Authorization: Bearer <token>`, emis de serviciul de identitate. Serverul verifică semnătura și expirarea și folosește `sub` ca proprietar.
- Token absent: `401 authentication_required`. Token invalid sau expirat: `401 invalid_token`.
- Watchlist-ul nu are ID în cale, deci nu există o resursă privată a altcuiva care să poată fi adresată. Apartenența se verifică din nou în condiția scrierii.

**3. Paginarea și limitele de frecvență.**
- Listele folosesc **cursor opac** și `limit`: 1–100, implicit 20; la tendințe 1–50, implicit 10.
- Ordonarea este stabilă și documentată pentru fiecare listă. Filtrele se aplică înaintea limitei.
- `nextCursor: null` înseamnă final. O listă goală dă `200`.
- Cursorul codifică cheia ultimului element și filtrele. Un cursor folosit cu alte filtre dă `400 invalid_cursor`.
- **Limite de frecvență per `sub`:** 300 de cereri pe minut pentru date de piață (prețul cerut o dată pe secundă înseamnă 60/min) și 30 de modificări pe minut pentru Watchlist. La depășire: `429 rate_limited` cu `Retry-After`.
- **Clientul la `429`:**
  - așteaptă `Retry-After` secunde, fără reîncercări imediate;
  - suspendă actualizarea periodică a prețului;
  - păstrează pe ecran ultimele date cu ora lor de la furnizor și mesajul „Actualizare amânată”;
  - dacă antetul lipsește, folosește pauze crescătoare cu variație aleatorie (1, 2, 4 … maxim 30 s).
- Aceeași regulă se aplică la `503` cu `Retry-After` (Lab 4).

---

## 3. OpenAPI generat din codul sursă

### 3.1. Structura codului

- `app/models.py` definește modelele Pydantic. Câmpurile sunt în `snake_case` în Python și se publică în `camelCase` prin alias. Fiecare model are descrieri, `pattern`, limite și exemple.
- `app/routes/*.py` definește rutele:
  - `operation_id` stabil;
  - parametri cu validare (`ge`, `le`, `pattern`, `Enum`);
  - exemple de răspuns cu nume: `filtrat`, `cautare`, `gol`, `actual`, `intarziat`, `indisponibil`;
  - erori documentate prin `error_responses(...)`.
- Funcțiile se opresc în `not_implemented(...)` și răspund `501`. Verificările între parametri (`minPrice ≤ maxPrice`, `from ≤ to`) sunt implementate înainte de oprire.
- `app/errors.py` convertește validarea FastAPI (422) în `400` cu structura unică și elimină 422 din documentul generat.
- `app/main.py` restaurează exemplele de răspuns exact cum sunt declarate în rute. Generatorul FastAPI elimină implicit valorile `null` (`exclude_none`), iar fără această corecție exemplele ar pierde `"nextCursor": null` sau `"price": null`. Problema a fost găsită la verificarea în Swagger Editor.
- `app/security.py` declară schema `bearerAuth`. Verificarea reală a tokenului este **NEIMPLEMENTATĂ**. Un stub acceptă doar `dev-token`, ca erorile să poată fi încercate local.

### 3.2. Generarea

```sh
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/export_openapi.py        # -> openapi.yaml și openapi.json (OpenAPI 3.1.0)
uvicorn app.main:app --reload           # opțional: Swagger UI la http://localhost:8000/docs
```

Documentul generat a fost validat cu `openapi-spec-validator`. Toate exemplele de răspuns au fost validate cu modelele lor Pydantic.

### 3.3. Verificarea în instrumentul de vizualizare

Documentul `openapi.yaml` a fost deschis în [Swagger Editor](https://editor.swagger.io/) și comparat cu inventarul din secțiunea 2.1:

| Inventar | `operationId` în OpenAPI | Coduri documentate |
|---|---|---|
| `GET /v1/market/overview` | `getMarketOverview` | 200, 400, 401, 429, 503 |
| `GET /v1/stocks/trending` | `listTrendingStocks` | 200, 400, 401, 429, 503 |
| `GET /v1/stocks` | `listStocks` | 200 (exemple `filtrat`, `cautare`, `gol`), 400, 401, 429, 503 |
| `GET /v1/stocks/{symbol}` | `getStock` | 200, 400, 401, 404, 429, 503 |
| `GET /v1/stocks/{symbol}/price` | `getStockPrice` | 200 (`actual`, `intarziat`, `indisponibil`), 400, 401, 404, 429, 503 |
| `GET /v1/stocks/{symbol}/history` | `getDailyHistory` | 200 (`pagina`, `gol`), 400, 401, 404, 429, 503 |
| `GET /v1/watchlist` | `getWatchlist` | 200 (`cuElemente`, `gol`), 401, 429, 503 |
| `PUT /v1/watchlist/items/{symbol}` | `addWatchlistItem` | 200, 201, 400, 401, 404, 409, 429, 503 |
| `DELETE /v1/watchlist/items/{symbol}` | `removeWatchlistItem` | 204, 400, 401, 429, 503 |

Verificări făcute în instrument:

- [x] Toate cele 9 operații și schema de securitate `bearerAuth` sunt vizibile.
- [x] Exemplul de pagină filtrată (`filtrat`), lista goală (`gol`) și o eroare (`400 invalid_price_range`) apar la `GET /v1/stocks`.
- [x] Câmpurile API sunt în camelCase. `price` și `providerTime` sunt `null`-abile. Codul 422 nu apare.

![Verificare în Swagger Editor](docs/swagger-verificare.png)

---

## 4. Fluxul clientului

```text
Open trending Stocks -> open one Stock for more market data -> add it to Watchlist
```

**URL de bază:** `https://api.dashboard.example`, ales prin configurația aplicației; local: `http://localhost:8000`. Fiecare cerere poartă:

```http
Authorization: Bearer <access-token>
Accept: application/json
```

```mermaid
sequenceDiagram
    actor U as Utilizator
    participant C as Client application
    participant API as Dashboard API v1

    U->>C: Deschide Acțiunile în tendințe
    C->>API: 1. GET /v1/stocks/trending?limit=10
    API-->>C: 200 StockList
    C-->>U: Lista ordonată după variația zilei
    U->>C: Alege NVDA
    par Ecranul cu detalii
        C->>API: 2. GET /v1/stocks/NVDA
        API-->>C: 200 StockDetail
    and
        C->>API: 3. GET /v1/stocks/NVDA/price
        API-->>C: 200 StockPrice
    and
        C->>API: 4. GET /v1/stocks/NVDA/history?limit=20
        API-->>C: 200 DailyHistory
    and
        C->>API: 5. GET /v1/watchlist
        API-->>C: 200 Watchlist
    end
    C-->>U: Detalii, preț, istoric și butonul Adaugă
    loop Cât timp ecranul este deschis, o dată pe secundă
        C->>API: GET /v1/stocks/NVDA/price
        API-->>C: 200 StockPrice sau 429 / 503 cu Retry-After
    end
    U->>C: Apasă Adaugă în Watchlist
    C->>API: 6. PUT /v1/watchlist/items/NVDA
    alt Adăugat sau deja prezent
        API-->>C: 201 sau 200 WatchlistItem
        C-->>U: În Watchlist
    else Stock inactiv sau listă plină
        API-->>C: 409 cu error JSON
        C-->>U: Motivul respingerii
    else Rezultat neconfirmat
        API-->>C: 503 change_not_confirmed
        C-->>U: Nu s-a putut confirma, reîncearcă
    end
```

### 4.1. Apelurile, în ordine

| # | Cerere | Răspuns de succes | Folosit pentru |
|---|---|---|---|
| 1 | `GET /v1/stocks/trending?limit=10` | `200`, exemplul din 2.3 (SMCI, PLTR, NVDA …) | Lista de tendințe |
| 2 | `GET /v1/stocks/NVDA` | `200 StockDetail` (nume, bursă, `active`) | Antetul ecranului |
| 3 | `GET /v1/stocks/NVDA/price` | `200 StockPrice` (`188.35`, `+1.94%`, `fresh`) | Prețul, variația și eticheta de actualitate |
| 4 | `GET /v1/stocks/NVDA/history?limit=20` | `200 DailyHistory` (ultimele 20 de zile) | Graficul istoric |
| 5 | `GET /v1/watchlist` | `200 Watchlist` | Starea butonului: „Adaugă” sau „În Watchlist” |
| 6 | `PUT /v1/watchlist/items/NVDA` | `201 WatchlistItem` | Confirmarea adăugării |

- **Paralel:** apelurile 2–5 sunt independente și pornesc în paralel.
- **Watchlist separat:** apelul 5 nu face parte din răspunsul de detalii, ca datele publice să rămână fără informații private (regula cache-ului din Lab 4).
- **Actualizarea prețului:** apelul 3 se repetă o dată pe secundă, cât timp ecranul este vizibil (comportamentul din Lab 2).

### 4.2. Ce afișează UI-ul

| Ecran / pas | La încărcare | La succes | Listă goală sau valoare lipsă | Cerere eșuată |
|---|---|---|---|---|
| Tendințe (1) | Schelet de listă | Rânduri cu simbol, preț, `changePct` colorat, ora furnizorului; eticheta „Întârziat” la `delayed` | „Nu există încă Acțiuni în tendințe pentru sesiunea curentă” | `401`: ecran de autentificare. `429`/`503`: „Date temporar indisponibile”, reîncercare după `Retry-After`. Rețea: „Fără conexiune” + Reîncearcă |
| Detalii (2–4) | Schelet per secțiune; secțiunile apar independent | Nume, bursă; preț cu ora furnizorului și eticheta de actualitate; grafic zilnic | `price: null` → „Preț indisponibil” (nu `0`). `bars: []` → „Nu există istoric pentru interval”. `active: false` → „Delistat”, buton Adaugă dezactivat | `404`: „Acțiune negăsită”. `503` la preț: păstrează ultimul preț afișat, cu ora lui și mesajul „Actualizare eșuată”. O secțiune eșuată nu ascunde celelalte |
| Butonul Watchlist (5–6) | Buton dezactivat până sosește răspunsul 5; apoi „Se adaugă…” | „În Watchlist ✓” (`201` sau `200`) | Watchlist gol: buton „Adaugă” normal | `409 stock_not_active` / `watchlist_full`: mesaj explicit. `503 change_not_confirmed`: „Nu s-a putut confirma” + Reîncearcă (sigur, operația este idempotentă). Fără afișare anticipată a succesului |

---

## Listă de verificare

- [x] Am enumerat entitățile pentru datele de piață, Watchlist și sincronizare, cu scop, identitate, câmpuri, relații, exemplu și regulă pentru valoarea lipsă.
- [x] Diagrama ER arată cardinalitatea și apartenența datelor; Utilizatorul este identitate externă.
- [x] Am separat câmpurile stocate (snake_case) de cele derivate și API (camelCase); booleenele au nume directe.
- [x] Am păstrat `provider_time` și regula de 15 minute; am definit ordonarea Acțiunilor în tendințe.
- [x] Fiecare acțiune din domeniu are un endpoint, cu parametri, validare, exemple JSON, coduri de stare, o structură unică de erori și reguli de acces.
- [x] Listele au limite, ordonare, filtre și `nextCursor`; am arătat o pagină filtrată și un rezultat gol.
- [x] Am notat politicile de versiune, autentificare, paginare și `429`; apelurile Collector sunt integrări ale serverului.
- [x] OpenAPI este generat din cod și validat.
- [x] Documentul este verificat în Swagger Editor (captura `docs/swagger-verificare.png`).
- [x] Fluxul clientului listează toate endpoint-urile în ordine, cu URL de bază, autentificare, cereri, răspunsuri și stări UI.

---

## Surse

- Lecția 6: Modelarea datelor, proiectarea API-urilor și OpenAPI (materialul cursului); Laboratoarele 2–4.
- [FastAPI: Primii pași](https://fastapi.tiangolo.com/tutorial/first-steps/) și [Specificația OpenAPI 3.1](https://spec.openapis.org/oas/v3.1.1.html).
- [Google AIP-121: Proiectare orientată pe resurse](https://google.aip.dev/121), [AIP-158: Paginare](https://google.aip.dev/158), [AIP-180: Compatibilitate](https://google.aip.dev/180).
- [RFC 9110: Semantica HTTP](https://www.rfc-editor.org/rfc/rfc9110.html) și [RFC 6585, secțiunea 4: 429](https://www.rfc-editor.org/rfc/rfc6585.html#section-4).
- [OWASP: Autorizare defectuoasă la nivel de obiect](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/).
