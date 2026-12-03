"""Parse incoming Peppol UBL 2.1 XML purchase invoices."""
from lxml import etree as ET
from decimal import Decimal, InvalidOperation
from typing import Optional
from app.core.logging import logger

# Safe parser: disables external entities, network access, and huge-tree
# expansion. Defends against XXE / billion-laughs attacks on inbound
# Peppol UBL documents.
_SAFE_XML_PARSER = ET.XMLParser(
    resolve_entities=False, no_network=True, huge_tree=False
)

# UBL 2.1 namespaces
NS = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "ubl": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "ubl_cn": "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2",
}


def _txt(element, path: str) -> Optional[str]:
    """Find text at XPath within element, return None if missing."""
    found = element.find(path, NS)
    if found is not None and found.text:
        return found.text.strip()
    return None


def _dec(element, path: str) -> Optional[Decimal]:
    """Find a Decimal value at XPath."""
    val = _txt(element, path)
    if val:
        try:
            return Decimal(val)
        except InvalidOperation:
            pass
    return None


def parse_ubl_xml(xml_bytes: bytes) -> dict:
    """
    Parse a Peppol/UBL 2.1 Invoice or CreditNote XML.
    Returns a dict compatible with the OCR extraction format.
    """
    try:
        root = ET.fromstring(xml_bytes, _SAFE_XML_PARSER)
    except ET.XMLSyntaxError as e:
        raise ValueError(f"Invalid XML: {e}")

    # Determine document type (Invoice vs CreditNote)
    tag = root.tag
    is_credit_note = "CreditNote" in tag
    document_type = "credit_note" if is_credit_note else "invoice"

    # Invoice number
    invoice_number = _txt(root, "cbc:ID")

    # Dates
    issue_date = _txt(root, "cbc:IssueDate")
    due_date = _txt(root, "cac:PaymentMeans/cbc:PaymentDueDate") or _txt(root, "cbc:DueDate")

    # Invoice period
    period_start = _txt(root, "cac:InvoicePeriod/cbc:StartDate")
    period_end = _txt(root, "cac:InvoicePeriod/cbc:EndDate")

    # Currency
    currency = _txt(root, "cbc:DocumentCurrencyCode") or "EUR"

    # ── Supplier info ────────────────────────────────────────────────────────
    supplier_party = root.find("cac:AccountingSupplierParty/cac:Party", NS)
    supplier_name = None
    supplier_vat = None
    supplier_address = None
    supplier_country = None

    if supplier_party is not None:
        supplier_name = (
            _txt(supplier_party, "cac:PartyLegalEntity/cbc:RegistrationName")
            or _txt(supplier_party, "cac:PartyName/cbc:Name")
        )
        # VAT number
        for tax_scheme in supplier_party.findall("cac:PartyTaxScheme", NS):
            scheme = _txt(tax_scheme, "cac:TaxScheme/cbc:ID")
            if scheme in ("VAT", "BTW"):
                supplier_vat = _txt(tax_scheme, "cbc:CompanyID")
                break
        if not supplier_vat:
            supplier_vat = _txt(supplier_party, "cac:PartyLegalEntity/cbc:CompanyID")

        # Address
        addr = supplier_party.find("cac:PostalAddress", NS)
        if addr is not None:
            street = _txt(addr, "cbc:StreetName")
            city = _txt(addr, "cbc:CityName")
            postal = _txt(addr, "cbc:PostalZone")
            country = _txt(addr, "cac:Country/cbc:IdentificationCode")
            supplier_country = country
            supplier_address = {
                "street": street,
                "city": city,
                "postal_code": postal,
            }

    # ── Amounts ─────────────────────────────────────────────────────────────
    monetary = root.find("cac:LegalMonetaryTotal", NS)
    subtotal_excl_vat = _dec(monetary, "cbc:TaxExclusiveAmount") if monetary is not None else None
    # PayableAmount is net of prepayments (0 when already paid), so prefer the real gross total
    total_incl_vat = _dec(monetary, "cbc:TaxInclusiveAmount") if monetary is not None else None
    if total_incl_vat is None and monetary is not None:
        total_incl_vat = _dec(monetary, "cbc:PayableAmount")
    # Some UBL variants
    if subtotal_excl_vat is None and monetary is not None:
        subtotal_excl_vat = _dec(monetary, "cbc:LineExtensionAmount")

    vat_total = _dec(root, "cac:TaxTotal/cbc:TaxAmount")

    # Fallback calculations
    if subtotal_excl_vat is None and total_incl_vat is not None and vat_total is not None:
        subtotal_excl_vat = total_incl_vat - vat_total
    if total_incl_vat is None and subtotal_excl_vat is not None and vat_total is not None:
        total_incl_vat = subtotal_excl_vat + vat_total

    # VAT lines
    vat_lines = []
    for tax_sub in root.findall("cac:TaxTotal/cac:TaxSubtotal", NS):
        taxable = _dec(tax_sub, "cbc:TaxableAmount")
        tax_amt = _dec(tax_sub, "cbc:TaxAmount")
        rate_pct = _dec(tax_sub, "cac:TaxCategory/cbc:Percent")
        if taxable is not None and tax_amt is not None:
            rate = rate_pct / 100 if rate_pct is not None else None
            vat_lines.append({
                "vat_rate": float(rate) if rate is not None else None,
                "taxable_amount": float(taxable),
                "vat_amount": float(tax_amt),
            })

    # Overall VAT rate guess
    vat_rate = None
    if vat_lines:
        vat_rate = vat_lines[0].get("vat_rate")

    # Payment info
    payment_iban = _txt(root, "cac:PaymentMeans/cac:PayeeFinancialAccount/cbc:ID")
    payment_ref = _txt(root, "cac:PaymentMeans/cbc:PaymentID")
    # Structured reference (Belgian +++format+++)
    if payment_ref and not payment_ref.startswith("+"):
        payment_ref = None  # Only keep structured refs

    # Paid amount / amount payable
    prepaid = _dec(monetary, "cbc:PrepaidAmount") if monetary is not None else Decimal("0")
    payable = _dec(monetary, "cbc:PayableAmount") if monetary is not None else None
    paid_amount = prepaid or Decimal("0")
    amount_payable = payable or (total_incl_vat - paid_amount if total_incl_vat else None)

    payment_status = "paid" if paid_amount and total_incl_vat and paid_amount >= total_incl_vat else "unpaid"

    result = {
        "supplier_name": supplier_name,
        "supplier_vat_number": supplier_vat,
        "supplier_country": supplier_country,
        "supplier_address": supplier_address,
        "invoice_number": invoice_number,
        "document_type": document_type,
        "issue_date": issue_date,
        "due_date": due_date,
        "invoice_period_start": period_start,
        "invoice_period_end": period_end,
        "currency": currency,
        "subtotal_excl_vat": str(subtotal_excl_vat) if subtotal_excl_vat is not None else "0",
        "vat_total": str(vat_total) if vat_total is not None else "0",
        "total_incl_vat": str(total_incl_vat) if total_incl_vat is not None else "0",
        "paid_amount": str(paid_amount),
        "amount_payable": str(amount_payable) if amount_payable is not None else "0",
        "vat_lines": vat_lines,
        "vat_rate": str(vat_rate) if vat_rate is not None else None,
        "payment_iban": payment_iban,
        "payment_structured_reference": payment_ref,
        "payment_method": "bank_transfer" if payment_iban else "unknown",
        "payment_status": payment_status,
        "confidence": 0.95,  # XML is very reliable
    }

    logger.info(f"Parsed UBL XML: supplier={supplier_name}, invoice={invoice_number}, total={total_incl_vat}")
    return result


peppol_parser_service = type("PeppolParserService", (), {"parse": staticmethod(parse_ubl_xml)})()
