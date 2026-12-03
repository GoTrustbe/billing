"""Seed a fictional demo organisation ("Demo Studio BV") with a year of data.

Everything in here is made up: company names, VAT numbers, amounts. Use it to
click through the application without touching real bookkeeping.

Run inside the API container, against a FRESH database:

    docker compose exec api python -m scripts.seed_demo

The script talks to the HTTP API for the normal flows (customers, invoices,
purchases, ...) so it doubles as an example of how to use the API. A few things
have no endpoint (switching an issuer to double-entry, back-dating documents so
the demo year looks lived-in); those are done directly on the database.

Safety: the script refuses to run when the database already contains an issuer,
so it can never mix demo figures into real books.
"""
from __future__ import annotations

import os
import random
import secrets
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal

import httpx

from app.core.config import settings
from app.db.models import (
    BookkeepingMode, Invoice, InvoiceSequence, Issuer, JournalEntry,
)
from app.db.session import SessionLocal
from app.services.bookkeeping_setup_service import setup_double_entry_for_issuer
from app.services.posting_service import post_sale_invoice

API = os.environ.get("SEED_API_URL", "http://localhost:3005/api/v1")
YEAR = int(os.environ.get("SEED_YEAR", date.today().year))
TODAY = date.today()
PLATFORM = "DEMO"

http = httpx.Client(
    base_url=API, headers={"X-API-Key": settings.admin_api_key}, timeout=60
)


def call(method: str, path: str, **kwargs):
    response = http.request(method, path, **kwargs)
    if response.status_code >= 400:
        sys.exit(f"{method} {path} -> {response.status_code}: {response.text[:500]}")
    return response.json() if response.content else None


def money(value) -> str:
    return str(Decimal(str(value)).quantize(Decimal("0.01")))


# --------------------------------------------------------------------------
# Fictional master data
# --------------------------------------------------------------------------
ISSUER = dict(
    legal_name="Demo Studio BV",
    trade_name="Demo Studio",
    address_street="Voorbeeldstraat 1",
    address_city="Gent",
    address_postal_code="9000",
    address_country_code="BE",
    vat_number="BE0123456789",
    bank_iban="BE68539007547034",
    bank_bic="GKCCBEBB",
    bank_name="Voorbeeldbank",
    invoice_prefix="DEMO",
    email="facturatie@demo-studio.example",
    phone="+32 9 000 00 00",
)

CUSTOMERS = [
    dict(type="B2B", legal_name="Bakkerij De Korenaar BV", vat_number="BE0111111111",
         address_street="Marktplein 12", address_city="Brugge", address_postal_code="8000",
         address_country_code="BE", email="info@korenaar.example"),
    dict(type="B2B", legal_name="Fietsen Peloton NV", vat_number="BE0222222222",
         address_street="Stationsstraat 48", address_city="Leuven", address_postal_code="3000",
         address_country_code="BE", email="boekhouding@peloton.example"),
    dict(type="B2B", legal_name="Tandartspraktijk Wit BV", vat_number="BE0333333333",
         address_street="Lindenlaan 7", address_city="Antwerpen", address_postal_code="2000",
         address_country_code="BE", email="praktijk@wit.example"),
    dict(type="B2B", legal_name="Architectenbureau Lijn & Vlak", vat_number="BE0444444444",
         address_street="Kaai 23", address_city="Gent", address_postal_code="9000",
         address_country_code="BE", email="admin@lijnenvlak.example"),
    dict(type="B2B", legal_name="Brouwerij Het Vat NV", vat_number="BE0555555555",
         address_street="Hopstraat 3", address_city="Mechelen", address_postal_code="2800",
         address_country_code="BE", email="facturen@hetvat.example"),
    dict(type="B2B", legal_name="Nordlicht Software GmbH", vat_number="DE111111111",
         address_street="Beispielweg 5", address_city="Hamburg", address_postal_code="20095",
         address_country_code="DE", email="rechnung@nordlicht.example"),
    dict(type="B2C", person_name="Jan Voorbeeld",
         address_street="Dorpsstraat 99", address_city="Hasselt", address_postal_code="3500",
         address_country_code="BE", email="jan@voorbeeld.example"),
]

PRODUCTS = [
    dict(product_code="WEB-ONDERHOUD", description="Website onderhoud (per maand)", unit_price_excl_vat="95.00", vat_rate="0.21"),
    dict(product_code="HOSTING-PRO", description="Hosting Pro (per maand)", unit_price_excl_vat="29.00", vat_rate="0.21"),
    dict(product_code="CONSULT-UUR", description="Consultancy (per uur)", unit_price_excl_vat="110.00", vat_rate="0.21"),
    dict(product_code="DESIGN-LOGO", description="Logo en huisstijl", unit_price_excl_vat="650.00", vat_rate="0.21"),
    dict(product_code="WORKSHOP", description="Workshop digitale strategie (halve dag)", unit_price_excl_vat="480.00", vat_rate="0.21"),
    dict(product_code="HANDBOEK", description="Gedrukt handboek", unit_price_excl_vat="35.00", vat_rate="0.06"),
]

# (legal_name, vat, country, ledger account, vat % deductible, regime, typical excl. amount)
SUPPLIERS = [
    ("CloudHost Europe BV", "BE0666666666", "BE", "6161", 100, "standard", 189.00),
    ("Kantoor & Co NV", "BE0777777777", "BE", "618", 100, "standard", 74.50),
    ("Energie Plus NV", "BE0888888888", "BE", "612", 100, "standard", 162.30),
    ("Telecom Belgica NV", "BE0999999999", "BE", "613", 100, "standard", 58.90),
    ("Garage Vandenvoorbeeld BV", "BE0121212121", "BE", "6151", 50, "standard", 96.40),
    ("Cijfers & Advies BV", "BE0131313131", "BE", "6160", 100, "standard", 350.00),
    ("Pixelwerk Tools B.V.", "NL111111111B01", "NL", "6161", 100, "reverse_charge", 49.00),
    ("Brightdesk Inc.", None, "US", "6161", 100, "non_eu_reverse_charge", 120.00),
]


def main() -> None:
    random.seed(2027)

    db = SessionLocal()
    if db.query(Issuer).count() and "--force" not in sys.argv:
        sys.exit(
            "This database already contains an issuer. The demo seed only runs on an "
            "empty database, so it can never end up between real figures."
        )

    # -- Issuer, switched to double-entry bookkeeping for the demo year ------
    issuer = call("POST", "/issuers", json=ISSUER)
    issuer_id = issuer["id"]
    setup_double_entry_for_issuer(db, issuer_id, date(YEAR, 1, 1), date(YEAR, 12, 31), f"Boekjaar {YEAR}")
    db.query(Issuer).filter(Issuer.id == issuer_id).update(
        {"bookkeeping_mode": BookkeepingMode.DOUBLE_ENTRY}
    )
    db.commit()
    print(f"Issuer {ISSUER['legal_name']} ({issuer_id}), double-entry, boekjaar {YEAR}")

    # -- Login for the web frontend ------------------------------------------
    client_key = secrets.token_urlsafe(32)
    client = call("POST", f"/issuers/{issuer_id}/clients",
                  json=dict(name="Demo platform", platform_code=PLATFORM, api_key=client_key))
    email = os.environ.get("DEMO_USER_EMAIL", "demo@example.com")
    password = os.environ.get("DEMO_USER_PASSWORD") or secrets.token_urlsafe(12)
    call("POST", "/auth/setup-user", json=dict(email=email, password=password, api_client_id=client["id"]))

    # -- Customers and products ----------------------------------------------
    customers = [call("POST", f"/issuers/{issuer_id}/customers", json={**c, "platform_code": PLATFORM}) for c in CUSTOMERS]
    for product in PRODUCTS:
        call("POST", f"/issuers/{issuer_id}/products", json=product)
    by_code = {p["product_code"]: p for p in PRODUCTS}

    def line(code: str, quantity, vat_rate: str | None = None) -> dict:
        p = by_code[code]
        return dict(description=p["description"], quantity=str(quantity),
                    unit_price_excl_vat=p["unit_price_excl_vat"],
                    vat_rate=vat_rate or p["vat_rate"], product_code=code)

    # -- Sales invoices, spread over the year --------------------------------
    last_month = TODAY.month if YEAR == TODAY.year else 12
    plan: list[tuple[date, dict, list[dict]]] = []
    for month in range(1, last_month + 1):
        # Two recurring customers get a monthly invoice, others come and go.
        plan.append((date(YEAR, month, 3), customers[0], [line("WEB-ONDERHOUD", 1), line("HOSTING-PRO", 1)]))
        plan.append((date(YEAR, month, 12), customers[1], [line("CONSULT-UUR", random.choice([4, 6, 8, 12]))]))
        if month % 2 == 0:
            plan.append((date(YEAR, month, 18), customers[2], [line("HOSTING-PRO", 3), line("CONSULT-UUR", 2)]))
        if month in (2, 6, 10):
            plan.append((date(YEAR, month, 21), customers[3], [line("DESIGN-LOGO", 1), line("WORKSHOP", 1)]))
        if month in (3, 9):
            plan.append((date(YEAR, month, 24), customers[4], [line("WORKSHOP", 2), line("HANDBOEK", 15)]))
        if month in (4, 8, 11):
            # Intra-community service to a German company: reverse charge, 0% VAT.
            plan.append((date(YEAR, month, 26), customers[5], [line("CONSULT-UUR", 10, vat_rate="0.00")]))
        # The private customer (customers[6]) gets no invoice: issuing always builds
        # a Peppol UBL document, which needs an endpoint ID that a consumer lacks.
    plan = sorted((p for p in plan if p[0] <= TODAY), key=lambda p: p[0])

    issued: list[tuple[str, date]] = []
    for issue_day, customer, lines in plan:
        invoice = call("POST", f"/issuers/{issuer_id}/invoices", json=dict(
            customer_id=customer["id"], platform_code=PLATFORM, channel="WEB",
            payment_terms_days=30, lines=lines))
        call("POST", f"/invoices/{invoice['id']}/issue")
        issued.append((invoice["id"], issue_day))

    # One credit note on an early invoice, and one draft left open.
    credit_source, credit_day = issued[3][0], issued[3][1] + timedelta(days=9)
    credit = call("POST", f"/invoices/{credit_source}/credit-note", json=dict(
        reason="Eén uur te veel aangerekend", lines=[line("CONSULT-UUR", 1)]))
    if credit.get("status") == "DRAFT":
        call("POST", f"/invoices/{credit['id']}/issue")
    call("POST", f"/issuers/{issuer_id}/invoices", json=dict(
        customer_id=customers[3]["id"], platform_code=PLATFORM, channel="WEB",
        notes="Concept: nog niet uitgegeven.", lines=[line("WORKSHOP", 1)]))

    # Back-date: the API always issues "today". Move each document to its
    # planned day, re-post the journal entry and regenerate PDF + UBL.
    db.expire_all()
    for invoice_id, day in issued + [(credit["id"], credit_day)]:
        inv = db.query(Invoice).filter(Invoice.id == invoice_id).one()
        stamp = datetime.combine(day, datetime.min.time()) + timedelta(hours=10)
        inv.issue_date = inv.issued_at = inv.created_at = stamp
        inv.due_date = stamp + timedelta(days=30)
        db.flush()
        post_sale_invoice(db, inv)
    db.commit()

    for invoice_id, day in issued:
        call("POST", f"/invoices/{invoice_id}/regenerate")
        # Older invoices are paid after ~3 weeks; a few recent ones stay open
        # and two older ones are overdue.
        paid_day = day + timedelta(days=random.randint(8, 28))
        overdue = invoice_id in (issued[len(issued) // 2][0], issued[-9][0] if len(issued) > 9 else None)
        if paid_day <= TODAY and not overdue:
            call("POST", f"/invoices/{invoice_id}/mark-paid")
            db.query(Invoice).filter(Invoice.id == invoice_id).update(
                {"paid_at": datetime.combine(paid_day, datetime.min.time())})
    call("POST", f"/invoices/{credit['id']}/regenerate")
    db.commit()
    print(f"{len(issued)} sales invoices, 1 credit note, 1 draft")

    # -- Purchase invoices ----------------------------------------------------
    suppliers = []
    for name, vat, country, account, deductible, regime, amount in SUPPLIERS:
        supplier = call("POST", f"/issuers/{issuer_id}/suppliers", json=dict(
            legal_name=name, vat_number=vat, address_country_code=country))
        suppliers.append((supplier, account, deductible, regime, amount))

    purchases = 0
    for month in range(1, last_month + 1):
        for index, (supplier, account, deductible, regime, base) in enumerate(suppliers):
            # Hosting, telecom and SaaS monthly; energy and accountant quarterly; rest now and then.
            monthly = index in (0, 3, 6, 7)
            quarterly = index in (2, 5) and month % 3 == 0
            sometimes = index in (1, 4) and month % 2 == 1
            if not (monthly or quarterly or sometimes):
                continue
            day = date(YEAR, month, min(28, 5 + index * 3))
            if day > TODAY:
                continue
            excl = Decimal(str(base)) * Decimal(str(random.choice([0.9, 1, 1, 1.1, 1.25])))
            excl = excl.quantize(Decimal("0.01"))
            reverse = regime != "standard"
            vat = Decimal("0.00") if reverse else (excl * Decimal("0.21")).quantize(Decimal("0.01"))
            paid = day + timedelta(days=20) <= TODAY
            call("POST", f"/issuers/{issuer_id}/purchase-invoices", json=dict(
                supplier_id=supplier["id"],
                invoice_number=f"{supplier['legal_name'][:3].upper()}-{YEAR}-{month:02d}{index}",
                issue_date=f"{day.isoformat()}T00:00:00",
                due_date=f"{(day + timedelta(days=30)).isoformat()}T00:00:00",
                booking_date=f"{day.isoformat()}T00:00:00",
                amount_excl_vat=money(excl), subtotal_excl_vat=money(excl),
                vat_total=money(vat), total_incl_vat=money(excl + vat),
                paid_amount=money(excl + vat) if paid else "0.00",
                amount_payable="0.00" if paid else money(excl + vat),
                payment_status="paid" if paid else "unpaid",
                payment_method="direct_debit" if index in (0, 2, 3) else "bank_transfer",
                confirmed_ledger_account=account,
                vat_deductibility_pct=str(deductible),
                vat_regime=regime,
                is_non_eu_supplier=regime == "non_eu_reverse_charge",
                requires_reverse_charge=reverse,
                source_type="MANUAL",
                vat_lines=[dict(vat_rate="0.00" if reverse else "0.21",
                                taxable_amount=money(excl), vat_amount=money(vat))],
            ))
            purchases += 1
    print(f"{purchases} purchase invoices from {len(suppliers)} suppliers")

    # -- Diversendagboek ------------------------------------------------------
    divers = [
        (date(YEAR, 1, 31), "EXPENSE", "Bankkosten januari", "Bank", "651", 12.50, 0),
        (date(YEAR, 3, 15), "EXPENSE", "Parkeerticket klantbezoek (kas)", "Kas", "619", 8.26, 1.74),
        (date(YEAR, 6, 30), "EXPENSE", "Bankkosten tweede kwartaal", "Bank", "651", 37.50, 0),
        (date(YEAR, 7, 1), "TRANSFER", "Overboeking naar spaarrekening", "Bank", "580", 5000.00, 0),
        (date(YEAR, 9, 30), "CORRECTION", "Afrondingsverschil betaling klant", "Correctie", "657", 0.03, 0),
    ]
    for day, kind, description, category, account, excl, vat in divers:
        if day > TODAY:
            continue
        call("POST", f"/issuers/{issuer_id}/divers-transactions", json=dict(
            transaction_type=kind, transaction_date=day.isoformat(), description=description,
            amount_excl_vat=money(excl), vat_amount=money(vat), amount_incl_vat=money(excl + vat),
            category=category, account_code=account))

    entries = db.query(JournalEntry).filter(JournalEntry.issuer_id == issuer_id).count()
    sequences = db.query(InvoiceSequence).filter(InvoiceSequence.issuer_id == issuer_id).count()
    db.close()
    print(f"{entries} journal entries, {sequences} number sequences")
    print()
    print("Log in on the frontend with:")
    print(f"  e-mail   : {email}")
    print(f"  password : {password if not os.environ.get('DEMO_USER_PASSWORD') else '(DEMO_USER_PASSWORD from .env)'}")
    print("  API key  : your ADMIN_API_KEY from .env (admin view, all screens)")


if __name__ == "__main__":
    main()
