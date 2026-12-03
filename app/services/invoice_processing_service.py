"""Service for processing purchase invoices with business logic."""
from typing import Optional, Dict, Any
from decimal import Decimal
from datetime import datetime, date

from app.db.models import PurchaseInvoice, Supplier, PurchaseInvoiceVatLine, VatRegime, PaymentStatus, DocumentType
from app.core.logging import logger

# EU member states (ISO 3166-1 alpha-2)
EU_COUNTRIES = {
    'AT', 'BE', 'BG', 'CY', 'CZ', 'DE', 'DK', 'EE', 'ES', 'FI',
    'FR', 'GR', 'HR', 'HU', 'IE', 'IT', 'LT', 'LU', 'LV', 'MT',
    'NL', 'PL', 'PT', 'RO', 'SE', 'SI', 'SK'
}

# Keyword → MAR-code mapping used as a regex-fallback when AI extraction is
# unavailable. Codes match `bookkeeping_setup_service.MAR_ACCOUNTS`. The order
# matters: more-specific codes appear earlier so "hotel" matches 6372 before 619.
LEDGER_ACCOUNT_KEYWORDS = {
    # BTW-uitgesloten (art. 45 §3, 3° WBTW) — match BEFORE generic codes
    '6371': ['restaurant', 'catering', 'horeca', 'traiteur', 'banqueting', 'maaltijd', 'lunch', 'diner'],
    '6372': ['hotel', 'overnachting', 'lodging', 'novotel', 'hilton', 'holiday inn', 'ibis', 'marriott', 'b&b', 'airbnb'],
    '6379': ['receptie', 'representatie', 'cadeau', 'event', 'gift'],
    # Auto/brandstof/leasing (50% BTW aftrekbaar — art. 45 §2 WBTW)
    '6125': ['ciacfleet', 'athlon', 'alphabet', 'belfius lease', 'kbc autolease', 'ing lease',
             'bnp paribas lease', 'arval', 'volkswagen financial', 'mercedes-benz financial',
             'ald automotive', 'leaseplan', 'sixt leasing', 'operationele lease',
             'autolease', 'auto-lease'],
    '6151': ['brandstof', 'tankstation', 'shell', 'total', 'q8', 'esso', 'fuel', 'petrol', 'diesel'],
    '6150': ['wagen', 'voertuig', 'nummerplaat', 'auto', 'car ', 'vehicle', 'garage', 'carwash', 'parking', 'pneu', 'band'],
    # Standaard 100% aftrekbaar
    '613':  ['telecom', 'telefoon', 'gsm', 'internet', 'telenet', 'proximus', 'orange', 'mobile', 'scarlet', 'voo'],
    '6161': ['hosting', 'cloud', 'server', 'software', 'saas', 'ict', 'microsoft', 'google workspace',
             'adobe', 'github', 'atlassian', 'stripe', 'mollie', 'digital ocean', 'hetzner', 'aws', 'azure',
             'anthropic', 'openai'],
    '6162': ['domain', 'domein', 'ssl', 'certificaat', 'dns', 'registry'],
    '6160': ['belfius', 'kbc', 'ing ', 'bnp', 'bpost bank', 'argenta', 'crelan', 'fintech',
             'accountant', 'accountancy', 'boekhouding', 'fiduciaire', 'notaris', 'advocaat', 'juridisch',
             'consultant', 'consultancy', 'audit', 'revisor'],
    '614':  ['verzeker', 'assur', 'insurance', 'ag insurance', 'ethias', 'axa', 'allianz', 'baloise'],
    '612':  ['water', 'gas ', 'elektricit', 'electricit', 'energie', 'eandis', 'fluvius', 'engie', 'luminus'],
    '611':  ['huur ', 'rent', 'lease', 'coworking'],
    '618':  ['drukkerij', 'drukwerk', 'print', 'kantoor', 'office ', 'papier', 'ink ', 'toner'],
    '651':  ['bank fee', 'bankkost', 'transactiekost', 'payment processor', 'commissie betalin'],
    '600':  ['handelsgoed'],
    '619':  [],  # Default fallback (Andere diensten en diverse kosten)
}


class InvoiceProcessingService:
    """Service for processing purchase invoices with business logic."""
    
    @staticmethod
    def detect_reverse_charge(invoice: PurchaseInvoice, supplier: Supplier) -> Dict[str, Any]:
        """
        Detect if reverse charge applies to this invoice.
        
        Returns:
            Dict with detection results:
            {
                "requires_reverse_charge": bool,
                "vat_regime": VatRegime,
                "is_non_eu": bool,
                "needs_review": bool,
                "message": str (optional warning message)
            }
        """
        result = {
            "requires_reverse_charge": False,
            "vat_regime": VatRegime.STANDARD,
            "is_non_eu": False,
            "needs_review": False,
            "message": None,
        }
        
        # Check if supplier is non-EU
        supplier_country = supplier.address_country_code
        if supplier_country and supplier_country.upper() not in EU_COUNTRIES:
            result["is_non_eu"] = True
            
            # If non-EU and VAT amount is 0, reverse charge applies
            if invoice.vat_total == 0 or invoice.vat_total is None:
                result["requires_reverse_charge"] = True
                result["vat_regime"] = VatRegime.NON_EU_REVERSE_CHARGE
                result["needs_review"] = True
                result["message"] = (
                    f"Leverancier uit {supplier_country} zonder BTW op factuur. "
                    "Je moet zelf BTW aangeven via rooster 87 (inkoop) en 55+59 (verkoop) "
                    "in je Belgische BTW-aangifte."
                )
        
        return result
    
    @staticmethod
    def detect_credit_note(invoice: PurchaseInvoice) -> bool:
        """Detect if this is a credit note."""
        # Check document_type field
        if invoice.document_type == DocumentType.CREDIT_NOTE:
            return True
        
        # Check invoice number patterns
        invoice_num_lower = invoice.invoice_number.lower()
        credit_patterns = ['credit', 'krediet', 'cn-', 'cn_', 'cr-', 'cr_', 'nota']
        if any(pattern in invoice_num_lower for pattern in credit_patterns):
            return True
        
        return False
    
    @staticmethod
    def detect_auto_settled(invoice: PurchaseInvoice) -> bool:
        """Detect if invoice is auto-settled (e.g., Amazon clearing)."""
        if invoice.paid_amount and invoice.total_incl_vat:
            if invoice.paid_amount >= invoice.total_incl_vat:
                return True
        
        if invoice.amount_payable == 0:
            return True
        
        return False
    
    @staticmethod
    def suggest_ledger_account(invoice: PurchaseInvoice, supplier: Supplier, description: Optional[str] = None) -> Optional[str]:
        """
        Suggest ledger account based on keywords in supplier name and description.
        
        Args:
            invoice: PurchaseInvoice
            supplier: Supplier
            description: Optional description text (from invoice lines or notes)
        
        Returns:
            Suggested ledger account code (e.g., "6161") or None
        """
        search_text = f"{supplier.legal_name} {description or ''}".lower()

        # Check each ledger account's keywords (skip the empty default bucket).
        for account_code, keywords in LEDGER_ACCOUNT_KEYWORDS.items():
            if account_code == '619':  # default fallback bucket has empty keywords
                continue
            if any(keyword in search_text for keyword in keywords):
                return account_code

        # Default fallback — Andere diensten en diverse kosten
        return '619'
    
    @staticmethod
    def calculate_amount_payable(invoice: PurchaseInvoice) -> Decimal:
        """Calculate amount payable (total_incl_vat - paid_amount)."""
        total = Decimal(str(invoice.total_incl_vat))
        paid = Decimal(str(invoice.paid_amount or 0))
        return total - paid
    
    @staticmethod
    def apply_supplier_defaults(invoice: PurchaseInvoice, supplier: Supplier) -> list:
        """Pas de onthouden boekingsregel van de leverancier toe (booking-memory).

        Geleerd uit eerdere boekingen, dus betrouwbaarder dan keyword-heuristiek.
        Overschrijft de suggestie voor rekening, aftrek% en BTW-regime, en
        vlagt privé-leveranciers voor review.
        """
        warnings = []
        if getattr(supplier, "is_private", False):
            invoice.needs_review = True
            warnings.append(
                "Prive-leverancier (%s) - normaal uitsluiten uit de boekhouding." % supplier.legal_name
            )
        acct = getattr(supplier, "default_ledger_account", None)
        if acct:
            invoice.suggested_ledger_account = acct
        ded = getattr(supplier, "default_vat_deductibility_pct", None)
        if ded is not None:
            invoice.vat_deductibility_pct = ded
        regime = getattr(supplier, "default_vat_regime", None)
        if regime:
            try:
                invoice.vat_regime = VatRegime(regime)
            except ValueError:
                pass
            if regime in ("reverse_charge", "non_eu_reverse_charge"):
                invoice.requires_reverse_charge = True
                invoice.is_non_eu_supplier = (regime == "non_eu_reverse_charge")
        return warnings

    @staticmethod
    def validate_invoice(invoice: PurchaseInvoice, supplier: Supplier, db) -> list:
        """Kwaliteitscontrole: junk-/balanscheck + duplicaatdetectie.

        Zet needs_review (blokkeert niet, verwijdert niet) zodat twijfelgevallen
        in de review-inbox belanden i.p.v. blind geboekt te worden.
        """
        warnings = []
        excl = Decimal(str(invoice.amount_excl_vat or invoice.subtotal_excl_vat or 0))
        vat = Decimal(str(invoice.vat_total or 0))
        total = Decimal(str(invoice.total_incl_vat or 0))
        if excl == 0 and vat == 0 and total == 0:
            invoice.needs_review = True
            warnings.append("Lege factuur (alle bedragen 0) - controleer of dit een echte kost is.")
        elif abs(total - (excl + vat)) > Decimal("0.05"):
            invoice.needs_review = True
            warnings.append(
                "Totaal (%s) klopt niet met excl (%s) + btw (%s) - mogelijk verkeerd ingelezen." % (total, excl, vat)
            )
        if invoice.invoice_number:
            dup = (
                db.query(PurchaseInvoice)
                .filter(
                    PurchaseInvoice.issuer_id == invoice.issuer_id,
                    PurchaseInvoice.supplier_id == invoice.supplier_id,
                    PurchaseInvoice.invoice_number == invoice.invoice_number,
                    PurchaseInvoice.id != invoice.id,
                )
                .first()
            )
            if dup is not None:
                invoice.needs_review = True
                warnings.append("Mogelijk duplicaat: zelfde leverancier en factuurnummer bestaat al.")
        return warnings

    @staticmethod
    def process_invoice(invoice: PurchaseInvoice, supplier: Supplier) -> Dict[str, Any]:
        """
        Process invoice with all business logic.
        
        Returns:
            Dict with processing results and any warnings
        """
        warnings = []
        
        # Detect reverse charge
        reverse_charge_result = InvoiceProcessingService.detect_reverse_charge(invoice, supplier)
        if reverse_charge_result["requires_reverse_charge"]:
            invoice.requires_reverse_charge = True
            invoice.vat_regime = reverse_charge_result["vat_regime"]
            invoice.is_non_eu_supplier = reverse_charge_result["is_non_eu"]
            invoice.needs_review = True
            if reverse_charge_result["message"]:
                warnings.append(reverse_charge_result["message"])
        
        # Detect credit note
        if InvoiceProcessingService.detect_credit_note(invoice):
            invoice.document_type = DocumentType.CREDIT_NOTE
            # Note: Amounts should be stored as negative or use a sign field
        
        # Detect auto-settled
        if InvoiceProcessingService.detect_auto_settled(invoice):
            invoice.payment_status = PaymentStatus.AUTO_SETTLED
        
        # Calculate amount payable
        invoice.amount_payable = InvoiceProcessingService.calculate_amount_payable(invoice)
        
        # Sync amount_excl_vat with subtotal_excl_vat for backward compatibility
        if invoice.amount_excl_vat == 0 and invoice.subtotal_excl_vat != 0:
            invoice.amount_excl_vat = invoice.subtotal_excl_vat
        
        # Suggest ledger account if not set
        if not invoice.suggested_ledger_account:
            invoice.suggested_ledger_account = InvoiceProcessingService.suggest_ledger_account(
                invoice, supplier
            )
        
        # Leverancier-boekingsregel wint (geleerd uit eerdere boekingen)
        warnings.extend(InvoiceProcessingService.apply_supplier_defaults(invoice, supplier))

        return {
            "processed": True,
            "warnings": warnings,
            "requires_review": invoice.needs_review,
        }


invoice_processing_service = InvoiceProcessingService()
