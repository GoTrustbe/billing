"""Tests for Peppol XML generation service."""
import pytest
from decimal import Decimal
from datetime import date, datetime
from lxml import etree

from app.services.peppol_service import PeppolService, PeppolValidationError
from app.db.models import Invoice, InvoiceLine, InvoiceStatus, InvoiceType, Issuer, Customer, CustomerType


@pytest.fixture
def sample_issuer():
    """Create sample issuer."""
    return Issuer(
        id="issuer-1",
        legal_name="Test Company BV",
        trade_name="TestCo",
        address_street="Teststraat 123",
        address_city="Brussel",
        address_postal_code="1000",
        address_country_code="BE",
        vat_number="BE0123456789",
        bank_iban="BE68539007547034",
        bank_bic="KREDBEBB",
        bank_name="KBC Bank",
        peppol_participant_id="0208:BE0123456789",
        peppol_endpoint_id="0208:BE0123456789"
    )


@pytest.fixture
def sample_customer():
    """Create sample customer."""
    return Customer(
        id="customer-1",
        issuer_id="issuer-1",
        type=CustomerType.B2B,
        legal_name="Customer Company BV",
        email="customer@example.com",
        address_street="Klantstraat 456",
        address_city="Antwerpen",
        address_postal_code="2000",
        address_country_code="BE",
        vat_number="BE0987654321",
        peppol_participant_id="0208:BE0987654321",
        peppol_endpoint_id="0208:BE0987654321"
    )


@pytest.fixture
def sample_invoice(sample_issuer, sample_customer):
    """Create sample invoice."""
    invoice = Invoice(
        id="invoice-1",
        issuer_id="issuer-1",
        customer_id="customer-1",
        type=InvoiceType.INVOICE,
        status=InvoiceStatus.ISSUED,
        invoice_number="TEST-2025-000001",
        issue_date=date(2025, 1, 15),
        due_date=date(2025, 2, 14),
        currency="EUR",
        platform_code="TEST",
        channel="API",
        subtotal_excl_vat=Decimal("100.00"),
        vat_total=Decimal("21.00"),
        total_incl_vat=Decimal("121.00"),
        payment_terms_days=30
    )
    
    invoice.lines = [
        InvoiceLine(
            id="line-1",
            invoice_id="invoice-1",
            line_no=1,
            description="Test Product",
            quantity=Decimal("1"),
            unit_price_excl_vat=Decimal("100.00"),
            vat_rate=Decimal("0.21"),
            vat_amount=Decimal("21.00"),
            line_total_excl_vat=Decimal("100.00"),
            line_total_incl_vat=Decimal("121.00"),
            product_code="PROD-001"
        )
    ]
    
    return invoice


@pytest.fixture
def peppol_service():
    """Create Peppol service instance."""
    return PeppolService()


def test_ubl_version_id(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that UBLVersionID is 2.1."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    ubl_version = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}UBLVersionID")
    assert ubl_version is not None
    assert ubl_version.text == "2.1"


def test_customization_id(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that CustomizationID is correct."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    customization = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}CustomizationID")
    assert customization is not None
    assert customization.text == "urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0"


def test_profile_id(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that ProfileID is correct."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    profile = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ProfileID")
    assert profile is not None
    assert profile.text == "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0"


def test_supplier_endpoint_id(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that supplier has EndpointID."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    supplier_party = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}AccountingSupplierParty")
    assert supplier_party is not None
    
    endpoint = supplier_party.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}EndpointID")
    assert endpoint is not None
    assert endpoint.get("schemeID") == "0208"
    assert endpoint.text == "BE0123456789"


def test_customer_endpoint_id(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that customer has EndpointID."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    customer_party = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}AccountingCustomerParty")
    assert customer_party is not None
    
    endpoint = customer_party.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}EndpointID")
    assert endpoint is not None
    assert endpoint.get("schemeID") == "0208"
    assert endpoint.text == "BE0987654321"


def test_payment_means(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that PaymentMeans is present with IBAN and BIC."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    payment_means = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PaymentMeans")
    assert payment_means is not None
    
    payment_code = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}PaymentMeansCode")
    assert payment_code is not None
    assert payment_code.text == "30"
    
    # When issuer.bank_iban exists, PayeeFinancialAccount must be present
    account_id = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PayeeFinancialAccount//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
    assert account_id is not None, "PayeeFinancialAccount/cbc:ID must be present when issuer.bank_iban is set"
    # IBAN should be normalized (no spaces, uppercase)
    assert account_id.text == "BE68539007547034"
    
    account_name = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PayeeFinancialAccount//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Name")
    assert account_name is not None
    assert account_name.text in ["TestCo", "Test Company BV"]  # trade_name or legal_name
    
    bic = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PayeeFinancialAccount//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}FinancialInstitutionBranch//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
    assert bic is not None
    # BIC should be normalized (no spaces, uppercase)
    assert bic.text == "KREDBEBB"


def test_paymentmeans_iban_normalization(peppol_service, sample_invoice, sample_customer):
    """Test that IBAN is normalized (spaces removed, uppercase)."""
    issuer_with_spaces = Issuer(
        id="issuer-iban-test",
        legal_name="Test Company BV",
        trade_name="TestCo",
        address_street="Teststraat 123",
        address_city="Brussel",
        address_postal_code="1000",
        address_country_code="BE",
        vat_number="BE0123456789",
        bank_iban="BE68 5390 0754 7034",  # IBAN with spaces
        bank_bic="kred bebb",  # BIC with spaces and lowercase
        peppol_participant_id="0208:BE0123456789"
    )
    
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, issuer_with_spaces, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    payment_means = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PaymentMeans")
    account_id = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PayeeFinancialAccount//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
    assert account_id.text == "BE68539007547034", "IBAN should be normalized (no spaces, uppercase)"
    
    bic = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PayeeFinancialAccount//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}FinancialInstitutionBranch//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
    assert bic.text == "KREDBEBB", "BIC should be normalized (no spaces, uppercase)"


def test_classified_tax_category_in_item(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that each Item has ClassifiedTaxCategory."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    items = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}Item")
    assert len(items) > 0
    
    for item in items:
        tax_category = item.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}ClassifiedTaxCategory")
        assert tax_category is not None, "Item must have ClassifiedTaxCategory"
        
        tax_id = tax_category.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
        assert tax_id is not None
        assert tax_id.text == "S"
        
        tax_percent = tax_category.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Percent")
        assert tax_percent is not None
        assert tax_percent.text == "21.00", f"Percent must have 2 decimals, got {tax_percent.text}"
        # Verify it ends with .00
        assert tax_percent.text.endswith(".00"), f"Percent must end with .00, got {tax_percent.text}"
        
        tax_scheme = tax_category.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}TaxScheme//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
        assert tax_scheme is not None
        assert tax_scheme.text == "VAT"


def test_no_empty_name_elements(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that no Name elements are empty."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    names = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Name")
    for name_elem in names:
        assert name_elem.text is not None, "Name element cannot be None"
        assert name_elem.text.strip() != "", "Name element cannot be empty"


def test_payment_terms(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that PaymentTerms is present when payment_terms_days is set."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    payment_terms = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PaymentTerms")
    assert payment_terms is not None
    
    note = payment_terms.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Note")
    assert note is not None
    assert "30" in note.text


def test_party_tax_scheme(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that PartyTaxScheme is present with VAT."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    # Check supplier
    supplier_party = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}AccountingSupplierParty")
    tax_scheme = supplier_party.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PartyTaxScheme")
    assert tax_scheme is not None
    
    company_id = tax_scheme.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}CompanyID")
    assert company_id is not None
    assert company_id.text == "BE0123456789"
    
    tax_scheme_id = tax_scheme.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}TaxScheme//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
    assert tax_scheme_id is not None
    assert tax_scheme_id.text == "VAT"


def test_party_legal_entity(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that PartyLegalEntity is present with RegistrationAddress and RegistrationName."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    supplier_party = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}AccountingSupplierParty")
    legal_entity = supplier_party.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PartyLegalEntity")
    assert legal_entity is not None
    
    registration_address = legal_entity.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}RegistrationAddress")
    assert registration_address is not None
    
    registration_name = legal_entity.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}RegistrationName")
    assert registration_name is not None
    assert registration_name.text == "Test Company BV"
    
    # Verify order: RegistrationName must come before RegistrationAddress
    legal_entity_children = list(legal_entity)
    name_idx = None
    address_idx = None
    for i, child in enumerate(legal_entity_children):
        tag = etree.QName(child.tag).localname
        if tag == "RegistrationName":
            name_idx = i
        elif tag == "RegistrationAddress":
            address_idx = i
    
    if name_idx is not None and address_idx is not None:
        assert name_idx < address_idx, "RegistrationName must come before RegistrationAddress"


def test_payment_means_fallback_no_iban(peppol_service, sample_invoice, sample_customer):
    """Test PaymentMeans fallback when IBAN is missing."""
    issuer_no_iban = Issuer(
        id="issuer-2",
        legal_name="Test Company BV",
        address_street="Teststraat 123",
        address_city="Brussel",
        address_postal_code="1000",
        address_country_code="BE",
        vat_number="BE0123456789",
        bank_iban=None,  # No IBAN
        bank_bic=None,
        peppol_participant_id="0208:BE0123456789"
    )
    
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, issuer_no_iban, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    payment_means = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PaymentMeans")
    assert payment_means is not None
    
    payment_code = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}PaymentMeansCode")
    assert payment_code is not None
    assert payment_code.text == "30"
    
    # Should NOT have PayeeFinancialAccount when IBAN is missing
    account_id = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PayeeFinancialAccount//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
    assert account_id is None, "PayeeFinancialAccount should not be present when issuer.bank_iban is None"
    
    # Should have note instead of account
    note = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Note")
    assert note is not None


def test_endpoint_id_from_vat_fallback(peppol_service, sample_invoice, sample_customer):
    """Test that EndpointID is derived from VAT if peppol_participant_id is missing."""
    issuer_no_peppol = Issuer(
        id="issuer-3",
        legal_name="Test Company BV",
        address_street="Teststraat 123",
        address_city="Brussel",
        address_postal_code="1000",
        address_country_code="BE",
        vat_number="BE0123456789",
        bank_iban="BE68539007547034",
        peppol_participant_id=None,  # No Peppol ID
        peppol_endpoint_id=None
    )
    
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, issuer_no_peppol, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    supplier_party = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}AccountingSupplierParty")
    endpoint = supplier_party.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}EndpointID")
    assert endpoint is not None
    assert endpoint.get("schemeID") == "0208"
    assert endpoint.text == "BE0123456789"


def test_validation_raises_error_on_missing_endpoint(peppol_service):
    """Test that validation raises error when EndpointID is missing."""
    issuer_no_vat = Issuer(
        id="issuer-4",
        legal_name="Test Company",
        address_street="Teststraat 123",
        address_city="Brussel",
        address_postal_code="1000",
        address_country_code="BE",
        vat_number=None,  # No VAT
        bank_iban="BE68539007547034",
        peppol_participant_id=None,
        peppol_endpoint_id=None
    )
    
    customer_no_vat = Customer(
        id="customer-2",
        issuer_id="issuer-4",
        type=CustomerType.B2B,
        legal_name="Customer",
        address_street="Klantstraat 456",
        address_city="Antwerpen",
        address_postal_code="2000",
        address_country_code="BE",
        vat_number=None,
        peppol_participant_id=None,
        peppol_endpoint_id=None
    )
    
    invoice = Invoice(
        id="invoice-2",
        issuer_id="issuer-4",
        customer_id="customer-2",
        type=InvoiceType.INVOICE,
        status=InvoiceStatus.ISSUED,
        invoice_number="TEST-2025-000002",
        issue_date=date(2025, 1, 15),
        currency="EUR",
        platform_code="TEST",
        subtotal_excl_vat=Decimal("100.00"),
        vat_total=Decimal("21.00"),
        total_incl_vat=Decimal("121.00")
    )
    
    invoice.lines = [
        InvoiceLine(
            id="line-2",
            invoice_id="invoice-2",
            line_no=1,
            description="Test",
            quantity=Decimal("1"),
            unit_price_excl_vat=Decimal("100.00"),
            vat_rate=Decimal("0.21"),
            vat_amount=Decimal("21.00"),
            line_total_excl_vat=Decimal("100.00"),
            line_total_incl_vat=Decimal("121.00"),
            product_code="PROD-001"
        )
    ]
    
    # Should raise validation error
    with pytest.raises(PeppolValidationError) as exc_info:
        peppol_service.generate_ubl_xml(invoice, issuer_no_vat, customer_no_vat)
    
    assert "EndpointID" in str(exc_info.value)


def test_item_name_uses_product_code_or_description(peppol_service, sample_issuer, sample_customer):
    """Test that Item Name uses product_code or falls back to description."""
    invoice = Invoice(
        id="invoice-3",
        issuer_id="issuer-1",
        customer_id="customer-1",
        type=InvoiceType.INVOICE,
        status=InvoiceStatus.ISSUED,
        invoice_number="TEST-2025-000003",
        issue_date=date(2025, 1, 15),
        currency="EUR",
        platform_code="TEST",
        subtotal_excl_vat=Decimal("100.00"),
        vat_total=Decimal("21.00"),
        total_incl_vat=Decimal("121.00")
    )
    
    invoice.lines = [
        InvoiceLine(
            id="line-3",
            invoice_id="invoice-3",
            line_no=1,
            description="Test Product Description",
            quantity=Decimal("1"),
            unit_price_excl_vat=Decimal("100.00"),
            vat_rate=Decimal("0.21"),
            vat_amount=Decimal("21.00"),
            line_total_excl_vat=Decimal("100.00"),
            line_total_incl_vat=Decimal("121.00"),
            product_code="PROD-001"  # Has product_code
        ),
        InvoiceLine(
            id="line-4",
            invoice_id="invoice-3",
            line_no=2,
            description="Another Product",  # No product_code
            quantity=Decimal("1"),
            unit_price_excl_vat=Decimal("50.00"),
            vat_rate=Decimal("0.21"),
            vat_amount=Decimal("10.50"),
            line_total_excl_vat=Decimal("50.00"),
            line_total_incl_vat=Decimal("60.50"),
            product_code=None
        )
    ]
    
    xml_bytes = peppol_service.generate_ubl_xml(invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    items = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}Item")
    assert len(items) == 2
    
    # First item should use product_code
    name1 = items[0].find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Name")
    assert name1 is not None
    assert name1.text == "PROD-001"
    
    # Second item should use description
    name2 = items[1].find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Name")
    assert name2 is not None
    assert name2.text == "Another Product"


def test_amount_formatting_always_two_decimals(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that all amount fields always have 2 decimals (e.g. 6142.00)."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    # Check TaxAmount
    tax_amounts = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}TaxAmount")
    for tax_amount in tax_amounts:
        if tax_amount.text:
            assert "." in tax_amount.text, f"TaxAmount should have decimal point: {tax_amount.text}"
            assert tax_amount.text.split(".")[1] == "00", f"TaxAmount should end with .00: {tax_amount.text}"
    
    # Check LineExtensionAmount
    line_amounts = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}LineExtensionAmount")
    for line_amount in line_amounts:
        if line_amount.text:
            assert "." in line_amount.text, f"LineExtensionAmount should have decimal point: {line_amount.text}"
            assert line_amount.text.split(".")[1] == "00", f"LineExtensionAmount should end with .00: {line_amount.text}"
    
    # Check PriceAmount
    price_amounts = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}PriceAmount")
    for price_amount in price_amounts:
        if price_amount.text:
            assert "." in price_amount.text, f"PriceAmount should have decimal point: {price_amount.text}"
            assert price_amount.text.split(".")[1] == "00", f"PriceAmount should end with .00: {price_amount.text}"
    
    # Check LegalMonetaryTotal amounts
    monetary_total = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}LegalMonetaryTotal")
    payable_amount = monetary_total.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}PayableAmount")
    assert payable_amount is not None
    assert payable_amount.text.endswith(".00"), f"PayableAmount should end with .00: {payable_amount.text}"


def test_percent_formatting_always_two_decimals(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that VAT Percent always has 2 decimals (e.g. 21.00)."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    # Check Percent in TaxCategory
    tax_percents = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Percent")
    for percent in tax_percents:
        if percent.text:
            assert "." in percent.text, f"Percent should have decimal point: {percent.text}"
            assert percent.text.split(".")[1] == "00", f"Percent should end with .00: {percent.text}"


def test_paymentmeans_contains_iban_when_present(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that PaymentMeans contains PayeeFinancialAccount with IBAN when issuer.bank_iban is set."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    payment_means = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PaymentMeans")
    assert payment_means is not None
    
    # PaymentMeansCode must be 30
    payment_code = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}PaymentMeansCode")
    assert payment_code is not None
    assert payment_code.text == "30"
    
    # PayeeFinancialAccount must exist
    payee_account = payment_means.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PayeeFinancialAccount")
    assert payee_account is not None, "PayeeFinancialAccount must be present when issuer.bank_iban is set"
    
    # IBAN must be in cbc:ID
    account_id = payee_account.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
    assert account_id is not None
    assert account_id.text == "BE68539007547034"
    
    # Name must be present
    account_name = payee_account.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Name")
    assert account_name is not None
    assert account_name.text in ["TestCo", "Test Company BV"]
    
    # BIC must be in FinancialInstitutionBranch if present
    if sample_issuer.bank_bic:
        bic = payee_account.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}FinancialInstitutionBranch//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
        assert bic is not None
        assert bic.text == "KREDBEBB"


def test_no_empty_name_elements(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that no Name elements are empty in the generated XML."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    # Find all Name elements
    names = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Name")
    for name_elem in names:
        assert name_elem.text is not None, f"Name element should not be None: {etree.tostring(name_elem)}"
        assert name_elem.text.strip() != "", f"Name element should not be empty: {etree.tostring(name_elem)}"


def test_decimals_two_places(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that all amount and percent fields have exactly 2 decimal places."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    # Check TaxableAmount
    taxable_amounts = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}TaxableAmount")
    for amount in taxable_amounts:
        if amount.text:
            parts = amount.text.split(".")
            assert len(parts) == 2, f"TaxableAmount should have decimal point: {amount.text}"
            assert len(parts[1]) == 2, f"TaxableAmount should have 2 decimals: {amount.text}"
    
    # Check LineExtensionAmount
    line_amounts = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}LineExtensionAmount")
    for amount in line_amounts:
        if amount.text:
            parts = amount.text.split(".")
            assert len(parts) == 2, f"LineExtensionAmount should have decimal point: {amount.text}"
            assert len(parts[1]) == 2, f"LineExtensionAmount should have 2 decimals: {amount.text}"
    
    # Check PriceAmount
    price_amounts = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}PriceAmount")
    for amount in price_amounts:
        if amount.text:
            parts = amount.text.split(".")
            assert len(parts) == 2, f"PriceAmount should have decimal point: {amount.text}"
            assert len(parts[1]) == 2, f"PriceAmount should have 2 decimals: {amount.text}"
    
    # Check PayableAmount
    payable_amounts = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}PayableAmount")
    for amount in payable_amounts:
        if amount.text:
            parts = amount.text.split(".")
            assert len(parts) == 2, f"PayableAmount should have decimal point: {amount.text}"
            assert len(parts[1]) == 2, f"PayableAmount should have 2 decimals: {amount.text}"
    
    # Check Percent
    percents = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Percent")
    for percent in percents:
        if percent.text:
            parts = percent.text.split(".")
            assert len(parts) == 2, f"Percent should have decimal point: {percent.text}"
            assert len(parts[1]) == 2, f"Percent should have 2 decimals: {percent.text}"


def test_note_order_after_invoice_type_code(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that cbc:Note comes directly after cbc:InvoiceTypeCode and before cbc:DocumentCurrencyCode."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    # Get direct children of Invoice root in order
    invoice_children = list(root)
    
    # Find positions
    invoice_type_code_idx = None
    note_idx = None
    document_currency_code_idx = None
    
    for i, child in enumerate(invoice_children):
        tag = etree.QName(child.tag).localname
        if tag == "InvoiceTypeCode":
            invoice_type_code_idx = i
        elif tag == "Note":
            note_idx = i
        elif tag == "DocumentCurrencyCode":
            document_currency_code_idx = i
    
    # If Note exists, it must be after InvoiceTypeCode and before DocumentCurrencyCode
    if note_idx is not None:
        assert invoice_type_code_idx is not None, "InvoiceTypeCode must exist"
        assert document_currency_code_idx is not None, "DocumentCurrencyCode must exist"
        assert note_idx > invoice_type_code_idx, f"Note (index {note_idx}) must come AFTER InvoiceTypeCode (index {invoice_type_code_idx})"
        assert note_idx < document_currency_code_idx, f"Note (index {note_idx}) must come BEFORE DocumentCurrencyCode (index {document_currency_code_idx})"


def test_note_no_xml_lang_attribute(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that cbc:Note has no xml:lang attribute (Maventa XSD requirement)."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    # Find all Note elements
    notes = root.findall(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Note")
    
    for note in notes:
        # Check for xml:lang attribute (namespace: http://www.w3.org/XML/1998/namespace)
        xml_lang = note.get("{http://www.w3.org/XML/1998/namespace}lang")
        assert xml_lang is None, f"Note element should not have xml:lang attribute, but found: {xml_lang}. Element: {etree.tostring(note)}"
        
        # Also check for lang attribute without namespace (shouldn't exist either)
        lang = note.get("lang")
        assert lang is None, f"Note element should not have lang attribute, but found: {lang}. Element: {etree.tostring(note)}"


def test_party_legal_entity_registration_name_before_address(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that in PartyLegalEntity, RegistrationName comes before RegistrationAddress (UBL 2.1 sequence)."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    # Check supplier PartyLegalEntity
    supplier_party = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}AccountingSupplierParty")
    supplier_legal_entity = supplier_party.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PartyLegalEntity")
    
    # Get direct children of PartyLegalEntity in order
    legal_entity_children = list(supplier_legal_entity)
    
    registration_name_idx = None
    registration_address_idx = None
    
    for i, child in enumerate(legal_entity_children):
        tag = etree.QName(child.tag).localname
        if tag == "RegistrationName":
            registration_name_idx = i
        elif tag == "RegistrationAddress":
            registration_address_idx = i
    
    # RegistrationName must come before RegistrationAddress
    assert registration_name_idx is not None, "RegistrationName must exist in PartyLegalEntity"
    assert registration_address_idx is not None, "RegistrationAddress must exist in PartyLegalEntity"
    assert registration_name_idx < registration_address_idx, \
        f"RegistrationName (index {registration_name_idx}) must come BEFORE RegistrationAddress (index {registration_address_idx})"
    
    # Also check customer PartyLegalEntity
    customer_party = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}AccountingCustomerParty")
    customer_legal_entity = customer_party.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}PartyLegalEntity")
    
    if customer_legal_entity is not None:
        customer_legal_entity_children = list(customer_legal_entity)
        
        customer_registration_name_idx = None
        customer_registration_address_idx = None
        
        for i, child in enumerate(customer_legal_entity_children):
            tag = etree.QName(child.tag).localname
            if tag == "RegistrationName":
                customer_registration_name_idx = i
            elif tag == "RegistrationAddress":
                customer_registration_address_idx = i
        
        if customer_registration_name_idx is not None and customer_registration_address_idx is not None:
            assert customer_registration_name_idx < customer_registration_address_idx, \
                f"Customer RegistrationName (index {customer_registration_name_idx}) must come BEFORE RegistrationAddress (index {customer_registration_address_idx})"


def test_invoice_element_order_ubl_sequence(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that Invoice elements follow UBL 2.1 sequence: PaymentMeans/Terms -> TaxTotal -> LegalMonetaryTotal -> InvoiceLine."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    # Get direct children of Invoice root in order
    invoice_children = list(root)
    
    # Find positions of key elements
    payment_means_idx = None
    payment_terms_idx = None
    tax_total_idx = None
    legal_monetary_total_idx = None
    invoice_line_idx = None
    
    for i, child in enumerate(invoice_children):
        tag = etree.QName(child.tag).localname
        if tag == "PaymentMeans":
            payment_means_idx = i
        elif tag == "PaymentTerms":
            payment_terms_idx = i
        elif tag == "TaxTotal":
            tax_total_idx = i
        elif tag == "LegalMonetaryTotal":
            legal_monetary_total_idx = i
        elif tag == "InvoiceLine":
            invoice_line_idx = i  # First InvoiceLine
            break  # Only need first one
    
    # PaymentMeans must come before TaxTotal
    assert payment_means_idx is not None, "PaymentMeans must exist"
    assert tax_total_idx is not None, "TaxTotal must exist"
    assert payment_means_idx < tax_total_idx, \
        f"PaymentMeans (index {payment_means_idx}) must come BEFORE TaxTotal (index {tax_total_idx})"
    
    # PaymentTerms (if present) must come before TaxTotal
    if payment_terms_idx is not None:
        assert payment_terms_idx < tax_total_idx, \
            f"PaymentTerms (index {payment_terms_idx}) must come BEFORE TaxTotal (index {tax_total_idx})"
    
    # TaxTotal must come before LegalMonetaryTotal
    assert legal_monetary_total_idx is not None, "LegalMonetaryTotal must exist"
    assert tax_total_idx < legal_monetary_total_idx, \
        f"TaxTotal (index {tax_total_idx}) must come BEFORE LegalMonetaryTotal (index {legal_monetary_total_idx})"
    
    # LegalMonetaryTotal must come before InvoiceLine
    assert invoice_line_idx is not None, "InvoiceLine must exist"
    assert legal_monetary_total_idx < invoice_line_idx, \
        f"LegalMonetaryTotal (index {legal_monetary_total_idx}) must come BEFORE InvoiceLine (index {invoice_line_idx})"


def test_invoice_id_not_empty(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that Invoice ID (BT-1) is not empty (BR-02, R008)."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    invoice_id = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID")
    assert invoice_id is not None, "Invoice ID (BT-1) must exist"
    assert invoice_id.text is not None, "Invoice ID (BT-1) text must not be None"
    assert invoice_id.text.strip() != "", "Invoice ID (BT-1) cannot be empty (BR-02, R008)"
    # Should match invoice_number or platform_invoice_number
    assert invoice_id.text.strip() in [sample_invoice.invoice_number, sample_invoice.platform_invoice_number, sample_invoice.id], \
        f"Invoice ID should match invoice_number, platform_invoice_number, or id"


def test_buyer_reference_required(peppol_service, sample_invoice, sample_issuer, sample_customer):
    """Test that BuyerReference (BT-10) is present and not empty (PEPPOL-EN16931-R003)."""
    xml_bytes = peppol_service.generate_ubl_xml(sample_invoice, sample_issuer, sample_customer)
    root = etree.fromstring(xml_bytes)
    
    buyer_ref = root.find(".//{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}BuyerReference")
    assert buyer_ref is not None, "BuyerReference (BT-10) must exist (PEPPOL-EN16931-R003)"
    assert buyer_ref.text is not None, "BuyerReference (BT-10) text must not be None"
    assert buyer_ref.text.strip() != "", "BuyerReference (BT-10) cannot be empty (PEPPOL-EN16931-R003, R008)"
    # Should match platform_code (as per user requirement)
    assert buyer_ref.text.strip() == sample_invoice.platform_code, \
        f"BuyerReference should match platform_code, got '{buyer_ref.text.strip()}', expected '{sample_invoice.platform_code}'"

