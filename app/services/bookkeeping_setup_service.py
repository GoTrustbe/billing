"""Setup helper for double-entry bookkeeping per issuer.

Loads the Minimum Algemeen Rekeningstelsel (MAR, KB 12 sept 2019) chart
of accounts, creates the standard journals (verkoop / aankoop / financieel
/ diversen), and creates the initial accounting period for the issuer.

Idempotent: re-running skips entries that already exist for the issuer.
Does NOT switch ``issuer.bookkeeping_mode`` to DOUBLE_ENTRY — that is a
deliberate manual step taken once posting (M2) is verified.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from app.db.models import (
    AccountingPeriod,
    Issuer,
    Journal,
    JournalType,
    LedgerAccount,
)


@dataclass(frozen=True)
class MarAccount:
    code: str
    name: str
    klasse: int
    side: str  # 'D' or 'C'
    parent: Optional[str] = None
    vat_rate_default: Optional[Decimal] = None


# Belgian MAR — focused subset (~80 accounts) suitable for a hosting/SaaS BV.
# Side convention: D = debit-balance (assets, expenses, contra-equity),
# C = credit-balance (liabilities, equity, revenue, contra-asset).
MAR_ACCOUNTS: tuple[MarAccount, ...] = (
    # --- Klasse 1: Eigen vermogen, voorzieningen, schulden > 1 jaar ---
    MarAccount("100", "Geplaatst kapitaal", 1, "C"),
    MarAccount("101", "Niet-opgevraagd kapitaal", 1, "D", parent="100"),
    MarAccount("130", "Wettelijke reserve", 1, "C"),
    MarAccount("133", "Beschikbare reserves", 1, "C"),
    MarAccount("140", "Overgedragen winst", 1, "C"),
    MarAccount("141", "Overgedragen verlies", 1, "D"),
    MarAccount("160", "Voorzieningen voor risico's en kosten", 1, "C"),
    MarAccount("173", "Kredietinstellingen — schulden > 1 jaar", 1, "C"),
    MarAccount("178", "Achtergestelde leningen aandeelhouders", 1, "C"),

    # --- Klasse 2: Vaste activa ---
    MarAccount("200", "Oprichtingskosten", 2, "D"),
    MarAccount("210", "Concessies, octrooien, licenties", 2, "D"),
    MarAccount("211", "Goodwill", 2, "D"),
    MarAccount("220", "Terreinen", 2, "D"),
    MarAccount("221", "Gebouwen", 2, "D"),
    MarAccount("230", "Installaties, machines en uitrusting", 2, "D"),
    MarAccount("240", "Meubilair", 2, "D"),
    MarAccount("241", "Rollend materieel (wagens)", 2, "D"),
    MarAccount("242", "Bureel- en informaticamaterieel", 2, "D"),
    MarAccount("250", "Leasing en soortgelijke rechten", 2, "D"),
    MarAccount("2109", "Geboekte afschrijvingen op immateriële vaste activa", 2, "C", parent="210"),
    MarAccount("2209", "Geboekte afschrijvingen op terreinen en gebouwen", 2, "C", parent="220"),
    MarAccount("2309", "Geboekte afschrijvingen op installaties", 2, "C", parent="230"),
    MarAccount("2409", "Geboekte afschrijvingen op meubilair", 2, "C", parent="240"),
    MarAccount("2419", "Geboekte afschrijvingen op rollend materieel", 2, "C", parent="241"),
    MarAccount("2429", "Geboekte afschrijvingen op informaticamaterieel", 2, "C", parent="242"),

    # --- Klasse 4: Vorderingen en schulden ≤ 1 jaar ---
    MarAccount("400", "Handelsdebiteuren (klanten)", 4, "D"),
    MarAccount("404", "Te ontvangen opbrengsten", 4, "D"),
    MarAccount("406", "Vooruitbetalingen aan leveranciers", 4, "D"),
    MarAccount("407", "Dubieuze debiteuren", 4, "D"),
    MarAccount("409", "Geboekte waardeverminderingen op handelsvorderingen", 4, "C", parent="400"),
    MarAccount("411", "Terug te vorderen BTW (aftrekbaar)", 4, "D"),
    MarAccount("412", "Andere terug te vorderen belastingen", 4, "D"),
    MarAccount("416", "Diverse vorderingen", 4, "D"),
    MarAccount("418", "Te innen opbrengsten", 4, "D"),
    MarAccount("440", "Handelscrediteuren (leveranciers)", 4, "C"),
    MarAccount("444", "Te ontvangen facturen", 4, "C"),
    MarAccount("450", "Te betalen belastingen (excl. BTW)", 4, "C"),
    MarAccount("451", "Te betalen BTW", 4, "C"),
    MarAccount("4530", "Ingehouden bedrijfsvoorheffing", 4, "C"),
    MarAccount("4531", "RSZ werknemersbijdrage", 4, "C"),
    MarAccount("454", "RSZ werkgeversbijdrage", 4, "C"),
    MarAccount("455", "Bezoldigingen te betalen", 4, "C"),
    MarAccount("4561", "Tantièmes en bezoldigingen bestuurders", 4, "C"),
    MarAccount("459", "Andere sociale schulden", 4, "C"),
    MarAccount("46", "Ontvangen vooruitbetalingen op bestellingen", 4, "C"),
    MarAccount("470", "Vooruitbetaalde kosten", 4, "D"),
    MarAccount("471", "Verkregen opbrengsten (overlopende)", 4, "D"),
    MarAccount("489", "Andere diverse schulden", 4, "C"),
    MarAccount("499", "Wachtrekeningen", 4, "D"),

    # --- Klasse 5: Geldbeleggingen en liquide middelen ---
    MarAccount("5500", "Bank — zichtrekening (hoofd)", 5, "D"),
    MarAccount("5501", "Bank — zichtrekening (tweede)", 5, "D"),
    MarAccount("5510", "Bank — spaarrekening", 5, "D"),
    MarAccount("560", "Termijndeposito's", 5, "D"),
    MarAccount("570", "Kassa", 5, "D"),
    MarAccount("580", "Interne overboekingen", 5, "D"),

    # --- Klasse 6: Kosten ---
    MarAccount("600", "Aankopen handelsgoederen", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("610", "Onderhoud en herstellingen", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("611", "Huur en huurlasten", 6, "D"),
    MarAccount("612", "Water, gas, elektriciteit", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("613", "Telefoon, internet en hosting datalines", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("614", "Verzekeringen (niet-personeel)", 6, "D"),
    # Leasing van bedrijfswagens (operationele lease — huur + onderhoud + verzekering
    # vaak in één lease-factuur). BTW max 50% aftrekbaar (art. 45 §2 WBTW), zelfde
    # regel als brandstof/onderhoud — _vat_deductibility_for_ledger zet dat automatisch.
    MarAccount("6125", "Leasing voertuigen", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("6150", "Onderhoud wagens", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("6151", "Brandstof wagens", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("6160", "Erelonen (boekhouder, advocaat, consultancy)", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("6161", "IT/SaaS-licenties en cloudkosten", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("6162", "Domeinnamen en SSL-certificaten", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("617", "Uitzendkrachten en externe IT-dienstverleners", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("618", "Kantoorbenodigdheden en drukwerk", 6, "D", vat_rate_default=Decimal("0.21")),
    MarAccount("619", "Andere diensten en diverse kosten", 6, "D", vat_rate_default=Decimal("0.21")),
    # Restaurant/horeca en hotelkosten — BTW absoluut niet aftrekbaar (art. 45 §3, 3° WBTW),
    # apart geboekt zodat de BTW-uitsluiting automatisch toegepast kan worden bij posting.
    MarAccount("6371", "Restaurantkosten en horeca (BTW niet aftrekbaar)", 6, "D"),
    MarAccount("6372", "Hotelovernachtingen (BTW niet aftrekbaar)", 6, "D"),
    MarAccount("6379", "Receptie- en representatiekosten (BTW niet aftrekbaar)", 6, "D"),
    MarAccount("620", "Bezoldigingen werknemers", 6, "D"),
    MarAccount("621", "RSZ werkgever", 6, "D"),
    MarAccount("623", "Andere personeelskosten", 6, "D"),
    MarAccount("630", "Afschrijvingen op vaste activa", 6, "D"),
    MarAccount("640", "Bedrijfsbelastingen (niet inkomstenbelasting)", 6, "D"),
    MarAccount("650", "Rentekosten op leningen", 6, "D"),
    MarAccount("651", "Bankkosten en kosten betalingsverkeer", 6, "D"),
    MarAccount("654", "Wisselkoersverliezen", 6, "D"),
    MarAccount("657", "Toegekende kortingen aan klanten — financieel", 6, "D"),
    MarAccount("660", "Uitzonderlijke kosten", 6, "D"),
    MarAccount("670", "Belasting op het resultaat (vennootschapsbelasting)", 6, "D"),

    # --- Klasse 7: Opbrengsten ---
    MarAccount("700", "Verkopen handelsgoederen", 7, "C", vat_rate_default=Decimal("0.21")),
    MarAccount("704", "Doorgerekende kosten aan klanten", 7, "C", vat_rate_default=Decimal("0.21")),
    MarAccount("705", "Diensten — hosting & managed services", 7, "C", vat_rate_default=Decimal("0.21")),
    MarAccount("706", "Onderhouds- en supportcontracten", 7, "C", vat_rate_default=Decimal("0.21")),
    MarAccount("707", "Domeinregistratie en SSL doorverkoop", 7, "C", vat_rate_default=Decimal("0.21")),
    MarAccount("708", "Toegekende kortingen aan klanten", 7, "D"),
    MarAccount("740", "Bedrijfssubsidies en compensaties", 7, "C"),
    MarAccount("749", "Andere bedrijfsopbrengsten", 7, "C"),
    MarAccount("754", "Wisselkoerswinsten", 7, "C"),
    MarAccount("755", "Rente-opbrengsten op vorderingen", 7, "C"),
    MarAccount("760", "Uitzonderlijke opbrengsten", 7, "C"),
)


# Standard journals created per double-entry issuer.
# OPN (opening) journal is intentionally omitted in M1.
DEFAULT_JOURNALS: tuple[tuple[str, str, JournalType], ...] = (
    ("VK", "Verkoopdagboek", JournalType.SALES),
    ("AK", "Aankoopdagboek", JournalType.PURCHASE),
    ("FIN", "Financieel dagboek", JournalType.FINANCIAL),
    ("DIV", "Diversendagboek", JournalType.MISC),
)


def setup_double_entry_for_issuer(
    db: Session,
    issuer_id: str,
    fiscal_year_start: date,
    fiscal_year_end: date,
    period_name: Optional[str] = None,
) -> dict:
    """Initialise MAR + journals + first period for a double-entry issuer.

    Idempotent: existing accounts/journals/periods are left untouched.
    Returns a summary dict with counts of inserted rows.

    The caller decides when (and whether) to set
    ``issuer.bookkeeping_mode = DOUBLE_ENTRY``. This helper does not touch it.
    """
    if fiscal_year_end < fiscal_year_start:
        raise ValueError("fiscal_year_end must not precede fiscal_year_start")

    issuer = db.query(Issuer).filter(Issuer.id == issuer_id).one_or_none()
    if issuer is None:
        raise LookupError(f"Issuer {issuer_id} not found")

    inserted_accounts = _ensure_ledger_accounts(db, issuer_id, MAR_ACCOUNTS)
    inserted_journals = _ensure_journals(db, issuer_id, DEFAULT_JOURNALS)
    period_inserted = _ensure_initial_period(
        db,
        issuer_id,
        fiscal_year_start,
        fiscal_year_end,
        period_name,
    )

    db.flush()
    return {
        "issuer_id": issuer_id,
        "ledger_accounts_inserted": inserted_accounts,
        "ledger_accounts_total": len(MAR_ACCOUNTS),
        "journals_inserted": inserted_journals,
        "journals_total": len(DEFAULT_JOURNALS),
        "period_inserted": period_inserted,
    }


def _ensure_ledger_accounts(
    db: Session,
    issuer_id: str,
    accounts: Iterable[MarAccount],
) -> int:
    existing_codes = {
        code for (code,) in db.query(LedgerAccount.account_code)
        .filter(LedgerAccount.issuer_id == issuer_id)
        .all()
    }
    inserted = 0
    for acc in accounts:
        if acc.code in existing_codes:
            continue
        db.add(LedgerAccount(
            issuer_id=issuer_id,
            account_code=acc.code,
            account_name=acc.name,
            account_class=acc.klasse,
            parent_code=acc.parent,
            balance_side=acc.side,
            vat_rate_default=acc.vat_rate_default,
            is_active=True,
        ))
        inserted += 1
    return inserted


def _ensure_journals(
    db: Session,
    issuer_id: str,
    journals: Iterable[tuple[str, str, JournalType]],
) -> int:
    existing_codes = {
        code for (code,) in db.query(Journal.code)
        .filter(Journal.issuer_id == issuer_id)
        .all()
    }
    inserted = 0
    for code, name, jtype in journals:
        if code in existing_codes:
            continue
        db.add(Journal(
            issuer_id=issuer_id,
            code=code,
            name=name,
            type=jtype,
            is_active=True,
        ))
        inserted += 1
    return inserted


def _ensure_initial_period(
    db: Session,
    issuer_id: str,
    start: date,
    end: date,
    period_name: Optional[str],
) -> bool:
    name = period_name or f"Boekjaar {start.year}"
    existing = (
        db.query(AccountingPeriod)
        .filter(
            AccountingPeriod.issuer_id == issuer_id,
            AccountingPeriod.name == name,
        )
        .one_or_none()
    )
    if existing is not None:
        return False
    db.add(AccountingPeriod(
        issuer_id=issuer_id,
        name=name,
        start_date=start,
        end_date=end,
        fiscal_year=start.year,
    ))
    return True
