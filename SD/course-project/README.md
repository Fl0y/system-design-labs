# Raport de lucru individual — Proiectarea unui sistem de generare a orarului semestrial

| | |
|---|---|
| **Sistemul** | Timetable Planner: aplicație care generează automat orarul semestrial al unei facultăți |
| **Model metodologic** | Laboratoarele 1–6 ale cursului |
| **Data** | 30.11.2026 |
| **Stare** | Proiectare teoretică; cifrele sunt ipoteze, nu măsurători |

---

## 1. Două variante de proiect

| Criteriu | Varianta 1 — Orarul semestrial (aleasă) | Varianta 2 — Calendarul examenelor |
|---|---|---|
| Parte interesată și rezultat | Planificatorul facultății: un orar fără conflicte, generat automat | Decanatul: un calendar de examene fără suprapuneri |
| Actori și sisteme externe | Planificator, Profesor, Student; Registrul academic | Planificator, Examinator, Student; Registrul academic |
| Citire importantă | Orarul unei grupe | Calendarul examenelor unei grupe |
| Flux care modifică starea | Generarea și publicarea orarului | Reprogramarea unui examen |
| Date persistente | Profesori, grupe, săli, discipline, orare | Examene, săli, calendare |
| Defectare realistă | Generarea se oprește sau depășește timpul | O sală devine indisponibilă în sesiune |

Alegem varianta 1: are o problemă de calcul interesantă (generarea), iar varianta 2 poate refolosi ulterior aceeași arhitectură.

---

## 2. Definirea produsului

### 2.1. Cercetarea produselor existente

| Produs | Utilizator și obiectiv | Model reutilizabil |
|---|---|---|
| **UniTime** [S1] | Planificatorii unei universități: orarul cursurilor și al examenelor | Generare automată, publicare, modificări ulterioare cu impact minim |
| **FET** [S2] | Planificatorul unei școli sau facultăți | Generare automată din activități și constrângeri; ajustare manuală; export |

**Decizie:** prima versiune include generarea, publicarea și consultarea orarului. Nu include examenele, opționalele individuale și ajustarea zilnică a orarului.

### 2.2. Părți interesate

| Parte interesată | Motivație | Influență | Clasificare |
|---|---|---|---|
| Planificatorul (decanatul) | Ridicată | Ridicată | Actor direct |
| Profesorul | Ridicată | Ridicată | Actor direct |
| Studentul | Ridicată | Scăzută | Actor direct |
| Registrul academic | — | Ridicată | Sistem extern: sursa grupelor, disciplinelor și repartizărilor |
| Furnizorul de identitate | — | Ridicată | Sistem extern: autentificarea |
| Conducerea facultății | Scăzută | Ridicată | Altă parte interesată |

### 2.3. Promisiunea și obiectivele

> **Timetable Planner ajută planificatorul să genereze și să publice un orar semestrial fără conflicte, care respectă disponibilitatea profesorilor și capacitatea sălilor, iar studenții și profesorii să-l consulte într-un singur loc.**

| Obiectiv inclus | Obiectiv exclus |
|---|---|
| Declararea disponibilității profesorilor | Preferințele personale ale profesorilor pentru săli |
| Generarea automată a unei variante de orar | Orarul examenelor |
| Publicarea orarului | Modificările zilnice și cererile ad-hoc de săli |
| Consultarea orarului și exportul în calendar | Sincronizarea bidirecțională cu calendare externe |

### 2.4. Cerințe funcționale

**TP-1 — Disponibilitatea.** Ca profesor, vreau să declar perechile în care pot preda, astfel încât orarul să le respecte.
- Profesorul vede și modifică grila săptămânii; o modificare confirmată apare la următoarea citire.
- După data limită, modificarea este refuzată cu un motiv explicit.

**TP-2 — Generarea.** Ca planificator, vreau să pornesc generarea orarului, astfel încât să nu îl construiesc manual.
- Planificatorul vede starea generării: în așteptare, în lucru, încheiată, eșuată.
- Varianta nu are conflicte; activitățile neplasate sunt listate cu motivul.
- La depășirea timpului alocat, planificatorul primește cea mai bună variantă găsită, marcată ca atare.

**TP-3 — Publicarea.** Ca planificator, vreau să public varianta aleasă, astfel încât toți să vadă același orar.
- După confirmare, toate citirile arată orarul nou; nimeni nu vede un amestec de versiuni.
- Dacă datele de intrare s-au schimbat după generare, publicarea este refuzată, iar orarul anterior rămâne.

**TP-4 — Consultarea.** Ca student, vreau să văd orarul grupei mele, astfel încât să știu unde și când am activități.
- Fiecare activitate arată ziua, perechea, sala, disciplina și profesorul.
- Dacă datele nu pot fi citite, utilizatorul vede „orar temporar indisponibil”, nu un orar gol.

**TP-5 — Exportul.** Ca student sau profesor, vreau să descarc orarul în format calendar (.ics), astfel încât să îl văd în aplicația mea de calendar.
- Fișierul conține aceleași activități ca orarul publicat.

### 2.5. System Context

```mermaid
flowchart LR
    planner["Planificator"]
    teacher["Profesor"]
    student["Student"]
    tp["Timetable Planner<br/>generarea și publicarea orarului semestrial"]
    registry["Registrul academic<br/>sistem extern"]
    idp["Furnizorul de identitate<br/>sistem extern"]

    planner -->|"Importă datele, generează, publică"| tp
    teacher -->|"Declară disponibilitatea, consultă orarul"| tp
    student -->|"Consultă orarul, descarcă .ics"| tp
    registry -->|"Grupe, discipline, repartizări"| tp
    tp -->|"Verifică identitatea utilizatorilor"| idp
```

| Sistem extern | Ce vede utilizatorul la o problemă |
|---|---|
| Registrul academic | Importul invalid este respins cu lista erorilor; datele anterioare rămân |
| Furnizorul de identitate | Fără autentificare validă: acces refuzat sau „autentificare temporar indisponibilă” |

---

## 3. Cerințe de calitate și estimări

### 3.1. Ipoteze

| Nivel | Studenți | Profesori | Săli | Grupe | Activități pe săptămână | Planificatori |
|---|---:|---:|---:|---:|---:|---:|
| Facultate mică | 600 | 50 | 20 | 25 | 300 | 1 |
| Facultate medie | 1.500 | 120 | 40 | 60 | 750 | 2 |
| Facultate mare | 3.000 | 250 | 80 | 120 | 1.500 | 4 |

Alte ipoteze: săptămâna are 5 zile × 7 perechi = 35 de intervale; semestrul are 14 săptămâni; o activitate este compatibilă în medie cu 30% din săli.

### 3.2. Cerințe de calitate

| Calitate | Cerință |
|---|---|
| Latență | Consultarea orarului: p95 ≤ 1 s |
| Durata generării | O variantă disponibilă în cel mult 30 de minute |
| Disponibilitate | 99% în orele de curs, 98% în rest |
| Consistență | Publicare atomică; read-your-writes pentru disponibilitate |
| Corectitudine | 0 conflicte de sală, profesor sau grupă în orarul publicat |

**Bugetul de indisponibilitate** (30 de zile, 22 de zile lucrătoare, 12 ore de curs pe zi):

```text
Ore de curs:  22 × 12 = 264 h; 264 h × 1% = 2,64 h ≈ 2 h 38 min
Restul:       720 − 264 = 456 h; 456 h × 2% = 9,12 h ≈ 9 h 7 min
```

### 3.3. Debitul la vârf

Vârful are loc la publicarea orarului: în primele 10 minute, 70% dintre studenți și 80% dintre profesori deschid orarul, cu câte 3 vizualizări.

```text
RPS = studenți × 0,7 × 3 / 600 + profesori × 0,8 × 3 / 600
```

| Nivel | Subtotal | × 1,2 (marjă) | Țintă |
|---|---:|---:|---:|
| Mică | 2,1 + 0,2 = 2,3 | 2,76 | **3 RPS** |
| Medie | 5,25 + 0,48 = 5,73 | 6,88 | **7 RPS** |
| Mare | 10,5 + 1,0 = 11,5 | 13,8 | **14 RPS** |

### 3.4. Dimensiunea generării

Pentru fiecare activitate, generatorul alege un interval și o sală:

```text
combinații ≈ activități × 35 intervale × săli compatibile
```

| Nivel | Calcul | Combinații |
|---|---|---:|
| Mică | 300 × 35 × 6 | 63.000 |
| Medie | 750 × 35 × 12 | 315.000 |
| Mare | 1.500 × 35 × 24 | 1.260.000 |

### 3.5. Stocarea

| Set de date | Formula | Mică | Medie | Mare |
|---|---|---:|---:|---:|
| Orarul materializat | activități × 14 săptămâni × 300 B | 1,26 MB | 3,15 MB | 6,3 MB |
| Variantele generate | activități × 20 de variante × 100 B | 0,6 MB | 1,5 MB | 3,0 MB |
| **Total pe semestru** | | **≈ 1,9 MB** | **≈ 4,7 MB** | **≈ 9,3 MB** |

### 3.6. Concluzie

Debitul (cel mult 14 RPS) și stocarea (sub 10 MB pe semestru) sunt mici: o singură bază de date este suficientă. **Presiunea de proiectare vine din generare.** Problema este NP-dificilă în general [L1], deci timpul de calcul nu poate fi garantat. Generarea trebuie să ruleze separat de citiri, să aibă o limită de timp și să salveze periodic progresul.

---

## 4. Limita sistemului

### 4.1. Container View

```mermaid
flowchart LR
    users["Planificator, Profesor, Student"]
    idp["Furnizorul de identitate"]
    subgraph SYS["Timetable Planner"]
        app["Web Application<br/>interfața, API-ul, citirile, publicarea"]
        gen["Timetable Generator<br/>proces separat de generare"]
        db[("Timetable Store<br/>date, variante, orarul publicat")]
    end
    users -->|"HTTPS"| app
    app -->|"Verifică tokenul"| idp
    app -->|"Citește și scrie"| db
    gen -->|"Preia generările, salvează progresul și varianta"| db
```

| Container | Responsabilitate | De ce există |
|---|---|---|
| Web Application | Interfața, autentificarea, consultarea, importul, pornirea generării, publicarea | Punctul de intrare al utilizatorilor |
| Timetable Generator | Execută generarea, salvează progresul, verifică varianta finală | Calculul lung nu trebuie să încetinească citirile |
| Timetable Store | Sursa unică pentru toate datele | Volumul permite o singură bază de date |

Aplicația și generatorul comunică doar prin Timetable Store: o generare este o înregistrare pe care generatorul o preia.

### 4.2. Component View: Web Application

```mermaid
flowchart TB
    user["Utilizator"]
    db[("Timetable Store")]
    subgraph APP["Web Application"]
        ui["Interface"]
        auth["Access Control"]
        reader["Timetable Reader"]
        import["Data Import"]
        control["Generation Control"]
        publish["Publisher"]
        ui -->|"Verifică accesul"| auth
        ui -->|"Consultare și .ics"| reader
        ui -->|"Import și disponibilitate"| import
        ui -->|"Pornire și stare"| control
        ui -->|"Publicare"| publish
    end
    user -->|"Cereri HTTPS"| ui
    reader -->|"Citește orarul publicat"| db
    import -->|"Scrie datele validate"| db
    control -->|"Creează generări, citește progresul"| db
    publish -->|"Publicare atomică"| db
```

### 4.3. Secvența: generarea

```mermaid
sequenceDiagram
    actor P as Planificator
    participant A as Web Application
    participant D as Timetable Store
    participant G as Timetable Generator

    P->>A: Pornește generarea
    A->>D: Creează generarea în așteptare
    alt Există deja o generare activă
        A-->>P: Refuz, generarea existentă
    else Creată
        A-->>P: Generare în așteptare
    end
    G->>D: Preia generarea și rezervă execuția
    G->>D: Citește datele de intrare
    loop Până la soluție sau limita de timp
        G->>G: Plasează și îmbunătățește activitățile
        G->>D: Salvează periodic progresul
    end
    G->>G: Verifică varianta
    alt Varianta este validă
        G->>D: Salvează varianta și încheie generarea
    else Varianta are conflicte
        G->>D: Marchează generarea eșuată
    end
    Note over G,D: Dacă generatorul se oprește, alt proces reia din ultimul progres salvat
```

### 4.4. Secvența: publicarea

```mermaid
sequenceDiagram
    actor P as Planificator
    participant A as Web Application
    participant D as Timetable Store

    P->>A: Publică varianta V
    A->>D: Tranzacție: verifică versiunea datelor de intrare
    alt Datele s-au schimbat după generare
        D-->>A: Versiuni diferite
        A-->>P: Refuz, generați din nou
    else Datele sunt aceleași
        A->>D: Înlocuiește orarul publicat cu V, commit
        alt Commit confirmat
            A-->>P: Orar publicat
        else Confirmare pierdută
            A-->>P: Neconfirmat, repetarea este sigură
        end
    end
```

### 4.5. Secvența: consultarea orarului

```mermaid
sequenceDiagram
    actor S as Student
    participant A as Web Application
    participant D as Timetable Store

    S->>A: Cere orarul grupei, cu token
    alt Token invalid
        A-->>S: Autentificare necesară
    else Token valid
        A->>D: Citește orarul publicat
        alt Baza de date nu răspunde
            A-->>S: Orar temporar indisponibil
        else Orarul există
            D-->>A: Activitățile grupei
            A-->>S: Orarul săptămânii
        end
    end
```

---

## 5. Scalarea

| Decizie | Alegere | Motiv |
|---|---|---|
| Instanțe Web Application | 2 | Debitul cere una; a doua păstrează serviciul la oprirea primei |
| Distribuirea traficului | L7, round robin | Instanțele nu păstrează stare, iar cererile au cost apropiat |
| Timetable Generator | 1 activ + 1 de rezervă | O singură generare activă; rezerva preia după o oprire |
| Baza de date | Un server principal + o copie de rezervă | Volumul este mic; copia scurtează recuperarea |
| Cache | Nu | 14 RPS nu justifică o componentă în plus, iar orarul trebuie să apară imediat după publicare |

**Starea care trebuie să supraviețuiască pierderii unei instanțe:** datele de intrare, variantele, progresul generării și orarul publicat sunt în Timetable Store. Sesiunea utilizatorului este în token. O instanță păstrează în memorie doar conexiunile și cererea în curs.

---

## 6. Modelul datelor și API-ul

### 6.1. Diagrama ER

```mermaid
erDiagram
    TEACHER ||--o{ AVAILABILITY : "declares"
    TEACHER ||--o{ ASSIGNMENT : "teaches"
    SUBJECT ||--o{ ASSIGNMENT : "is taught in"
    STUDENT_GROUP ||--o{ ASSIGNMENT : "attends"
    GENERATION ||--o| TIMETABLE_VERSION : "produces"
    TIMETABLE_VERSION ||--o{ LESSON : "contains"
    ASSIGNMENT ||--o{ LESSON : "is placed as"
    ROOM ||--o{ LESSON : "hosts"

    TEACHER {
        text id PK
        text name
    }
    AVAILABILITY {
        text teacher_id PK, FK
        int weekday PK
        int period PK
    }
    SUBJECT {
        text id PK
        text name
    }
    STUDENT_GROUP {
        text id PK
        int students
    }
    ROOM {
        text id PK
        text type
        int capacity
    }
    ASSIGNMENT {
        text id PK
        text teacher_id FK
        text subject_id FK
        text group_id FK
        text room_type
        int per_week
    }
    GENERATION {
        uuid id PK
        text status
        int input_revision
        jsonb progress
    }
    TIMETABLE_VERSION {
        uuid id PK
        uuid generation_id FK
        text status "draft, published"
        int input_revision
    }
    LESSON {
        uuid version_id PK, FK
        text assignment_id PK, FK
        int occurrence PK
        int weekday
        int period
        text room_id FK
    }
```

**Înregistrările de referință:** orarul oficial este singura `TIMETABLE_VERSION` publicată. Progresul unei generări este în `GENERATION`. Datele de intrare au o versiune (`input_revision`), crescută la orice schimbare.

### 6.2. API

| Acțiune | Endpoint | Succes | Erori principale |
|---|---|---|---|
| Import date | `POST /v1/imports` | `201` | `400`, `422` |
| Disponibilitate | `PUT /v1/teachers/me/availability` | `200` | `400`, `409` după data limită |
| Pornire generare | `POST /v1/generations` | `202` | `409` generare activă |
| Starea generării | `GET /v1/generations/{id}` | `200` | `404` |
| Publicare | `POST /v1/versions/{id}/publish` | `200` | `409` date schimbate |
| Orarul unei grupe | `GET /v1/groups/{id}/timetable` | `200` | `401`, `404`, `503` |
| Export calendar | `GET /v1/groups/{id}/calendar.ics` | `200` | `401`, `404` |

Toate erorile au aceeași structură:

```json
{ "error": { "code": "INPUTS_CHANGED", "message": "Datele s-au schimbat după generare." } }
```

---

## 7. Decizii de proiectare

### 7.1. Arhitectura (ADR-1)

| Criteriu | A. O singură aplicație, cu generarea inclusă | B. Aplicație + generator separat |
|---|---|---|
| Latența citirilor în timpul generării | Afectată | Neafectată |
| Oprirea aplicației | Oprește și generarea | Generarea continuă |
| Complexitate | Mică | Medie |

**Decizie: B.** Generarea poate dura zeci de minute și nu trebuie să încetinească consultarea orarului. **Consecință:** un proces în plus de operat și monitorizat.

### 7.2. Metoda de generare (ADR-2)

| Criteriu | A. Solver exact (de exemplu CP-SAT [S3]) | B. Euristică: plasare inițială + căutare locală |
|---|---|---|
| Calitatea | Poate găsi optimul pe instanțe mici | Bună, fără garanție de optim |
| Timp | Greu de anticipat pe instanțe mari | Controlabil prin limita de iterații |
| Explicarea activităților neplasate | Mai dificilă | Directă |

**Decizie: B pentru sistem, A ca reper** pe instanțe mici, ca să măsurăm diferența de calitate. **Consecință:** calitatea euristicii trebuie verificată experimental.

**Algoritmul, pe scurt:** activitățile se ordonează de la cele mai constrânse (săli rare, grupe mari, profesori cu puțină disponibilitate). Fiecare se plasează în intervalul și sala cea mai potrivită fără conflicte. Apoi grupuri de activități se scot și se replasează cât timp rezultatul se îmbunătățește. Varianta finală trece printr-un verificator independent.

---

## 8. Riscuri, întrebări deschise și surse

| Risc | Răspuns |
|---|---|
| Nu există o variantă fără activități neplasate | Lista motivată a neplasatelor; decizia rămâne la planificator |
| Generatorul se oprește | Reluare din ultimul progres salvat |
| Datele se schimbă după generare | Publicarea este refuzată; se generează din nou |
| Profesorii nu își declară disponibilitatea | Avertisment în raportul generării și o dată limită |

**Întrebări deschise:** dimensiunile reale ale facultății; formatul exportului din registrul academic; dacă sălile sunt comune cu alte facultăți; dacă sunt necesare săptămânile pare/impare; cât timp are nevoie generarea pe date reale.

### Surse

- [S1] UniTime. https://www.unitime.org
- [S2] FET — Free Timetabling Software. https://lalescu.ro/liviu/fet/
- [S3] Google OR-Tools, CP-SAT Solver. https://developers.google.com/optimization/cp/cp_solver
- [L1] Carter, M. W., Tovey, C. A. (1992). When is the classroom assignment problem hard? *Operations Research*, 40(1-supplement-1), S28–S39.
- Laboratoarele 1–6 ale cursului, folosite ca model.
