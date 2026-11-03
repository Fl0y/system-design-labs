# Laboratorul 4 — Scalează traseul de citire al Dashboard-ului

**Produs:** Personal Investment Dashboard  
**Scop:** scalarea serviciului Dashboard și a Market Data Store, alegerea modului în care cererile ajung la instanțele pregătite și proiectarea a două cazuri de cache public cu memorie locală (L1) și Redis (L2).

Laboratorul păstrează cerințele de calitate din Laboratorul 2 și limita sistemului din Laboratorul 3. Schimbările deciziilor anterioare sunt enumerate explicit în secțiunea 0.

---

## 0. Punctul de pornire

### 0.1. Cerințe păstrate din Laboratorul 2

| Cerință | Valoare păstrată |
|---|---|
| Latență | p95 ≤ 2 s pentru citiri; p50 ≤ 500 ms pentru Stock price |
| Disponibilitate | 99% în orele de tranzacționare, 98% în restul timpului (opțiunea 1.2.1 din Lab 2) |
| Prospețime Stock price | Vechime ≤ 15 minute față de momentul furnizorului: în limita acceptată; peste 15 minute: afișat explicit ca **întârziat** |
| Preț lipsă | Rezultat **indisponibil**, niciodată `0` sau o valoare inventată |
| Watchlist | Privat; **read-your-writes** pentru același Utilizator |

### 0.2. Informații date în acest laborator

- La 3.000 de Utilizatori: **600 RPS** pentru citirile Stock price (aceeași valoare ca în Lab 2, secțiunea 2.3).
- Marja de capacitate pentru acest laborator: **20%**.
- O instanță Dashboard: **250 RPS** Stock price în siguranță, cu respectarea țintei de latență, la setările de resurse din exemplul HPA al Lecției 5 (`requests: cpu 500m, memory 512Mi`; `limits: cpu 1, memory 1Gi`).
- Un nod Market Data Store: **400 RPS** citiri publice; fiecare replică de citire: **400 RPS**. Liderul de scriere nu este inclus în capacitatea pentru citirile publice obișnuite.
- Nu presupunem nicio rată de găsire în cache la dimensionare.

### 0.3. Ce se schimbă față de Laboratorul 3

| Decizie în Lab 3 | Decizie în Lab 4 | Motiv |
|---|---|---|
| Un singur proces Dashboard Application, cu Sync Scheduler și Market Data Collector interne | **Market Data Collector devine un container separat, cu o singură instanță activă.** Instanțele Dashboard servesc numai cererile Utilizatorilor | Lab 3 preciza că mai multe instanțe ar avea nevoie de coordonare comună pentru sincronizare. Separarea evită sincronizări duplicate și protejează resursele citirilor |
| Un singur Dashboard Store pentru toate datele | **Market Data Store** (un lider de scriere și replici de citire) pentru datele de piață și **User Data Store** pentru conturi, sesiuni și Watchlist | Datele de piață au multe citiri publice care tolerează o mică întârziere a replicilor. Watchlist-ul cere read-your-writes și nu poate fi citit dintr-o replică ce rămâne în urmă |
| Fără cache | **L1 în memoria fiecărei instanțe + Redis comun (L2)**, numai pentru Stock price și Overview | Stock price produce aproximativ 75,8% din traficul stabil. Overview are vârful de la deschiderea pieței. Ambele sunt publice |
| Watchlist citit din stocarea autoritativă | **Neschimbat**: Watchlist-ul nu intră în niciun cache și se citește numai din User Data Store | Datele private nu se pun într-un cache comun, iar regula read-your-writes rămâne |

Componentele din Lab 3 (Dashboard Interface, Identity Service, Market Data Reader, Watchlist Service) rămân în fiecare instanță Dashboard Application. Sync Scheduler și Market Data Collector se mută împreună în noul container Market Data Collector, cu aceleași reguli de sincronizare, validare și scriere atomică.

---

## 1. Scalează serviciul și rutează cererile

### 1.1. Numărul de instanțe Dashboard

**Ținta cu marja inclusă:**

```text
țintă Stock price = 600 RPS × 1,20 = 720 RPS
```

**Instanțe necesare la încărcare normală:**

```text
720 RPS / 250 RPS per instanță = 2,88  ->  3 instanțe
```

**Verificarea după oprirea unei instanțe:**

```text
3 instanțe, se oprește una:  (3 − 1) × 250 = 500 RPS  < 720 RPS   (insuficient)
4 instanțe, se oprește una:  (4 − 1) × 250 = 750 RPS  ≥ 720 RPS   (suficient)
```

> **Rezultat: minimum 4 instanțe Dashboard pregătite.** După pierderea uneia, cele 3 rămase oferă 750 RPS, adică 30 RPS peste țintă.

```mermaid
flowchart LR
    target["Țintă: 600 × 1,20 = 720 RPS"] --> three["3 pregătite × 250 = 750 RPS"]
    three --> lossThree["Se oprește una: 2 × 250 = 500 RPS, insuficient"]
    lossThree --> four["Pornim cu 4 instanțe pregătite"]
    four --> lossFour["Se oprește una: 3 × 250 = 750 RPS"]
    lossFour --> ok["750 RPS ≥ 720 RPS, ținta este păstrată"]
```

Numărul de 4 provine din testul de încărcare în RPS, nu din ținta CPU. În Kubernetes îl fixăm ca prag inferior: `minReplicas: 4` în HPA, cu aceleași setări de resurse ca în testul de 250 RPS. HPA poate adăuga Pod-uri când crește utilizarea CPU, dar un Pod nou adaugă capacitate numai după ce devine pregătit.

**Observație despre celelalte citiri.** Calculul de mai sus acoperă traseul Stock price, așa cum cere laboratorul. Lab 2 estimează pentru același nivel un subtotal de 936 RPS pentru toate citirile la deschiderea pieței. Dacă celelalte citiri ar avea un cost similar, ar rezulta:

```text
936 × 1,20 = 1.123,2 -> 1.124 RPS
⌈1.124 / 250⌉ = 5 instanțe la încărcare normală, 6 cu pierderea unei instanțe
```

Nu știm însă dacă Overview, Filter, Search și History costă la fel ca Stock price. Prin urmare, 4 este minimul pentru traseul analizat. Numărul final pentru întregul amestec de trafic se stabilește printr-un test de încărcare cu mixul din Lab 2. Până la acel test, HPA are `maxReplicas` suficient de mare (de exemplu 10) pentru a nu bloca scalarea.

### 1.2. Distribuirea traficului: L7 cu round robin

**Alegere:** un distribuitor de trafic la **nivelul 7 (HTTP)**, care termină HTTPS și selectează instanța prin **round robin**, numai dintre instanțele care trec verificarea **readiness**.

**De ce L7.** Cererile Dashboard sunt HTTPS din browser. Distribuitorul L7 vede fiecare cerere HTTP, nu doar conexiunea TCP, deci poate alege o instanță pentru fiecare cerere, chiar dacă browserul păstrează conexiunea deschisă. Poate rula verificări HTTP de readiness (de exemplu `/ready`) și poate scoate din rutare o instanță care pornește sau nu mai răspunde corect. La L4, mai multe cereri pe aceeași conexiune ar ajunge la aceeași instanță.

**De ce round robin.** Condițiile laboratorului precizează că cererile Stock price au costuri similare de procesare. În acest caz, distribuirea pe rând trimite aproximativ aceeași muncă fiecărei instanțe, fără ca distribuitorul să urmărească încărcarea.

- *Cele mai puține conexiuni* nu aduc un avantaj clar: cererile sunt scurte și similare, iar numărul de conexiuni este doar un indicator indirect al încărcării.
- *Hash după IP-ul clientului* nu este necesar, deoarece instanțele nu păstrează stare necesară între cereri. În plus, ar concentra pe o singură instanță Utilizatorii din spatele aceluiași IP public (birou, NAT, proxy).

**Limita principală.** Round robin numără cereri, nu muncă. Dacă o instanță devine mai lentă (o pauză a colectorului de memorie, un nod mai încărcat) sau dacă cererile mai scumpe (History, Filter) ajung inegal, acea instanță primește în continuare aceeași cotă și își poate depăși ținta p95. Readiness o scoate din rutare doar dacă nu funcționează deloc, nu și când este doar lentă. Pentru a detecta problema, măsurăm latența p95 per instanță. Dacă mixul real are costuri inegale, trecem la cele mai puține cereri active.

Distribuitorul de trafic are nevoie și el de disponibilitate: în producție rulează ca serviciu gestionat sau în cel puțin două instanțe. Aceasta nu schimbă calculul de mai sus.

### 1.3. Ce stare trebuie să supraviețuiască pierderii unei instanțe

O cerere independentă trebuie să poată fi servită de oricare instanță pregătită. Nicio stare necesară pentru o cerere ulterioară nu există doar în memoria unei singure instanțe.

| Stare | Unde se păstrează | Dacă instanța se oprește |
|---|---|---|
| Conturi și sesiuni | User Data Store (durabil) | Altă instanță validează următoarea cerere; Utilizatorul nu este delogat |
| Watchlist-uri și proprietarul lor | User Data Store (durabil) | Modificările confirmate rămân; următoarea citire le arată (read-your-writes) |
| Date de piață acceptate: referință, latest price, history, daily summary | Market Data Store (durabil) | Neafectate; Dashboard le citește din replici |
| Progresul sincronizării | Market Data Store (durabil), scris de Market Data Collector | Neafectat, deoarece colectorul nu rulează în instanțele Dashboard |
| Credențialele furnizorului | Configurația protejată a containerului Market Data Collector | Neafectate; instanțele Dashboard nu le au deloc |

**Ce poate rămâne în memoria unei instanțe** (pierderea lui nu schimbă un rezultat confirmat):

| Stare temporară | Efectul pierderii |
|---|---|
| Intrările L1 pentru Stock price și Overview | Următoarea cerere verifică Redis, apoi sursa |
| Parametrii și identitatea verificată pentru cererea în curs | Cererea în curs poate eșua; o nouă încercare reface verificările |
| Conexiunile deschise către Redis, replici și User Data Store | Se refac la pornirea unei instanțe noi |
| Contoarele locale de limitare a accesului la sursă | Se reinițializează; bugetul total se recalculează pentru instanțele pregătite |

O modificare de Watchlist întreruptă de oprirea instanței poate avea un rezultat necunoscut pentru Utilizator. Ca în Lab 3, operațiile de adăugare și eliminare sunt idempotente, deci repetarea lor pe altă instanță este sigură.

---

## 2. Scalează Market Data Store

### 2.1. Numărul de replici de citire

Toate citirile publice Stock price care nu găsesc valoarea în cache ajung la replici. Fiindcă nu presupunem nicio rată de găsire, dimensionăm pentru **toate cele 720 RPS**:

```text
720 RPS / 400 RPS per replică = 1,8  ->  2 replici de citire (minim)
```

Liderul de scriere nu se adună la această capacitate. El primește scrierile colectorului, citirea progresului și citirile care au nevoie de cea mai recentă valoare a sa.

**Verificarea după pierderea unei replici:**

```text
2 replici, se oprește una:  (2 − 1) × 400 = 400 RPS  < 720 RPS   (insuficient)
3 replici, se oprește una:  (3 − 1) × 400 = 800 RPS  ≥ 720 RPS   (suficient)
```

> **Rezultat: minimum 2 replici de citire; recomandăm 3.**

**Justificarea recomandării.** Laboratorul cere explicit păstrarea țintei doar după oprirea unei instanțe Dashboard. Cu 2 replici, ținta este respectată cât timp ambele funcționează. Cu toate acestea, Market Data Store este pe traseul fiecărei citiri de preț care nu găsește valoarea în cache. Dacă una din cele 2 replici se oprește **și** cache-ul este gol (de exemplu Redis tocmai a repornit înainte de deschiderea pieței), capacitatea scade la 400 RPS, iar aproximativ 44% din cererile Stock price ar primi „temporar indisponibil”. O a treia replică aplică aceeași regulă N+1 folosită la instanțele Dashboard și păstrează ținta de 720 RPS în ambele defectări, fără să ne bazăm pe cache. Costul este un nod de date în plus, care trebuie operat și monitorizat. Este justificat deoarece orele de tranzacționare au ținta de disponibilitate mai mare (99%). Ca în Lecția 5, în schimb, **o replică nu adaugă capacitate de scriere** și nu înlocuiește copiile de siguranță.

### 2.2. Replicarea și consistența

- Replicarea este **cu un singur lider și asincronă**. Market Data Collector scrie loturile acceptate și progresul atomic pe lider, iar liderul trimite schimbările către replici.
- O replică poate rămâne în urmă față de lider. Pentru Stock price aceasta este acceptabil, fiindcă vechimea afișată se calculează din `provider_time`, păstrat în înregistrare, nu din momentul citirii. O replică întârziată poate arăta un preț mai vechi, dar cu eticheta corectă (în limita acceptată sau întârziat), deci nu prezintă fals un preț vechi ca actual.
- Întârzierea replicilor se adaugă totuși la vechimea vizibilă. Măsurăm întârzierea fiecărei replici și o scoatem din rutarea citirilor când depășește un prag (ipoteză inițială: 30 s), ca să nu împingă inutil prețurile peste limita de 15 minute.
- Datele private nu trec prin replici: conturile, sesiunile și Watchlist-ul se citesc și se scriu în User Data Store, care servește și citirea imediat următoare unei modificări (read-your-writes).

### 2.3. Container View actualizat

```mermaid
flowchart LR
    U["Utilizator<br/>Acces prin browser"]
    P["Market Data Provider<br/>Sistem extern"]

    subgraph SYS["Personal Investment Dashboard"]
        LB["Traffic Distributor<br/>L7, termină HTTPS, round robin între instanțe pregătite"]

        subgraph APPS["Dashboard Application: 4 instanțe pregătite, fără stare necesară"]
            A1["Dashboard Instance 1<br/>Interfață, acces, citiri, L1"]
            A2["Dashboard Instance 2<br/>Interfață, acces, citiri, L1"]
            A3["Dashboard Instance 3<br/>Interfață, acces, citiri, L1"]
            A4["Dashboard Instance 4<br/>Interfață, acces, citiri, L1"]
        end

        REDIS[("Redis<br/>Cache comun L2: Stock price și Overview")]
        UDS[("User Data Store<br/>Conturi, sesiuni, Watchlist")]
        COL["Market Data Collector<br/>O instanță activă: planifică, preia, validează, salvează"]

        subgraph MDS["Market Data Store: o bază de date logică"]
            LEAD[("Write Leader<br/>Date acceptate și progresul sincronizării")]
            subgraph REPL["Replici de citire"]
                R1[("Read Replica 1")]
                R2[("Read Replica 2")]
                R3[("Read Replica 3<br/>recomandată pentru N+1")]
            end
        end
    end

    U -->|"Trimite cereri HTTPS"| LB
    LB -->|"Selectează o instanță pregătită"| APPS
    APPS -->|"Returnează interfața și rezultatele"| U
    APPS -->|"Citește și completează intrări publice"| REDIS
    APPS -->|"Citește date publice la lipsa din cache, cu buget limitat"| REPL
    APPS -->|"Verifică sesiunea, citește și modifică Watchlist"| UDS
    COL -->|"Citește progresul, salvează atomic loturi și progres"| LEAD
    LEAD -->|"Replică asincron schimbările"| REPL
    COL -->|"Solicită loturi cu credențiale server"| P
    P -->|"Returnează date sau erori"| COL
```

| Container | Responsabilitate | Limită importantă |
|---|---|---|
| Traffic Distributor | Termină HTTPS, verifică readiness, trimite fiecare cerere unei instanțe pregătite | Nu adaugă capacitate de procesare; are nevoie de propria redundanță |
| Dashboard Application (×4) | Interfață, verificarea identității, citirile publice, Watchlist-ul, L1 | Nu păstrează stare necesară între cereri; nu contactează furnizorul |
| Redis | Copii temporare comune pentru Stock price și Overview | Poate fi gol sau indisponibil oricând; nu este sursa datelor |
| User Data Store | Sursa autoritativă pentru conturi, sesiuni și Watchlist | Nu are replici de citire pentru datele private, ca să păstreze read-your-writes |
| Market Data Collector | Sincronizarea în fundal din Lab 3: planificare, cerere, validare, scriere atomică | O singură instanță activă; dacă se oprește, citirile continuă cu datele acceptate, care îmbătrânesc |
| Market Data Store: Write Leader | Scrierile datelor acceptate și ale progresului; citirile care cer ultima valoare | Exclus din capacitatea pentru citirile publice |
| Market Data Store: replici | Citirile publice: Stock price, Overview, Filter, Search, History | Pot rămâne în urmă; nu acceptă scrieri |

**Punct deschis de măsurat.** Fiecare cerere protejată verifică sesiunea în User Data Store. La deschiderea pieței, la 3.000 de Utilizatori, aceasta înseamnă până la aproximativ 1.030 de verificări pe secundă. Capacitatea User Data Store nu este dată în laborator, deci trebuie inclusă în testul de încărcare, separat de Market Data Store.

---

## 3. Cache pentru două citiri publice

Ambele cazuri folosesc același traseu **cache-aside**: L1 → Redis → replica Market Data Store. După o citire reușită din sursă, valoarea se scrie în Redis și în L1-ul instanței care a făcut cererea. Niciun caz nu stochează date despre Utilizator.

### 3.1. Cazul 1: prețul unui Stock

**Munca repetată eliminată.** La 3.000 de Utilizatori, 600 de cereri Stock price pe secundă se distribuie peste aproximativ 5.700 de Stocks, iar Stocks populare sunt cerute de mulți Utilizatori în aceeași secundă. Fără cache, fiecare cerere este o interogare separată pe o replică pentru aceeași înregistrare `latest price`, deși aceasta se schimbă doar când colectorul salvează un lot nou (în ipoteza din Lab 3, verificare o dată pe minut). Cache-ul transformă citirile repetate ale aceluiași simbol într-o singură citire din sursă pentru fiecare interval de valabilitate.

**Contractul cache-ului:**

| Decizie | Stock price |
|---|---|
| **Cheie și valoare** | Cheie: `stock-price:v1:{SYMBOL}`, de exemplu `stock-price:v1:AAPL`. Singura intrare care schimbă rezultatul este simbolul; piața (SUA) și moneda (USD) sunt fixe în prima versiune. Valoare JSON: `symbol`, `price`, `change`, `currency`, `provider_time`, `cached_at`. **Exclus:** orice identificator de Utilizator, sesiune sau Watchlist. **Nu stocăm eticheta „în limită / întârziat”**, fiindcă ea se schimbă odată cu timpul; o calculăm la fiecare răspuns din `provider_time` |
| **Sursă** | Tabelul `latest price` din Market Data Store, citit dintr-o replică. Poate reconstrui oricând un cache gol |
| **Durată de viață L1** | **1 s.** Un Utilizator cere prețul o dată pe secundă, deci 1 s comprimă cererile simultane pentru același simbol pe o instanță, fără să adauge o întârziere vizibilă |
| **Actualitate** | **TTL simplu.** Valoarea este folosită numai dacă `acum − cached_at ≤ 10 s`; Redis o elimină cu `EX 10`. Nu servim copii mai vechi: întârzierea furnizorului este deja de aproximativ 15 minute, iar un cache vechi ar împinge mai multe prețuri peste limita de 15 minute. Întârzierea suplimentară maximă introdusă de cache: 10 s (Redis) + 1 s (L1). Limitele: **actual** dacă `cached_at` are cel mult 10 s; **învechit**: nu este permis; **expirat**: după 10 s, cheia se citește din nou din sursă |
| **Rezultat la defectare** | **L1 pierdut** (repornire): Redis, apoi sursa; Utilizatorul nu observă. **Redis gol:** citire din replică, în limita bugetului de acces de rezervă. **Redis indisponibil:** timeout scurt (50 ms), apoi citire din replică în limita bugetului; dacă bugetul este epuizat: „Preț temporar indisponibil, reîncearcă”. **Replica indisponibilă, fără copie validă în cache:** „Preț temporar indisponibil”. **Preț lipsă în sursă:** „Preț indisponibil”, niciodată `0`. Orice preț afișat are ora furnizorului și eticheta calculată din aceasta |

Pentru a evita ca mai multe cereri simultane din aceeași instanță să citească sursa pentru aceeași cheie expirată, fiecare instanță permite **o singură citire din sursă activă pentru o cheie**; celelalte cereri o așteaptă (deduplicare locală). În cel mai rău caz, o cheie expirată produce 4 citiri, câte una pe instanță.

**Secvența citirii Stock price din cache:**

```mermaid
sequenceDiagram
    actor U as Utilizator
    participant R as Market Data Reader
    participant L1 as L1 Cache
    participant RD as Redis
    participant DB as Read Replica

    U->>R: Solicită prețul pentru AAPL, identitate deja verificată
    R->>L1: Caută stock-price:v1:AAPL
    alt Găsit în L1 și cached_at are cel mult 1 s
        L1-->>R: Preț, provider_time, cached_at
    else Lipsă din L1
        L1-->>R: Nicio valoare utilizabilă
        R->>RD: GET stock-price:v1:AAPL, timeout 50 ms
        alt Găsit în Redis
            RD-->>R: JSON cu preț, provider_time, cached_at
            R->>L1: Salvează copia pentru 1 s
        else Lipsă din Redis sau Redis indisponibil
            RD-->>R: Nicio valoare sau eroare
            R->>R: Verifică bugetul de acces la sursă
            alt Buget disponibil
                R->>DB: Citește latest price pentru AAPL
                alt Sursa returnează prețul
                    DB-->>R: Preț și provider_time
                    R->>RD: SET stock-price:v1:AAPL JSON EX 10
                    R->>L1: Salvează copia pentru 1 s
                else Preț lipsă în sursă
                    DB-->>R: Nicio înregistrare de preț
                    R-->>U: Preț indisponibil, fără valoare zero
                else Sursa este indisponibilă sau depășește termenul
                    DB--xR: Eroare sau timeout
                    R-->>U: Preț temporar indisponibil
                end
            else Buget epuizat
                R-->>U: Preț temporar indisponibil, reîncearcă
            end
        end
    end
    R->>R: Calculează vechimea din provider_time
    alt Vechime de cel mult 15 minute
        R-->>U: Preț, ora furnizorului, în limita acceptată
    else Vechime peste 15 minute
        R-->>U: Ultimul preț acceptat, ora furnizorului, întârziat
    end
```

**Ipoteze pentru secvență:** identitatea și formatul simbolului au fost verificate înainte (ca în Lab 3, secvența B). Ramurile care returnează „indisponibil” încheie cererea; ultimul bloc `alt` se aplică doar când există un preț obținut din L1, Redis sau sursă. Un rezultat „indisponibil” nu se scrie în cache. Citirea nu face nicio cerere către Market Data Provider.

### 3.2. Cazul 2: Overview

În prima versiune, **Overview** este rezumatul public al pieței acceptate: Stocks reprezentative pentru fiecare bursă, cu ultimul preț, variația procentuală și ora furnizorului. Blocul Watchlist afișat pe aceeași pagină este o cerere **separată** către Watchlist Service și nu intră în acest cache.

**Munca repetată eliminată.** Overview combină date de referință, latest price și daily summary pentru mai multe Stocks. Este una dintre cele mai costisitoare citiri, iar rezultatul este **identic pentru toți Utilizatorii**. La deschiderea pieței, Lab 2 estimează 70 RPS stabil plus 90 RPS suplimentar la 3.000 de Utilizatori, adică 160 de construcții identice pe secundă ale aceluiași rezumat. Cache-ul reduce munca la o construcție pentru fiecare bursă și fiecare interval de actualitate.

**Contractul cache-ului:**

| Decizie | Overview |
|---|---|
| **Cheie și valoare** | Cheie: `overview:v1:{EXCHANGE}`, cu `EXCHANGE` ∈ {`ALL`, `NASDAQ`, `NYSE`}: **3 chei**. Bursa este singura intrare care schimbă rezultatul; lista de Stocks reprezentative este fixă pentru o versiune. Valoare JSON: `exchange`, `items` (pentru fiecare: `symbol`, `price`, `change_pct`, `provider_time`), `oldest_provider_time`, `source_read_at`, `cached_at`. **Exclus:** Watchlist, identitate, preferințe ale Utilizatorului |
| **Sursă** | Datele de referință, `latest price` și `daily summary` din Market Data Store, citite dintr-o replică |
| **Durată de viață L1** | **5 s.** Overview se reîmprospătează la 30 s (sau la 10 s la deschidere), deci 5 s elimină aproape toate cererile către Redis fără a depăși intervalul de actualitate |
| **Actualitate** | **Stale-while-revalidate.** **Actual:** `acum − cached_at ≤ 30 s`, se returnează normal. **Învechit permis:** între 30 s și 120 s, se returnează imediat cu starea vizibilă „se actualizează” și vechimea copiei, iar o actualizare pornește în fundal. **Expirat:** peste 120 s, copia nu se mai folosește; Redis o elimină cu `EX 120`. O actualizare eșuată nu prelungește limita de 120 s. Fiecare element își păstrează eticheta „întârziat” calculată din propriul `provider_time` |
| **Rezultat la defectare** | **L1 pierdut:** Redis, apoi sursa. **Redis gol sau indisponibil:** construcție din replică, în limita bugetului de acces de rezervă. **Sursa indisponibilă, copie de cel mult 120 s:** copia, cu „se actualizează” și vechimea ei. **Sursa indisponibilă, fără copie utilizabilă:** „Overview temporar indisponibil”; pagina afișează în continuare Watchlist-ul, dacă cererea sa reușește |

Actualizarea în fundal pornește cel mult o dată pe cheie și pe instanță (deduplicare locală), cu termen de 1 s. Cu doar 3 chei, cel mult 12 construcții simultane pot ajunge la replici.

**Secvența citirii Overview din cache:**

```mermaid
sequenceDiagram
    actor U as Utilizator
    participant R as Market Data Reader
    participant L1 as L1 Cache
    participant RD as Redis
    participant DB as Read Replica

    U->>R: Solicită Overview pentru ALL, identitate deja verificată
    R->>L1: Caută overview:v1:ALL
    alt Găsit în L1, copia are cel mult 5 s și cel mult 30 s de la cached_at
        L1-->>R: Overview actual
        R-->>U: Overview actual
    else Lipsă din L1
        L1-->>R: Nicio valoare utilizabilă
        R->>RD: GET overview:v1:ALL, timeout 50 ms
        alt Găsit în Redis, cached_at are cel mult 30 s
            RD-->>R: Overview actual
            R->>L1: Salvează copia pentru 5 s
            R-->>U: Overview actual
        else Găsit în Redis, cached_at între 30 s și 120 s
            RD-->>R: Overview învechit permis
            R-->>U: Overview cu vechimea copiei și starea se actualizează
            R->>DB: Actualizare în fundal, termen 1 s
            alt Actualizarea reușește
                DB-->>R: Date acceptate pentru Overview
                R->>RD: SET overview:v1:ALL JSON nou EX 120
                R->>L1: Salvează copia nouă pentru 5 s
            else Actualizarea eșuează
                DB--xR: Eroare sau timeout
                Note over R,RD: Copia veche rămâne doar până la 120 s de la cached_at
            end
        else Lipsă din Redis, expirat sau Redis indisponibil
            RD-->>R: Nicio valoare utilizabilă sau eroare
            alt Buget de acces la sursă disponibil
                R->>DB: Citește datele pentru Overview
                alt Sursa răspunde
                    DB-->>R: Date acceptate pentru Overview
                    R->>RD: SET overview:v1:ALL JSON EX 120
                    R->>L1: Salvează copia pentru 5 s
                    R-->>U: Overview actual
                else Sursa este indisponibilă
                    DB--xR: Eroare sau timeout
                    R-->>U: Overview temporar indisponibil
                end
            else Buget epuizat
                R-->>U: Overview temporar indisponibil, reîncearcă
            end
        end
    end
```

**Ipoteze pentru secvență:** L1 respectă și el limitele de actualitate față de `cached_at`, deci o copie locală nu poate prelungi vechimea permisă. Dacă Redis returnează o copie învechită permisă, dar actualizarea din fundal a fost deja pornită de o altă cerere pe aceeași instanță, cererea nouă nu mai pornește alta. Utilizatorul primește răspunsul înainte ca actualizarea să se încheie.

---

## 4. Încărcarea în avans și accesul de rezervă la sursă

### 4.1. Bugetul sigur de acces de rezervă

Replicile sunt dimensionate să servească **întreaga** țintă fără cache. Accesul de rezervă este totuși limitat explicit, ca un cache gol sau o replică defectă să nu suprasolicite replicile rămase:

```text
buget sigur total = replici sănătoase × 400 RPS × 0,90

2 replici: 2 × 400 × 0,90 = 720 RPS
3 replici: 3 × 400 × 0,90 = 1.080 RPS

buget per instanță Dashboard = buget total / instanțe pregătite
  exemplu cu 3 replici și 4 instanțe: 1.080 / 4 = 270 RPS per instanță
```

Rezerva de 10% din capacitatea replicilor protejează latența, Filter, Search, History și actualizările Overview în timpul unui vârf. Bugetul se recalculează când se schimbă numărul de replici sănătoase sau de instanțe pregătite. Când o instanță își epuizează bugetul, cererile care ar avea nevoie de sursă primesc imediat rezultatul explicit de mai jos, fără să aștepte în coadă până la limita de 2 s.

### 4.2. Ce încărcăm în avans

Încărcarea în avans scrie numai în **Redis**. L1 se completează natural la primele cereri.

| Set de chei | Număr maxim | Motivul limitei |
|---|---:|---|
| `overview:v1:ALL`, `overview:v1:NASDAQ`, `overview:v1:NYSE` | 3 | Toate cheile Overview; cerute de toți Utilizatorii la deschidere |
| `stock-price:v1:{SYMBOL}` pentru simbolurile din cel puțin un Watchlist, plus cele mai citite simboluri din ziua precedentă | **1.000** | Acoperă cererile probabile la deschidere fără să citim toate cele aproximativ 5.700 de Stocks |

**Când:**

- **Înainte de deschiderea pieței.** Între 09:29:00 și 09:31:00 ET, un job de încălzire rescrie cele 1.000 de prețuri la fiecare 5 s, deoarece TTL-ul lor este de 10 s. Overview se scrie o dată la 09:29:00 ET (TTL 120 s). Citirea se face în loturi de câte 100 de simboluri: 10 interogări la fiecare 5 s, adică 2 interogări pe secundă, mult sub capacitatea replicilor. După 09:31 ET, cheile sunt menținute de traseul normal cache-aside.
- **După recuperare.** Când Redis repornește gol sau după o defectare a replicilor, jobul rulează o singură trecere pentru aceleași 1.003 chei, apoi se oprește.

Jobul folosește același buget de acces la sursă și se oprește imediat dacă replicile depășesc ținta de latență. Încărcarea în avans reduce presiunea la deschidere, dar dimensionarea din secțiunile 1 și 2 nu depinde de ea.

### 4.3. Ce vede Utilizatorul când lucrurile nu merg

| Situație | Rezultat vizibil |
|---|---|
| **Încărcarea în avans este incompletă** (de exemplu doar 600 din 1.000 de prețuri) | Nicio diferență de conținut: o cheie lipsă urmează traseul normal (Redis lipsă → replică → completare). Utilizatorul poate observa doar o latență puțin mai mare la prima cerere |
| **Overview lipsă la deschidere** | Construit din replică la prima cerere; dacă sursa nu răspunde: „Overview temporar indisponibil” |
| **Capacitatea sigură de rezervă este epuizată**, Stock price | „Preț temporar indisponibil, reîncearcă în câteva secunde”, cu ora ultimei încercări. **Niciodată** `0`, un preț inventat sau un preț vechi prezentat ca actual |
| **Capacitatea sigură de rezervă este epuizată**, Overview | O copie de cel mult 120 s cu „se actualizează”; altfel „Overview temporar indisponibil” |
| **Watchlist în aceeași situație** | Neafectat de cache: lista se citește din User Data Store. Prețurile din listă urmează regulile Stock price; un preț indisponibil apare marcat ca atare lângă simbol |

Pe partea de server, răspunsul de supraîncărcare folosește un cod de eroare temporară (de exemplu HTTP 503 cu `Retry-After: 2`), ca interfața să nu reîncerce imediat și să nu amplifice încărcarea.

---

## 5. Traseul cache-ului Redis prin comenzi

### 5.1. Alegerea persistenței Redis

**Redis rulează fără persistență pe disc** (`save ""`, `appendonly no`).

- Cache-ul conține numai copii reconstruibile din Market Data Store; nu este sursa niciunei date.
- Replicile sunt dimensionate să servească întreaga țintă de 720 RPS fără cache, iar accesul de rezervă este limitat (secțiunea 4.1).
- Datele expiră oricum în 10 s (Stock price) sau 120 s (Overview). Un instantaneu RDB sau un jurnal AOF ar restaura după repornire copii care ar fi, în cea mai mare parte, deja expirate.

**După o repornire**, Redis pornește gol. Toate cererile găsesc cheile lipsă și citesc replicile în limita bugetului. Jobul de recuperare reîncarcă cele 1.003 chei, iar celelalte se completează prin traseul normal. Activarea RDB sau AOF nu ar face mai noi datele de piață: actualitatea depinde de `provider_time` din Market Data Store.

Redis are o limită de memorie cu politica `allkeys-lru`. Estimare: aproximativ 5.700 × 250 B ≈ 1,4 MB pentru toate prețurile, plus câțiva KB pentru Overview, deci evacuarea înainte de TTL este puțin probabilă.

### 5.2. Transcrierea pentru Stock price

Cheie: `stock-price:v1:AAPL`. Valoare JSON de exemplu (prețuri fictive):

```json
{
  "symbol": "AAPL",
  "price": 227.48,
  "change": 1.32,
  "currency": "USD",
  "provider_time": "2026-10-27T13:46:00Z",
  "cached_at": "2026-10-27T14:00:05Z"
}
```

`provider_time` (13:46:00Z, adică 09:46 ET) este momentul observației furnizorului. `cached_at` (14:00:05Z) este momentul în care Dashboard a copiat valoarea din Market Data Store în cache. La momentul copierii, prețul avea deja o vechime de **14 min 5 s**.

```text
$ redis-cli PING
PONG
$ redis-cli
127.0.0.1:6379> PING
PONG
127.0.0.1:6379> CONFIG SET save ""
OK
127.0.0.1:6379> CONFIG SET appendonly no
OK
127.0.0.1:6379> CONFIG GET save
1) "save"
2) ""
127.0.0.1:6379> CONFIG GET appendonly
1) "appendonly"
2) "no"
127.0.0.1:6379> GET stock-price:v1:AAPL
(nil)
127.0.0.1:6379> SET stock-price:v1:AAPL '{"symbol":"AAPL","price":227.48,"change":1.32,"currency":"USD","provider_time":"2026-10-27T13:46:00Z","cached_at":"2026-10-27T14:00:05Z"}' EX 10
OK
127.0.0.1:6379> GET stock-price:v1:AAPL
"{\"symbol\":\"AAPL\",\"price\":227.48,\"change\":1.32,\"currency\":\"USD\",\"provider_time\":\"2026-10-27T13:46:00Z\",\"cached_at\":\"2026-10-27T14:00:05Z\"}"
127.0.0.1:6379> TTL stock-price:v1:AAPL
(integer) 2
```

Transcrierea a fost obținută local (macOS, Redis instalat prin Homebrew, server pornit cu `redis-server --save "" --appendonly no`). Valoarea `TTL` de 2 s arată că din cele 10 s mai rămăseseră 2 la momentul verificării; după încă 2 s, `GET` ar fi returnat `(nil)`.

Pașii corespund secvenței din secțiunea 3.1:

1. `GET` returnează `(nil)`: cheia lipsește din Redis.
2. În secvență, Market Data Reader citește prețul din replică. Apoi `SET ... EX 10` completează Redis cu durata de viață din contract.
3. Al doilea `GET` găsește valoarea, iar `TTL` arată secundele rămase până la eliminare.

### 5.3. Transcrierea pentru Overview

Cheie: `overview:v1:ALL`. Valoare JSON de exemplu (prețuri fictive):

```json
{
  "exchange": "ALL",
  "items": [
    { "symbol": "AAPL", "price": 227.48, "change_pct": 0.58, "provider_time": "2026-10-27T13:46:00Z" },
    { "symbol": "MSFT", "price": 512.10, "change_pct": -0.21, "provider_time": "2026-10-27T13:45:30Z" },
    { "symbol": "NVDA", "price": 188.35, "change_pct": 1.94, "provider_time": "2026-10-27T13:46:00Z" }
  ],
  "oldest_provider_time": "2026-10-27T13:45:30Z",
  "source_read_at": "2026-10-27T14:00:04Z",
  "cached_at": "2026-10-27T14:00:05Z"
}
```

Aici există trei momente distincte: `provider_time` pentru fiecare element (observația furnizorului), `source_read_at` (când a fost citită replica) și `cached_at` (când a fost scrisă copia în cache, folosit pentru limitele de 30 s și 120 s).

```text
127.0.0.1:6379> GET overview:v1:ALL
(nil)
127.0.0.1:6379> SET overview:v1:ALL '{"exchange":"ALL","items":[{"symbol":"AAPL","price":227.48,"change_pct":0.58,"provider_time":"2026-10-27T13:46:00Z"},{"symbol":"MSFT","price":512.10,"change_pct":-0.21,"provider_time":"2026-10-27T13:45:30Z"},{"symbol":"NVDA","price":188.35,"change_pct":1.94,"provider_time":"2026-10-27T13:46:00Z"}],"oldest_provider_time":"2026-10-27T13:45:30Z","source_read_at":"2026-10-27T14:00:04Z","cached_at":"2026-10-27T14:00:05Z"}' EX 120
OK
127.0.0.1:6379> GET overview:v1:ALL
"{\"exchange\":\"ALL\",\"items\":[{\"symbol\":\"AAPL\",\"price\":227.48,\"change_pct\":0.58,\"provider_time\":\"2026-10-27T13:46:00Z\"},{\"symbol\":\"MSFT\",\"price\":512.10,\"change_pct\":-0.21,\"provider_time\":\"2026-10-27T13:45:30Z\"},{\"symbol\":\"NVDA\",\"price\":188.35,\"change_pct\":1.94,\"provider_time\":\"2026-10-27T13:46:00Z\"}],\"oldest_provider_time\":\"2026-10-27T13:45:30Z\",\"source_read_at\":\"2026-10-27T14:00:04Z\",\"cached_at\":\"2026-10-27T14:00:05Z\"}"
127.0.0.1:6379> TTL overview:v1:ALL
(integer) 119
```

`EX 120` corespunde limitei maxime pentru copia învechită permisă. Limita de 30 s pentru copia actuală nu este impusă de Redis: Market Data Reader o calculează din `cached_at`.

### 5.4. De ce TTL-ul Redis nu dovedește actualitatea datelor sursă

TTL-ul spune doar **cât timp mai poate rămâne copia în Redis**. Pornește la `SET` și măsoară vârsta copiei, nu vârsta observației de piață din ea:

- În transcrierea Stock price, `TTL` returnează 2 secunde, adică o copie încă validă în cache. Totuși, prețul din ea a fost observat de furnizor la 13:46:00Z. La 14:01:01Z, aceeași valoare trece de limita de 15 minute și trebuie afișată ca **întârziată**, chiar dacă o copie identică tocmai a fost rescrisă în Redis cu `EX 10`.
- Dacă furnizorul retrimite același preț vechi, colectorul nu actualizează `latest price` (Lab 3 acceptă numai observații mai noi), iar cache-ul copiază mereu aceeași valoare veche. Fiecare `SET` resetează TTL-ul la 10 s, dar observația rămâne la fel de veche.
- Dacă Market Data Collector este oprit de o oră, replicile și cache-ul servesc în continuare copii cu TTL valid, în timp ce `provider_time` arată date vechi de peste o oră.

Prin urmare, Dashboard decide eticheta „în limita acceptată” sau „întârziat” **numai din `provider_time`**. `cached_at` și TTL-ul controlează doar cât timp folosim o copie înainte să citim din nou sursa.

---

## 6. Verificarea proiectării

| Cerință sau risc | Acoperire în proiectare | Test necesar |
|---|---|---|
| 720 RPS Stock price după pierderea unei instanțe | 4 instanțe pregătite: 3 × 250 = 750 RPS | Test la 720 RPS cu o instanță oprită în timpul testului; p50 ≤ 500 ms, p95 ≤ 2 s |
| Citiri fără rată de găsire în cache | 2 replici (minim) sau 3 (recomandat) pentru 720 RPS | Test cu Redis oprit și L1 dezactivat la 720 RPS; apoi cu o replică oprită |
| Amestecul complet de citiri din Lab 2 | HPA cu `minReplicas: 4` și spațiu de creștere | Test cu mixul complet la 1.124 RPS (1.030 cu marja Lab 2 sau 936 × 1,20) |
| Date de piață vechi | Etichetă calculată din `provider_time`; cache-ul adaugă cel mult 11 s; replici întârziate scoase din rutare | Colector oprit; furnizor care retrimite aceeași observație; replică cu întârziere peste prag |
| Date private | Watchlist, sesiuni și conturi numai în User Data Store; cheile de cache nu conțin identitate | Inspectarea tuturor cheilor Redis; Utilizatorul A citește lista Utilizatorului B |
| Read-your-writes după pierderea unei instanțe | Modificarea confirmată în User Data Store; citirea următoare pe orice instanță | Modificare pe instanța 1, oprirea ei, citire imediată prin distribuitor |
| Redis gol înainte de deschidere | Fără persistență; încălzire de la 09:29 ET; buget de rezervă | Repornire Redis la 09:28 ET în test; urmărirea latenței replicilor |
| Capacitatea de rezervă epuizată | Răspuns imediat „temporar indisponibil” cu `Retry-After` | Încărcare peste buget; verificarea că nu apare niciun preț `0` sau fals actual |

---

## Listă de verificare

- [x] Calculul meu pentru instanțele Dashboard include marja și pierderea unei instanțe (720 RPS → 4 instanțe).
- [x] Am ales un nivel și o metodă de distribuire a traficului (L7, round robin) și am explicat motivul și o limită.
- [x] Container View actualizat arată distribuitorul de trafic, instanțele serviciului și instanțele bazei de date. Starea necesară se păstrează după pierderea unei instanțe a serviciului.
- [x] Am cel puțin două cazuri de utilizare a cache-ului (Stock price și Overview), cu un contract și o diagramă de secvență pentru fiecare, care arată L1, Redis și sursa durabilă.
- [x] Cheile și valorile mele din cache nu conțin date private ale Utilizatorilor.
- [x] Secvențele mele arată valori găsite în cache, valori lipsă, defectarea sursei și comportamentul stale-while-revalidate ales pentru Overview.
- [x] Încărcarea mea în avans este limitată (1.003 chei), iar încărcarea incompletă sau capacitatea de rezervă epuizată are un rezultat explicit vizibil pentru Utilizator.
- [x] Fiecare transcriere Redis arată o valoare lipsă la `GET`, `SET ... EX`, o valoare găsită la `GET` și `TTL`, cu o valoare JSON și o alegere de persistență.
- [x] Explic de ce TTL-ul Redis nu dovedește actualitatea datelor sursă.
- [x] Diagramele mele Mermaid se randează fără erori (sintaxa celor 4 blocuri validată cu parserul Mermaid 11).

---

## Surse

- Lecția 5: Scalarea orizontală, memoria cache și disponibilitatea (materialul cursului).
- [Redis: Cache-Aside](https://redis.io/docs/latest/develop/use-cases/cache-aside/).
- [Redis: comanda SET](https://redis.io/docs/latest/commands/set/) și [comanda TTL](https://redis.io/docs/latest/commands/ttl/).
- [Redis: persistența](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/).
- [Redis: evacuarea cheilor](https://redis.io/docs/latest/develop/reference/eviction/).
- [Kubernetes: verificări liveness, readiness și startup](https://kubernetes.io/docs/concepts/workloads/pods/probes/).
- [NGINX: distribuirea traficului HTTP](https://nginx.org/en/docs/http/load_balancing.html).
