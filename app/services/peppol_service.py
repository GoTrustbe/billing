"""Peppol UBL 2.1 XML generation service."""
from datetime import datetime
from decimal import Decimal
from lxml import etree
from typing import Optional, Tuple, Dict, Any
from sqlalchemy.orm import Session

from app.db.models import Invoice, Issuer, Customer, InvoiceType, InvoiceStatus, InvoiceLine, InvoiceSourceType, CustomerType
from app.services.storage_service import storage_service
from app.core.logging import logger

# Safe parser for incoming UBL XML — disables external entities, network
# access, and huge-tree expansion. Used when parsing inbound documents
# (XXE / billion-laughs defence).
_SAFE_XML_PARSER = etree.XMLParser(
    resolve_entities=False, no_network=True, huge_tree=False
)


class PeppolValidationError(Exception):
    """Raised when Peppol XML validation fails."""
    pass


class PeppolService:
    """Service for generating Peppol BIS Billing 3 (UBL 2.1) XML."""
    
    NAMESPACES = {
        "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
        "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
        "ccts": "urn:un:unece:uncefact:documentation:2",
        "ext": "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2",
        "qdt": "urn:oasis:names:specification:ubl:schema:xsd:QualifiedDatatypes-2",
        "udt": "urn:un:unece:uncefact:data:specification:UnqualifiedDataTypesSchemaModule:2",
        "xsi": "http://www.w3.org/2001/XMLSchema-instance",
    }
    
    def generate_ubl_xml(
        self,
        invoice: Invoice,
        issuer: Issuer,
        customer: Customer,
        original_invoice: Optional[Invoice] = None
    ) -> bytes:
        """
        Generate Peppol BIS Billing 3 UBL 2.1 XML.
        
        Args:
            invoice: Invoice or Credit Note to generate XML for
            issuer: Issuer (supplier)
            customer: Customer (buyer)
            original_invoice: Original invoice (required for credit notes)
        
        Returns:
            XML content as bytes
        """
        root = etree.Element(
            "{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice",
            nsmap=self.NAMESPACES
        )
        
        # Determine if this is a credit note
        is_credit_note = invoice.type.value == "CREDIT_NOTE"
        
        # UBL Version
        self._add_element(root, "cbc:UBLVersionID", "2.1")
        self._add_element(root, "cbc:CustomizationID", "urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0")
        self._add_element(root, "cbc:ProfileID", "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0")
        
        # Invoice Number (BT-1) - REQUIRED, must not be empty (BR-02, R008)
        # Use invoice_number if available, otherwise fallback to platform_invoice_number or id
        invoice_id_value = invoice.invoice_number or invoice.platform_invoice_number or invoice.id
        if not invoice_id_value or not str(invoice_id_value).strip():
            raise PeppolValidationError("Invoice number (BT-1) is required and cannot be empty. Please issue the invoice first.")
        self._add_element(root, "cbc:ID", str(invoice_id_value).strip())
        
        self._add_element(root, "cbc:IssueDate", invoice.issue_date.strftime("%Y-%m-%d") if invoice.issue_date else datetime.now().strftime("%Y-%m-%d"))
        if invoice.due_date:
            self._add_element(root, "cbc:DueDate", invoice.due_date.strftime("%Y-%m-%d"))
        
        # InvoiceTypeCode: 380 for invoice, 381 for credit note
        invoice_type_code = "381" if is_credit_note else "380"
        self._add_element(root, "cbc:InvoiceTypeCode", invoice_type_code)
        
        # Note: MUST be directly after InvoiceTypeCode and before DocumentCurrencyCode (UBL 2.1 sequence)
        # NO xml:lang attribute allowed (Maventa XSD is strict)
        if invoice.platform_code:
            note_text = f"Platform: {invoice.platform_code}, Channel: {invoice.channel}"
            if is_credit_note and invoice.notes:
                # Add credit note reason to note
                if "Creditnota:" in invoice.notes:
                    reason = invoice.notes.split("Creditnota:")[-1].strip()
                    if "\n" in reason:
                        reason = reason.split("\n")[0].strip()
                    note_text = f"{note_text}\nCreditnota: {reason}"
            # Add Note WITHOUT xml:lang attribute (Maventa XSD requirement)
            self._add_element(root, "cbc:Note", note_text)
        
        self._add_element(root, "cbc:DocumentCurrencyCode", invoice.currency)
        
        # Buyer Reference (BT-10) - REQUIRED (R003: PEPPOL-EN16931-R003)
        # Use platform_code as BuyerReference (as requested by user)
        buyer_ref = invoice.platform_code
        if not buyer_ref or not str(buyer_ref).strip():
            # Fallback to customer.external_id if platform_code is not available
            buyer_ref = customer.external_id if hasattr(customer, "external_id") and customer.external_id else None
            if not buyer_ref or not str(buyer_ref).strip():
                raise PeppolValidationError("BuyerReference (BT-10) is required (PEPPOL-EN16931-R003). Please set platform_code on invoice or external_id on customer.")
        self._add_element(root, "cbc:BuyerReference", str(buyer_ref).strip())
        
        # Billing Reference (REQUIRED for credit notes - reference to original invoice)
        if is_credit_note:
            if not original_invoice:
                raise ValueError("original_invoice is required for credit notes")
            
            billing_ref = self._create_element(root, "cac:BillingReference")
            invoice_doc_ref = self._create_element(billing_ref, "cac:InvoiceDocumentReference")
            self._add_element(invoice_doc_ref, "cbc:ID", original_invoice.invoice_number or original_invoice.id)
            if original_invoice.issue_date:
                self._add_element(invoice_doc_ref, "cbc:IssueDate", original_invoice.issue_date.strftime("%Y-%m-%d"))
        
        # Discrepancy Response (recommended for credit notes)
        if is_credit_note and invoice.notes:
            # Extract reason from notes if available
            discrepancy = self._create_element(root, "cac:DiscrepancyResponse")
            # Try to extract reason from notes (format: "Creditnota: REASON")
            reason = invoice.notes
            if "Creditnota:" in invoice.notes:
                reason = invoice.notes.split("Creditnota:")[-1].strip()
                if "\n" in reason:
                    reason = reason.split("\n")[0].strip()
            self._add_element(discrepancy, "cbc:Description", reason)
        
        # Accounting Supplier Party (Issuer)
        supplier_party = self._create_element(root, "cac:AccountingSupplierParty")
        supplier = self._create_element(supplier_party, "cac:Party")
        self._add_party(supplier, issuer, "supplier")
        
        # Accounting Customer Party (Customer)
        customer_party = self._create_element(root, "cac:AccountingCustomerParty")
        buyer = self._create_element(customer_party, "cac:Party")
        self._add_party(buyer, customer, "customer")
        
        # Payment Means (REQUIRED for Peppol BIS Billing 3) - MUST come BEFORE TaxTotal (UBL 2.1 sequence)
        payment_means = self._create_element(root, "cac:PaymentMeans")
        # For credit notes: 30 = Credit transfer (refund), 42 = Settlement
        # Default to 30 for refunds
        payment_means_code = "30"  # Default: Credit transfer (refund)
        # TODO: Could add logic to determine if settlement (42) vs refund (30)
        # For now, always use 30 (refund) for credit notes
        self._add_element(payment_means, "cbc:PaymentMeansCode", payment_means_code)
        
        # Normalize IBAN and BIC
        normalized_iban = self._normalize_iban(issuer.bank_iban) if issuer.bank_iban else None
        normalized_bic = self._normalize_bic(issuer.bank_bic) if issuer.bank_bic else None
        
        if normalized_iban:
            # Full PaymentMeans with PayeeFinancialAccount
            payee_account = self._create_element(payment_means, "cac:PayeeFinancialAccount")
            self._add_element(payee_account, "cbc:ID", normalized_iban)
            
            # Use trade_name or legal_name for account name
            account_name = issuer.trade_name or issuer.legal_name
            if account_name:
                self._add_element(payee_account, "cbc:Name", account_name)
            
            # Financial Institution Branch (BIC) - optional but recommended
            if normalized_bic:
                financial_institution = self._create_element(payee_account, "cac:FinancialInstitutionBranch")
                self._add_element(financial_institution, "cbc:ID", normalized_bic)
        else:
            # Fallback: PaymentMeans without account details but with note
            # For B2B invoices, IBAN should be mandatory, but we allow fallback with warning
            self._add_element(payment_means, "cbc:Note", "Bankgegevens: zie factuur")
            logger.warning(
                f"Invoice {invoice.invoice_number}: No IBAN configured for issuer {issuer.id} ({issuer.legal_name}), "
                f"using fallback PaymentMeans without PayeeFinancialAccount. IBAN is recommended for B2B Peppol invoices.",
                extra={
                    "invoice_id": invoice.id,
                    "invoice_number": invoice.invoice_number,
                    "issuer_id": issuer.id,
                    "issuer_name": issuer.legal_name,
                    "customer_type": getattr(customer, "type", None)
                }
            )
        
        # Payment Terms (optional but recommended) - MUST come BEFORE TaxTotal (UBL 2.1 sequence)
        if invoice.payment_terms_days is not None:
            payment_terms = self._create_element(root, "cac:PaymentTerms")
            if invoice.payment_terms_days == 0:
                self._add_element(payment_terms, "cbc:Note", "Betaling onmiddellijk")
            elif invoice.payment_terms_days == 15:
                self._add_element(payment_terms, "cbc:Note", "Betaling binnen 15 dagen")
            elif invoice.payment_terms_days == 30:
                self._add_element(payment_terms, "cbc:Note", "Betaling binnen 30 dagen")
            elif invoice.payment_terms_days == 60:
                self._add_element(payment_terms, "cbc:Note", "Betaling binnen 60 dagen")
            else:
                self._add_element(payment_terms, "cbc:Note", f"Betaling binnen {invoice.payment_terms_days} dagen")
        
        # Tax Total (negative amounts for credit notes) - MUST come BEFORE LegalMonetaryTotal (UBL 2.1 sequence)
        tax_total = self._create_element(root, "cac:TaxTotal")
        # For credit notes, amounts are already negative in database, so format as-is
        self._add_element(tax_total, "cbc:TaxAmount", self._format_amount(invoice.vat_total), currencyID=invoice.currency)
        
        tax_subtotal = self._create_element(tax_total, "cac:TaxSubtotal")
        self._add_element(tax_subtotal, "cbc:TaxableAmount", self._format_amount(invoice.subtotal_excl_vat), currencyID=invoice.currency)
        self._add_element(tax_subtotal, "cbc:TaxAmount", self._format_amount(invoice.vat_total), currencyID=invoice.currency)
        
        tax_category = self._create_element(tax_subtotal, "cac:TaxCategory")
        self._add_element(tax_category, "cbc:ID", "S")  # Standard rate
        # Use first line VAT rate or default to 21%
        vat_rate = invoice.lines[0].vat_rate * 100 if invoice.lines else Decimal("21.00")
        self._add_element(tax_category, "cbc:Percent", self._format_percent(vat_rate))
        tax_scheme = self._create_element(tax_category, "cac:TaxScheme")
        self._add_element(tax_scheme, "cbc:ID", "VAT")
        
        # Legal Monetary Total - MUST come BEFORE InvoiceLine (UBL 2.1 sequence)
        monetary_total = self._create_element(root, "cac:LegalMonetaryTotal")
        self._add_element(monetary_total, "cbc:LineExtensionAmount", self._format_amount(invoice.subtotal_excl_vat), currencyID=invoice.currency)
        self._add_element(monetary_total, "cbc:TaxExclusiveAmount", self._format_amount(invoice.subtotal_excl_vat), currencyID=invoice.currency)
        self._add_element(monetary_total, "cbc:TaxInclusiveAmount", self._format_amount(invoice.total_incl_vat), currencyID=invoice.currency)
        self._add_element(monetary_total, "cbc:PayableAmount", self._format_amount(invoice.total_incl_vat), currencyID=invoice.currency)
        
        # Invoice Lines - MUST come AFTER all total elements (TaxTotal, LegalMonetaryTotal) (UBL 2.1 sequence)
        for line in sorted(invoice.lines, key=lambda x: x.line_no):
            line_elem = self._create_element(root, "cac:InvoiceLine")
            self._add_element(line_elem, "cbc:ID", str(line.line_no))
            
            # For credit notes: use positive quantity, negative amounts (safer approach)
            if is_credit_note:
                # Use absolute value for quantity (positive)
                quantity = abs(line.quantity)
                self._add_element(line_elem, "cbc:InvoicedQuantity", self._format_quantity(quantity), unitCode="C62")
            else:
                self._add_element(line_elem, "cbc:InvoicedQuantity", self._format_quantity(line.quantity), unitCode="C62")
            
            # LineExtensionAmount (negative for credit notes, already in database)
            self._add_element(line_elem, "cbc:LineExtensionAmount", self._format_amount(line.line_total_excl_vat), currencyID=invoice.currency)
            
            # Item
            item = self._create_element(line_elem, "cac:Item")
            self._add_element(item, "cbc:Description", line.description)
            # Use product_code or description for Name, never empty
            item_name = line.product_code if line.product_code else line.description
            if item_name:
                self._add_element(item, "cbc:Name", item_name)
            
            # ClassifiedTaxCategory in Item (REQUIRED for Peppol)
            classified_tax = self._create_element(item, "cac:ClassifiedTaxCategory")
            self._add_element(classified_tax, "cbc:ID", "S")  # Standard rate
            self._add_element(classified_tax, "cbc:Percent", self._format_percent(line.vat_rate * 100))
            item_tax_scheme = self._create_element(classified_tax, "cac:TaxScheme")
            self._add_element(item_tax_scheme, "cbc:ID", "VAT")
            
            # Price (negative for credit notes, already in database)
            price = self._create_element(line_elem, "cac:Price")
            self._add_element(price, "cbc:PriceAmount", self._format_amount(line.unit_price_excl_vat), currencyID=invoice.currency)
        
        # Validate before returning
        self._validate_peppol_xml(root, invoice, issuer, customer)
        
        # Generate XML
        xml_bytes = etree.tostring(
            root,
            encoding="UTF-8",
            xml_declaration=True,
            pretty_print=True
        )
        
        logger.info(f"Generated Peppol UBL XML for invoice {invoice.invoice_number}")
        
        return xml_bytes
    
    def _create_element(self, parent, tag, **attributes):
        """Create element with namespace support (returns element, no text)."""
        if ":" in tag:
            prefix, local_name = tag.split(":", 1)
            namespace_uri = self.NAMESPACES.get(prefix)
            if namespace_uri:
                qname = etree.QName(namespace_uri, local_name)
                return etree.SubElement(parent, qname, **attributes)
            else:
                raise ValueError(f"Unknown namespace prefix: {prefix} in tag {tag}")
        else:
            return etree.SubElement(parent, tag, **attributes)
    
    def _add_element(self, parent, tag, text=None, **attributes):
        """Add element to XML tree with namespace support. Only adds if text is not empty."""
        elem = self._create_element(parent, tag, **attributes)
        if text is not None and str(text).strip():
            elem.text = str(text)
        return elem
    
    def _safe_text(self, parent, tag, text, **attributes):
        """Add element only if text is not empty."""
        if text and str(text).strip():
            return self._add_element(parent, tag, text, **attributes)
        return None
    
    def _get_peppol_endpoint(self, entity) -> Optional[Tuple[str, str]]:
        """
        Get Peppol endpoint (scheme, identifier) from entity.
        
        Returns:
            Tuple of (scheme, identifier) or None
        """
        # First try peppol_participant_id
        if hasattr(entity, "peppol_participant_id") and entity.peppol_participant_id:
            if ":" in entity.peppol_participant_id:
                scheme, identifier = entity.peppol_participant_id.split(":", 1)
                return (scheme, identifier)
            else:
                # Default to 0208 (GLN) if no scheme provided
                return ("0208", entity.peppol_participant_id)
        
        # Fallback: derive from VAT number (for Belgium)
        if hasattr(entity, "vat_number") and entity.vat_number:
            vat = self._format_vat_number(entity.vat_number)
            if vat.startswith("BE"):
                return ("0208", vat)
        
        return None
    
    def _format_vat_number(self, vat_number: str) -> str:
        """Format VAT number (remove spaces, ensure uppercase)."""
        return vat_number.replace(" ", "").replace("-", "").upper()
    
    def _add_party(self, party_elem, entity, role):
        """Add party (supplier/customer) information with proper Peppol structure."""
        # EndpointID (REQUIRED for Peppol routing) - must be cbc:EndpointID directly under Party
        endpoint_info = self._get_peppol_endpoint(entity)
        if endpoint_info:
            scheme, identifier = endpoint_info
            self._add_element(party_elem, "cbc:EndpointID", identifier, schemeID=scheme)
        else:
            # If no endpoint available, try to derive from VAT
            if hasattr(entity, "vat_number") and entity.vat_number:
                vat = self._format_vat_number(entity.vat_number)
                if vat.startswith("BE"):
                    self._add_element(party_elem, "cbc:EndpointID", vat, schemeID="0208")
                else:
                    # For non-BE, we need the country code scheme
                    country_code = vat[:2] if len(vat) >= 2 else "BE"
                    # Map country to scheme (0208 for GLN, 0106 for DUNS, etc.)
                    # Default to 0208 for most EU countries
                    self._add_element(party_elem, "cbc:EndpointID", vat, schemeID="0208")
            else:
                logger.warning(f"Party {role} has no EndpointID or VAT number - Peppol routing may fail")
        
        # Party Name
        party_name = self._create_element(party_elem, "cac:PartyName")
        name = entity.legal_name if hasattr(entity, "legal_name") and entity.legal_name else (entity.person_name if hasattr(entity, "person_name") else None)
        if name:
            self._add_element(party_name, "cbc:Name", name)
        
        # Postal Address (for delivery/billing)
        postal_address = self._create_element(party_elem, "cac:PostalAddress")
        if hasattr(entity, "address_street") and entity.address_street:
            self._add_element(postal_address, "cbc:StreetName", entity.address_street)
        if hasattr(entity, "address_city") and entity.address_city:
            self._add_element(postal_address, "cbc:CityName", entity.address_city)
        if hasattr(entity, "address_postal_code") and entity.address_postal_code:
            self._add_element(postal_address, "cbc:PostalZone", entity.address_postal_code)
        if hasattr(entity, "address_country_code") and entity.address_country_code:
            country = self._create_element(postal_address, "cac:Country")
            self._add_element(country, "cbc:IdentificationCode", entity.address_country_code)
        
        # Party Tax Scheme (REQUIRED for VAT)
        if hasattr(entity, "vat_number") and entity.vat_number:
            party_tax_scheme = self._create_element(party_elem, "cac:PartyTaxScheme")
            vat = self._format_vat_number(entity.vat_number)
            self._add_element(party_tax_scheme, "cbc:CompanyID", vat)
            tax_scheme = self._create_element(party_tax_scheme, "cac:TaxScheme")
            self._add_element(tax_scheme, "cbc:ID", "VAT")
        
        # Party Legal Entity (REQUIRED for Peppol)
        # IMPORTANT: Order MUST be RegistrationName FIRST, then RegistrationAddress (UBL 2.1 sequence)
        party_legal_entity = self._create_element(party_elem, "cac:PartyLegalEntity")
        
        # RegistrationName MUST come FIRST (before RegistrationAddress)
        name = entity.legal_name if hasattr(entity, "legal_name") and entity.legal_name else (entity.person_name if hasattr(entity, "person_name") else None)
        if name:
            self._add_element(party_legal_entity, "cbc:RegistrationName", name)
        
        # Registration Address (REQUIRED for Peppol) - comes AFTER RegistrationName
        registration_address = self._create_element(party_legal_entity, "cac:RegistrationAddress")
        if hasattr(entity, "address_street") and entity.address_street:
            self._add_element(registration_address, "cbc:StreetName", entity.address_street)
        if hasattr(entity, "address_city") and entity.address_city:
            self._add_element(registration_address, "cbc:CityName", entity.address_city)
        if hasattr(entity, "address_postal_code") and entity.address_postal_code:
            self._add_element(registration_address, "cbc:PostalZone", entity.address_postal_code)
        if hasattr(entity, "address_country_code") and entity.address_country_code:
            country = self._create_element(registration_address, "cac:Country")
            self._add_element(country, "cbc:IdentificationCode", entity.address_country_code)
    
    def _format_amount(self, value: Decimal) -> str:
        """Format amount for XML (always 2 decimals, e.g. 6142.00)."""
        return f"{value:.2f}"
    
    def _format_percent(self, value: Decimal) -> str:
        """Format percentage for XML (always 2 decimals, e.g. 21.00)."""
        return f"{value:.2f}"
    
    def _format_decimal(self, value: Decimal) -> str:
        """Format decimal for XML (always 2 decimals for amounts, use _format_amount instead)."""
        # For backward compatibility, use _format_amount
        return self._format_amount(value)
    
    def _normalize_iban(self, iban: str) -> str:
        """Normalize IBAN: remove spaces, convert to uppercase."""
        if not iban:
            return ""
        return iban.replace(" ", "").replace("-", "").upper()
    
    def _normalize_bic(self, bic: str) -> str:
        """Normalize BIC: remove spaces, convert to uppercase."""
        if not bic:
            return ""
        return bic.replace(" ", "").replace("-", "").upper()
    
    def _safe_add(self, parent, tag, text, **attributes):
        """Add element only if text is not empty."""
        if text and str(text).strip():
            return self._add_element(parent, tag, text, **attributes)
        return None
    
    def _format_quantity(self, quantity: Decimal) -> str:
        """Format quantity for XML."""
        return f"{quantity}"
    
    def _validate_peppol_xml(self, root, invoice: Invoice, issuer: Issuer, customer: Customer):
        """
        Validate Peppol XML structure before returning.
        Raises PeppolValidationError if validation fails.
        """
        errors = []
        is_credit_note = invoice.type.value == "CREDIT_NOTE"
        
        # Check UBLVersionID
        ubl_version = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}UBLVersionID")
        if ubl_version is None or ubl_version.text != "2.1":
            errors.append("PEPPOL_VALIDATION_ERROR: UBLVersionID must be '2.1'")
        
        # Check CustomizationID
        customization = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}CustomizationID")
        expected_customization = "urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0"
        if customization is None or customization.text != expected_customization:
            errors.append(f"PEPPOL_VALIDATION_ERROR: CustomizationID must be '{expected_customization}'")
        
        # Check ProfileID
        profile = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ProfileID")
        expected_profile = "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0"
        if profile is None or profile.text != expected_profile:
            errors.append(f"PEPPOL_VALIDATION_ERROR: ProfileID must be '{expected_profile}'")
        
        # Check Invoice ID (BT-1) - BR-02: must not be empty, R008: no empty elements
        invoice_id = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
        if invoice_id is None:
            errors.append("PEPPOL_VALIDATION_ERROR: Invoice ID (BT-1) is required (BR-02)")
        elif invoice_id.text is None or not invoice_id.text.strip():
            errors.append("PEPPOL_VALIDATION_ERROR: Invoice ID (BT-1) cannot be empty (BR-02, R008)")
        
        # Check InvoiceTypeCode
        invoice_type_code = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}InvoiceTypeCode")
        if invoice_type_code is None:
            errors.append("PEPPOL_VALIDATION_ERROR: InvoiceTypeCode is required")
        elif is_credit_note and invoice_type_code.text != "381":
            errors.append(f"PEPPOL_VALIDATION_ERROR: Credit note must have InvoiceTypeCode='381', got '{invoice_type_code.text}'")
        elif not is_credit_note and invoice_type_code.text != "380":
            errors.append(f"PEPPOL_VALIDATION_ERROR: Invoice must have InvoiceTypeCode='380', got '{invoice_type_code.text}'")
        
        # Check BuyerReference (BT-10) - R003: PEPPOL-EN16931-R003
        buyer_ref = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}BuyerReference")
        if buyer_ref is None:
            errors.append("PEPPOL_VALIDATION_ERROR: BuyerReference (BT-10) is required (PEPPOL-EN16931-R003)")
        elif buyer_ref.text is None or not buyer_ref.text.strip():
            errors.append("PEPPOL_VALIDATION_ERROR: BuyerReference (BT-10) cannot be empty (PEPPOL-EN16931-R003, R008)")
        
        # Check BillingReference for credit notes
        if is_credit_note:
            billing_ref = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}BillingReference")
            if billing_ref is None:
                errors.append("PEPPOL_VALIDATION_ERROR: Credit note must have BillingReference to original invoice")
            else:
                invoice_doc_ref = billing_ref.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}InvoiceDocumentReference")
                if invoice_doc_ref is None:
                    errors.append("PEPPOL_VALIDATION_ERROR: BillingReference must contain InvoiceDocumentReference")
                else:
                    orig_id = invoice_doc_ref.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
                    if orig_id is None or not orig_id.text:
                        errors.append("PEPPOL_VALIDATION_ERROR: InvoiceDocumentReference must contain ID (original invoice number)")
        
        # Check Supplier EndpointID
        supplier_endpoint = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}AccountingSupplierParty//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}EndpointID")
        if supplier_endpoint is None:
            errors.append("PEPPOL_VALIDATION_ERROR: Supplier Party must have EndpointID")
        elif supplier_endpoint.get("schemeID") != "0208":
            errors.append(f"PEPPOL_VALIDATION_ERROR: Supplier EndpointID schemeID must be '0208', got '{supplier_endpoint.get('schemeID')}'")
        
        # Check Customer EndpointID
        customer_endpoint = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}AccountingCustomerParty//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}EndpointID")
        if customer_endpoint is None:
            errors.append("PEPPOL_VALIDATION_ERROR: Customer Party must have EndpointID")
        
        # Check PaymentMeans
        payment_means = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PaymentMeans")
        if payment_means is None:
            errors.append("PEPPOL_VALIDATION_ERROR: PaymentMeans is required")
        else:
            # Check PaymentMeansCode
            payment_code = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}PaymentMeansCode")
            if payment_code is None or payment_code.text != "30":
                errors.append("PEPPOL_VALIDATION_ERROR: PaymentMeansCode must be '30'")
            
            # Check PayeeFinancialAccount if IBAN exists
            if issuer.bank_iban:
                account_id = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PayeeFinancialAccount//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
                if account_id is None:
                    errors.append("PEPPOL_VALIDATION_ERROR: PayeeFinancialAccount/cbc:ID is required when issuer.bank_iban is set")
                elif not account_id.text or not account_id.text.strip():
                    errors.append("PEPPOL_VALIDATION_ERROR: PayeeFinancialAccount/cbc:ID cannot be empty")
        
        # Check ClassifiedTaxCategory in each Item
        items = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}Item")
        for item in items:
            tax_category = item.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}ClassifiedTaxCategory")
            if tax_category is None:
                errors.append("PEPPOL_VALIDATION_ERROR: Item must have ClassifiedTaxCategory")
        
        # Check for empty Name elements
        names = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Name")
        for name_elem in names:
            if name_elem.text is None or not name_elem.text.strip():
                errors.append("PEPPOL_VALIDATION_ERROR: Name element cannot be empty")
        
        if errors:
            error_msg = "; ".join(errors)
            logger.error(f"Invoice {invoice.invoice_number}: {error_msg}")
            raise PeppolValidationError(error_msg)
    
    def save_peppol_xml(
        self,
        invoice: Invoice,
        issuer: Issuer,
        customer: Customer,
        original_invoice: Optional[Invoice] = None
    ) -> str:
        """
        Generate and save Peppol XML.
        
        Args:
            invoice: Invoice or Credit Note
            issuer: Issuer (supplier)
            customer: Customer (buyer)
            original_invoice: Original invoice (required for credit notes)
        
        Returns:
            Storage path
        """
        xml_bytes = self.generate_ubl_xml(invoice, issuer, customer, original_invoice=original_invoice)
        
        year = invoice.issue_date.year if invoice.issue_date else datetime.now().year
        filename = f"peppol_{invoice.invoice_number or invoice.id}.xml"
        
        storage_path = storage_service.save_document(
            invoice.issuer_id,
            xml_bytes,
            filename,
            year=year
        )
        
        return storage_path
    
    def parse_ubl_xml(
        self,
        xml_bytes: bytes,
        db: Session,
        issuer: Issuer
    ) -> Dict[str, Any]:
        """
        Parse UBL 2.1 XML invoice and return data for creating Invoice object.
        
        Args:
            xml_bytes: UBL XML content as bytes
            db: Database session
            issuer: Issuer (the receiver of the invoice)
        
        Returns:
            Dictionary with invoice data and customer data
        """
        try:
            root = etree.fromstring(xml_bytes, _SAFE_XML_PARSER)
        except etree.XMLSyntaxError as e:
            raise PeppolValidationError(f"Invalid XML: {str(e)}")
        
        # Extract invoice number (BT-1)
        invoice_id_elem = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
        invoice_number = invoice_id_elem.text if invoice_id_elem is not None else None
        
        # Extract issue date
        issue_date_elem = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}IssueDate")
        issue_date = None
        if issue_date_elem is not None and issue_date_elem.text:
            try:
                issue_date = datetime.strptime(issue_date_elem.text, "%Y-%m-%d")
            except ValueError:
                pass
        
        # Extract due date
        due_date_elem = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}DueDate")
        due_date = None
        if due_date_elem is not None and due_date_elem.text:
            try:
                due_date = datetime.strptime(due_date_elem.text, "%Y-%m-%d")
            except ValueError:
                pass
        
        # Extract invoice type code (380 = invoice, 381 = credit note)
        invoice_type_code_elem = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}InvoiceTypeCode")
        invoice_type_code = invoice_type_code_elem.text if invoice_type_code_elem is not None else "380"
        is_credit_note = invoice_type_code == "381"
        
        # Extract currency
        currency_elem = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}DocumentCurrencyCode")
        currency = currency_elem.text if currency_elem is not None else "EUR"
        
        # Extract note
        note_elem = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Note")
        notes = note_elem.text if note_elem is not None else None
        
        # Extract buyer reference (BT-10)
        buyer_ref_elem = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}BuyerReference")
        buyer_reference = buyer_ref_elem.text if buyer_ref_elem is not None else None
        
        # Extract AccountingSupplierParty (sender - will become customer in our system)
        supplier_party = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}AccountingSupplierParty")
        supplier_data = self._parse_party(supplier_party) if supplier_party is not None else {}
        
        # Extract AccountingCustomerParty (receiver - should match our issuer)
        customer_party = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}AccountingCustomerParty")
        receiver_data = self._parse_party(customer_party) if customer_party is not None else {}
        
        # Extract totals
        tax_total_elem = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}TaxTotal")
        vat_total = Decimal("0")
        if tax_total_elem is not None:
            tax_amount_elem = tax_total_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}TaxAmount")
            if tax_amount_elem is not None and tax_amount_elem.text:
                try:
                    vat_total = Decimal(tax_amount_elem.text)
                except:
                    pass
        
        legal_monetary_total = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}LegalMonetaryTotal")
        total_incl_vat = Decimal("0")
        subtotal_excl_vat = Decimal("0")
        if legal_monetary_total is not None:
            payable_amount_elem = legal_monetary_total.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}PayableAmount")
            if payable_amount_elem is not None and payable_amount_elem.text:
                try:
                    total_incl_vat = Decimal(payable_amount_elem.text)
                except:
                    pass
            
            line_extension_amount_elem = legal_monetary_total.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}LineExtensionAmount")
            if line_extension_amount_elem is not None and line_extension_amount_elem.text:
                try:
                    subtotal_excl_vat = Decimal(line_extension_amount_elem.text)
                except:
                    pass
        
        # Extract invoice lines
        invoice_lines = []
        line_items = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}InvoiceLine")
        for idx, line_item in enumerate(line_items, start=1):
            line_data = self._parse_invoice_line(line_item, idx)
            if line_data:
                invoice_lines.append(line_data)
        
        # Extract payment terms
        payment_terms_elem = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PaymentTerms")
        payment_terms_days = None
        if payment_terms_elem is not None:
            # Try to extract payment terms from Note or calculate from due date
            if issue_date and due_date:
                payment_terms_days = (due_date - issue_date).days
        
        # Extract billing reference for credit notes
        credit_note_for = None
        if is_credit_note:
            billing_ref = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}BillingReference")
            if billing_ref is not None:
                invoice_doc_ref = billing_ref.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}InvoiceDocumentReference")
                if invoice_doc_ref is not None:
                    original_invoice_id_elem = invoice_doc_ref.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
                    if original_invoice_id_elem is not None:
                        original_invoice_number = original_invoice_id_elem.text
                        # Try to find original invoice
                        original_invoice = db.query(Invoice).filter(
                            Invoice.issuer_id == issuer.id,
                            Invoice.invoice_number == original_invoice_number
                        ).first()
                        if original_invoice:
                            credit_note_for = original_invoice.id
        
        return {
            "invoice_number": invoice_number,
            "platform_invoice_number": buyer_reference,  # Use buyer reference as platform invoice number
            "issue_date": issue_date,
            "due_date": due_date,
            "currency": currency,
            "notes": notes,
            "subtotal_excl_vat": subtotal_excl_vat,
            "vat_total": vat_total,
            "total_incl_vat": total_incl_vat,
            "payment_terms_days": payment_terms_days,
            "is_credit_note": is_credit_note,
            "credit_note_for": credit_note_for,
            "supplier_data": supplier_data,  # Sender (becomes customer in our system)
            "receiver_data": receiver_data,  # Receiver (should match issuer)
            "invoice_lines": invoice_lines
        }
    
    def _parse_party(self, party_elem) -> Dict[str, Any]:
        """Parse party (supplier/customer) information from UBL XML."""
        if party_elem is None:
            return {}
        
        party = party_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}Party")
        if party is None:
            return {}
        
        data = {}
        
        # Extract EndpointID (Peppol ID)
        endpoint_id_elem = party.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}EndpointID")
        if endpoint_id_elem is not None:
            scheme_id = endpoint_id_elem.get("schemeID", "0208")
            identifier = endpoint_id_elem.text
            if identifier:
                data["peppol_participant_id"] = f"{scheme_id}:{identifier}" if scheme_id else identifier
        
        # Extract PartyLegalEntity (for B2B)
        legal_entity = party.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PartyLegalEntity")
        if legal_entity is not None:
            name_elem = legal_entity.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}RegistrationName")
            if name_elem is not None and name_elem.text:
                data["legal_name"] = name_elem.text
            
            # Extract VAT number
            company_id_elem = legal_entity.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}CompanyID")
            if company_id_elem is not None:
                scheme_id = company_id_elem.get("schemeID", "")
                vat_number = company_id_elem.text
                if vat_number:
                    data["vat_number"] = vat_number
        
        # Extract PostalAddress
        postal_address = party.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PostalAddress")
        if postal_address is not None:
            street_elem = postal_address.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}StreetName")
            if street_elem is not None and street_elem.text:
                data["address_street"] = street_elem.text
            
            city_elem = postal_address.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}CityName")
            if city_elem is not None and city_elem.text:
                data["address_city"] = city_elem.text
            
            postal_code_elem = postal_address.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}PostalZone")
            if postal_code_elem is not None and postal_code_elem.text:
                data["address_postal_code"] = postal_code_elem.text
            
            country_elem = postal_address.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Country")
            if country_elem is not None:
                country_code_elem = country_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}IdentificationCode")
                if country_code_elem is not None and country_code_elem.text:
                    data["address_country_code"] = country_code_elem.text
        
        # Extract Contact (for email/phone)
        contact = party.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}Contact")
        if contact is not None:
            email_elem = contact.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ElectronicMail")
            if email_elem is not None and email_elem.text:
                data["email"] = email_elem.text
            
            phone_elem = contact.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Telephone")
            if phone_elem is not None and phone_elem.text:
                data["phone"] = phone_elem.text
        
        return data
    
    def _parse_invoice_line(self, line_elem, line_no: int) -> Optional[Dict[str, Any]]:
        """Parse invoice line item from UBL XML."""
        if line_elem is None:
            return None
        
        # Extract line ID
        line_id_elem = line_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
        line_id = line_id_elem.text if line_id_elem is not None else str(line_no)
        
        # Extract quantity
        quantity_elem = line_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}InvoicedQuantity")
        quantity = Decimal("1")
        if quantity_elem is not None and quantity_elem.text:
            try:
                quantity = Decimal(quantity_elem.text)
            except:
                pass
        
        # Extract unit price
        price_elem = line_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}Price")
        unit_price_excl_vat = Decimal("0")
        if price_elem is not None:
            price_amount_elem = price_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}PriceAmount")
            if price_amount_elem is not None and price_amount_elem.text:
                try:
                    unit_price_excl_vat = Decimal(price_amount_elem.text)
                except:
                    pass
        
        # Extract line total
        line_extension_amount_elem = line_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}LineExtensionAmount")
        line_total = Decimal("0")
        if line_extension_amount_elem is not None and line_extension_amount_elem.text:
            try:
                line_total = Decimal(line_extension_amount_elem.text)
            except:
                pass
        
        # Extract description
        description_elem = line_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Description")
        description = description_elem.text if description_elem is not None else ""
        
        # Extract item name
        item = line_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}Item")
        product_code = ""
        if item is not None:
            name_elem = item.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Name")
            if name_elem is not None and name_elem.text:
                description = name_elem.text if not description else description
            
            sellers_item_id_elem = item.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}SellersItemIdentification")
            if sellers_item_id_elem is not None:
                id_elem = sellers_item_id_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
                if id_elem is not None and id_elem.text:
                    product_code = id_elem.text
        
        # Extract VAT rate
        tax_category = line_elem.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}ClassifiedTaxCategory")
        vat_rate = Decimal("0")
        if tax_category is not None:
            percent_elem = tax_category.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Percent")
            if percent_elem is not None and percent_elem.text:
                try:
                    vat_rate = Decimal(percent_elem.text) / 100
                except:
                    pass
        
        return {
            "line_no": line_no,
            "description": description,
            "product_code": product_code,
            "quantity": quantity,
            "unit_price_excl_vat": unit_price_excl_vat,
            "vat_rate": vat_rate,
            "line_total_excl_vat": line_total
        }


peppol_service = PeppolService()
