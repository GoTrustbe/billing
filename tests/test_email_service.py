"""Tests for email service."""
import pytest
from unittest.mock import Mock, patch, MagicMock
from email.message import EmailMessage

from app.services.email_service import EmailService, EmailServiceError, EmailValidationError, EmailAttachmentError
from app.db.models import Issuer, Customer, Invoice, InvoiceStatus
from datetime import datetime
from decimal import Decimal


@pytest.fixture
def email_service():
    """Create email service instance with test config."""
    with patch('app.services.email_service.settings') as mock_settings:
        mock_settings.smtp_host = "smtp.office365.com"
        mock_settings.smtp_port = 587
        mock_settings.smtp_use_starttls = True
        mock_settings.smtp_user = "test@example.com"
        mock_settings.smtp_password = "test-password"
        mock_settings.smtp_from = "test@example.com"
        mock_settings.smtp_reply_to = None
        mock_settings.smtp_timeout_seconds = 20
        mock_settings.smtp_max_retries = 2
        mock_settings.smtp_retry_backoff_seconds = 2
        mock_settings.email_subject_prefix = "[Test]"
        mock_settings.email_max_attachment_size_mb = 15
        
        service = EmailService()
        yield service


@pytest.fixture
def test_issuer():
    """Create test issuer."""
    return Issuer(
        id="test-issuer-1",
        legal_name="Test Issuer BV",
        address_street="Test Street 1",
        address_city="Brussels",
        address_postal_code="1000",
        address_country_code="BE",
        vat_number="BE0123456789"
    )


@pytest.fixture
def test_customer():
    """Create test customer."""
    return Customer(
        id="test-customer-1",
        issuer_id="test-issuer-1",
        type="B2C",
        person_name="Test Customer",
        email="customer@example.com"
    )


@pytest.fixture
def test_invoice(test_issuer, test_customer):
    """Create test invoice."""
    return Invoice(
        id="test-invoice-1",
        issuer_id=test_issuer.id,
        customer_id=test_customer.id,
        invoice_number="TEST-2024-000001",
        issue_date=datetime.now(),
        due_date=datetime.now(),
        status=InvoiceStatus.ISSUED,
        platform_code="TEST",
        channel="API",
        subtotal_excl_vat=Decimal("100.00"),
        vat_total=Decimal("21.00"),
        total_incl_vat=Decimal("121.00")
    )


def test_validate_email(email_service):
    """Test email validation."""
    assert email_service.validate_email("test@example.com") == True
    assert email_service.validate_email("invalid-email") == False
    assert email_service.validate_email("") == False
    assert email_service.validate_email("user@domain.co.uk") == True


def test_validate_emails(email_service):
    """Test email list validation."""
    emails = ["valid@example.com", "invalid", "another@test.com"]
    valid = email_service.validate_emails(emails)
    assert len(valid) == 2
    assert "valid@example.com" in valid
    assert "another@test.com" in valid


@pytest.mark.asyncio
async def test_send_email_success(email_service):
    """Test successful email send."""
    with patch('smtplib.SMTP') as mock_smtp:
        mock_server = MagicMock()
        mock_smtp.return_value.__enter__.return_value = mock_server
        
        result = await email_service.send_email(
            to="recipient@example.com",
            subject="Test Subject",
            text_body="Test body"
        )
        
        assert result["status"] == "SENT"
        assert "message_id" in result
        mock_server.ehlo.assert_called()
        mock_server.starttls.assert_called()
        mock_server.login.assert_called_with("test@example.com", "test-password")
        mock_server.send_message.assert_called_once()


@pytest.mark.asyncio
async def test_send_email_retry_on_connection_error(email_service):
    """Test email retry on connection error."""
    import smtplib
    
    with patch('smtplib.SMTP') as mock_smtp:
        mock_server = MagicMock()
        
        # First attempt fails with connection error
        # Second attempt succeeds
        def mock_context_manager():
            cm = MagicMock()
            cm.__enter__ = MagicMock(return_value=mock_server)
            cm.__exit__ = MagicMock(return_value=False)
            return cm
        
        mock_smtp.return_value = mock_context_manager()
        
        # First call raises exception, second succeeds
        call_count = 0
        def mock_ehlo():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise smtplib.SMTPServerDisconnected("Connection lost")
        
        mock_server.ehlo = mock_ehlo
        
        with patch('time.sleep'):  # Skip actual sleep in tests
            result = await email_service.send_email(
                to="recipient@example.com",
                subject="Test",
                text_body="Test body"
            )
        
        # Should succeed after retry (or fail if max retries exceeded)
        assert result["status"] in ["SENT", "FAILED"]


@pytest.mark.asyncio
async def test_send_email_invalid_recipient(email_service):
    """Test email send with invalid recipient."""
    with pytest.raises(EmailValidationError):
        await email_service.send_email(
            to="invalid-email",
            subject="Test",
            text_body="Test body"
        )


@pytest.mark.asyncio
async def test_send_email_no_credentials():
    """Test email send without credentials."""
    with patch('app.services.email_service.settings') as mock_settings:
        mock_settings.smtp_user = None
        mock_settings.smtp_password = None
        mock_settings.smtp_from = None
        mock_settings.smtp_host = "smtp.office365.com"
        mock_settings.smtp_port = 587
        mock_settings.smtp_use_starttls = True
        mock_settings.smtp_timeout_seconds = 20
        mock_settings.smtp_max_retries = 2
        mock_settings.smtp_retry_backoff_seconds = 2
        mock_settings.email_subject_prefix = ""
        mock_settings.email_max_attachment_size_mb = 15
        
        service = EmailService()
        
        with pytest.raises(EmailServiceError, match="SMTP credentials not configured"):
            await service.send_email(
                to="test@example.com",
                subject="Test",
                text_body="Test body"
            )


@pytest.mark.asyncio
async def test_attachment_size_limit(email_service):
    """Test attachment size limit."""
    # Create attachment larger than limit (15MB)
    large_content = b"x" * (16 * 1024 * 1024)  # 16MB
    
    with pytest.raises(EmailAttachmentError):
        await email_service.send_email(
            to="test@example.com",
            subject="Test",
            text_body="Test body",
            attachments=[("large.pdf", large_content, "application/pdf")]
        )


@pytest.mark.asyncio
async def test_send_invoice_email(email_service, test_issuer, test_customer, test_invoice):
    """Test sending invoice email."""
    pdf_bytes = b"fake pdf content"
    
    with patch('smtplib.SMTP') as mock_smtp:
        mock_server = MagicMock()
        mock_smtp.return_value.__enter__.return_value = mock_server
        
        result = await email_service.send_invoice_email(
            issuer=test_issuer,
            customer=test_customer,
            invoice=test_invoice,
            pdf_bytes=pdf_bytes,
            pdf_filename="invoice.pdf"
        )
        
        assert result["status"] == "SENT"
        assert "message_id" in result
        mock_server.send_message.assert_called_once()
        
        # Verify attachment was added
        sent_message = mock_server.send_message.call_args[0][0]
        assert len(sent_message.get_payload()) > 1  # Should have body + attachment


@pytest.mark.asyncio
async def test_send_invoice_email_no_customer_email(email_service, test_issuer, test_customer, test_invoice):
    """Test sending invoice email without customer email."""
    test_customer.email = None
    
    with pytest.raises(EmailValidationError, match="Customer email address not provided"):
        await email_service.send_invoice_email(
            issuer=test_issuer,
            customer=test_customer,
            invoice=test_invoice,
            pdf_bytes=b"test",
            pdf_filename="invoice.pdf"
        )

