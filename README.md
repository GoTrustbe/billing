# GoTrust Billing

Facturatie, Peppol en boekhouding voor een Belgische onderneming, in één eigen applicatie:
verkoopfacturen (PDF + Peppol UBL), aankoopfacturen met OCR, BTW-aangifte en dubbel boekhouden.

Dit is de broncode van het platform dat wij bij GoTrust zelf gebruiken. We delen ze omdat
er veel vraag naar kwam.

> **Dit is referentiecode, geen dienst en geen product.**
> Wij bieden dit niet gehost aan, geven geen support en nemen geen verantwoordelijkheid voor
> wat je ermee boekt of aangeeft. De code is geschreven voor onze eigen situatie (Belgische BV,
> BTW-plichtig, kwartaalaangifte). Boekhouding en BTW blijven jouw verantwoordelijkheid:
> laat je cijfers nakijken door een boekhouder voor je iets indient.

Alle cijfers, bedrijven en BTW-nummers in de screenshots en in de demo zijn verzonnen.

![Dashboard](docs/screenshots/01-dashboard.png)

## Wat het doet

| Onderdeel | Wat je krijgt |
|---|---|
| **Verkoop** | Klanten, productcodes, facturen en creditnota's met doorlopende nummering per jaar, PDF en Peppol BIS 3.0 UBL-XML per factuur |
| **Peppol** | Verzenden en ontvangen via [Maventa](https://maventa.com) als access point; inkomende facturen komen binnen via een webhook |
| **Aankoop** | Aankoopfacturen manueel, via upload (OCR met Tesseract, optioneel Claude voor de extractie) of via Peppol; leveranciers onthouden hun grootboekrekening en BTW-regime |
| **Diversen** | Diversendagboek voor bankkosten, kasuitgaven, correcties |
| **BTW** | BTW-aangifte per kwartaal met de roosters, Intervat-XML, klantenlisting |
| **Boekhouding** | Dubbel boekhouden: MAR-rekeningstelsel, dagboeken (VK, AK, FIN, DIV), automatische journaalposten, grootboek, proefbalans, balans, boekjaarperiodes afsluiten |
| **API** | Alles is een REST API; andere systemen (webshop, SaaS) maken facturen aan met een eigen API-sleutel |

## Screenshots

| | |
|---|---|
| ![Facturen](docs/screenshots/02-facturen.png) Verkoopfacturen | ![Factuur](docs/screenshots/03-factuur-detail.png) Factuurdetail met PDF en UBL |
| ![Aankopen](docs/screenshots/05-aankopen.png) Aankoopfacturen met BTW-regime | ![BTW](docs/screenshots/07e-btw-roosters.png) BTW-aangifte per kwartaal |
| ![Journaalposten](docs/screenshots/09-journaalposten.png) Journaalposten | ![Grootboek](docs/screenshots/10-grootboek.png) Grootboek per rekening |
| ![Proefbalans](docs/screenshots/11-proefbalans.png) Proefbalans | ![Rekeningstelsel](docs/screenshots/08-rekeningstelsel.png) Rekeningstelsel (MAR) |

Meer schermen staan in [`docs/screenshots/`](docs/screenshots).

## Hoe het in elkaar zit

```
frontend/   React 18 + TypeScript + Vite + Tailwind    (de schermen)
app/        FastAPI + SQLAlchemy                        (de API)
  api/routes/   één bestand per domein: invoices, purchases, accounting, reports, ...
  services/     de logica: nummering, PDF, Peppol UBL, Maventa, OCR, boekingen, rapporten
  db/models.py  het volledige datamodel
  schemas/      request- en responsevormen (Pydantic)
alembic/    databasemigraties (PostgreSQL)
scripts/    seed_demo.py: vult een lege database met een fictieve onderneming
docs/       API-gids en Peppol-notities
```

### De begrippen

- **Issuer**: de onderneming die factureert. Alle gegevens hangen aan één issuer; je kan er meerdere
  naast elkaar hebben (bv. een BV en een eenmanszaak), strikt gescheiden.
- **API client / platform**: een systeem dat namens een issuer facturen mag aanmaken, met een eigen
  API-sleutel en `platform_code`. De webinterface logt in met e-mail, wachtwoord en API-sleutel.
- **Admin-sleutel**: `ADMIN_API_KEY` geeft toegang tot alle issuers, de aankopen, de rapporten en de
  boekhouding. Een gewone API client ziet alleen de eigen verkoopkant.

### Levensloop van een verkoopfactuur

1. `POST /issuers/{id}/invoices` maakt een **DRAFT** met lijnen; totalen en BTW worden berekend.
2. `POST /invoices/{id}/issue` kent het officiële nummer toe (`PREFIX-00001`, doorlopend per jaar,
   creditnota's hebben een eigen reeks), genereert PDF en UBL-XML, en boekt de journaalpost in het
   verkoopdagboek. Vanaf hier is de factuur **ISSUED**: lijnen en bedragen liggen vast.
3. `POST /invoices/{id}/send` verstuurt via Peppol als beide partijen een Peppol-ID hebben, anders
   per e-mail met de PDF als bijlage (**SENT**).
4. `POST /invoices/{id}/mark-paid` zet ze op **PAID**.

Een fout herstel je met een creditnota (`POST /invoices/{id}/credit-note`), nooit door een
uitgegeven factuur te wijzigen.

Kijk in [`app/services/invoicing_service.py`](app/services/invoicing_service.py),
[`sequence_service.py`](app/services/sequence_service.py) en
[`peppol_service.py`](app/services/peppol_service.py).

### Aankoopfacturen

Een aankoopfactuur krijgt een grootboekrekening, een BTW-regime (`standard`, `reverse_charge` voor
EU-diensten, `non_eu_reverse_charge`, `exempt`) en een percentage aftrekbare BTW (bv. 50% voor
brandstof). Bij upload leest [`ocr_service.py`](app/services/ocr_service.py) het document en stelt
[`invoice_processing_service.py`](app/services/invoice_processing_service.py) een classificatie voor;
vreemde munten worden omgerekend aan de ECB-koers van de factuurdatum.

### Dubbel boekhouden

Een issuer staat in `SIMPLE` (vereenvoudigde boekhouding: enkel dagboeken en BTW) of `DOUBLE_ENTRY`.
In het tweede geval maakt [`posting_service.py`](app/services/posting_service.py) bij elke uitgegeven
verkoopfactuur en elke geboekte aankoopfactuur een journaalpost die in evenwicht is:

```
Verkoop   400 Klanten (D)            aan  70x Omzet (C) + 451 Te betalen BTW (C)
Aankoop   6xx Kost (D) + 411 BTW (D) aan  440 Leveranciers (C)
```

Het rekeningstelsel (MAR), de dagboeken en het eerste boekjaar worden aangemaakt door
[`bookkeeping_setup_service.py`](app/services/bookkeeping_setup_service.py). De rapporten
(proefbalans, balans, resultaten, BTW-roosters) staan in
[`report_service.py`](app/services/report_service.py).

## Zelf proberen met de demo

Je hebt Docker en Node.js 18+ nodig.

```bash
git clone https://github.com/GoTrustbe/billing.git
cd billing
cp .env.example .env          # vul de vier "change-me"-waarden in (openssl rand -hex 32)

docker compose up -d --build
docker compose exec api alembic upgrade head
docker compose exec api python -m scripts.seed_demo
```

Het seed-script maakt de fictieve **Demo Studio BV** aan met een jaar aan facturen, aankopen en
journaalposten, en toont op het einde de login. Het weigert te draaien op een database waar al
een onderneming in zit.

```bash
cd frontend
npm install
npm run dev                   # http://localhost:3000
```

Log in met het e-mailadres en wachtwoord uit de seed-uitvoer en je `ADMIN_API_KEY` als API-sleutel.

De interactieve API-documentatie staat op <http://localhost:3005/docs>.

## Configuratie

Alles gaat via `.env` (zie [`.env.example`](.env.example)).

| Variabele | Nodig | Waarvoor |
|---|---|---|
| `POSTGRES_PASSWORD`, `JWT_SECRET`, `ADMIN_API_KEY`, `ENCRYPTION_KEY` | ja | Database, sessies, beheerderstoegang, versleuteling van opgeslagen sleutels |
| `PUBLIC_BASE_URL`, `CORS_ALLOWED_ORIGINS` | productie | Publieke URL (voor de Maventa-webhook) en toegelaten frontend-origins |
| `ALLOW_SELF_REGISTRATION` | nee | Open registratie van nieuwe issuers. Standaard uit; laat dat zo tenzij je bewust een dienst voor anderen bouwt |
| `MAVENTA_*` | nee | Peppol verzenden en ontvangen. Zonder deze sleutels maak je wel PDF en UBL, maar verstuur je niets |
| `SMTP_*` | nee | Facturen per e-mail versturen |
| `ANTHROPIC_API_KEY` | nee | Betere extractie van geüploade aankoopfacturen |

## Open registratie staat uit, en dat is bewust

De code bevat een route `POST /api/v1/register/issuer` waarmee iemand **zonder login** een nieuwe
onderneming plus API-sleutel kan aanmaken. Dat is handig als je een facturatiedienst voor anderen
wil bouwen, en gevaarlijk in elk ander geval: wie je API kan bereiken, kan dan op jouw installatie
facturen aanmaken en via jouw mailserver versturen.

Daarom staat ze standaard uit en antwoordt ze met `403`. Ook op onze eigen installatie staat ze
uit: wij bieden dit niet als dienst aan. Je zet ze enkel aan met `ALLOW_SELF_REGISTRATION=true`,
en doe dat alleen met rate limiting en een goedkeuringsstap ervoor. Een onderneming voor jezelf
maak je aan met de admin-sleutel (`POST /api/v1/issuers`), daar heb je deze route niet voor nodig.

## Als je dit echt wil gebruiken

- Zet de API nooit rechtstreeks op het internet: reverse proxy met HTTPS ervoor, en beperk wie erbij kan.
- Bewaar `.env`, de database en de documentenmap buiten git. De `.gitignore` houdt de gebruikelijke
  bestanden tegen, maar controleer zelf wat je commit.
- Maak back-ups van database én documentenmap: je bent wettelijk verplicht facturen te bewaren.
- Test Peppol eerst op de Maventa-testomgeving (`https://ax-stage.maventa.com`).

## Bekende beperkingen

- Gebouwd voor België: BTW-roosters, MAR, Intervat en de Peppol-schema's gaan daarvan uit.
- De roosterindeling van de BTW-aangifte is gemaakt voor verkopen aan 21% in België. Verkopen aan
  6% of 12% en intracommunautaire verkopen (rooster 44/46) komen niet in de juiste roosters
  terecht. Controleer de aangifte altijd voor je ze indient.
- Bij het uitgeven van een factuur wordt altijd een Peppol-document gebouwd; een klant zonder
  BTW-nummer of Peppol-ID (particulier) geeft daar een validatiefout.
- Bank- en betalingskoppelingen zijn er niet: betalingen markeer je zelf.
- De webinterface is Nederlandstalig.
- De tests in `tests/` lopen achter op de code: de berekeningen en nummering slagen, de
  Peppol-tests gebruiken nog een oudere interface.
- Geen loonadministratie, geen afschrijvingstabellen, geen jaarrekening voor de Nationale Bank.

## Meer lezen

- [docs/API_INTEGRATION_GUIDE.md](docs/API_INTEGRATION_GUIDE.md): de API vanuit een ander systeem gebruiken
- [docs/PLATFORM_INTEGRATION_GUIDE.md](docs/PLATFORM_INTEGRATION_GUIDE.md): korte versie voor platformen
- [docs/PEPPOL_CREDIT_NOTE_REQUIREMENTS.md](docs/PEPPOL_CREDIT_NOTE_REQUIREMENTS.md): waar een Peppol-creditnota aan moet voldoen
- [docs/examples.md](docs/examples.md): voorbeeldrequests

## Licentie

[MIT](LICENSE). Je mag de code vrij gebruiken, aanpassen en verspreiden, zonder enige garantie:
wat je ermee boekt of aangeeft is jouw verantwoordelijkheid.
