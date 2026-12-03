"""Email service using Microsoft 365 SMTP."""
import smtplib
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Optional, List, Tuple, Dict
import re
from decimal import Decimal

from app.core.config import settings
from app.core.logging import logger
from app.db.models import Issuer, Customer, Invoice
from app.services.storage_service import storage_service


class EmailServiceError(Exception):
    """Base exception for email service errors."""
    pass


class EmailValidationError(EmailServiceError):
    """Email address validation error."""
    pass


class EmailAttachmentError(EmailServiceError):
    """Email attachment error."""
    pass


class EmailService:
    """Service for sending emails via Microsoft 365 SMTP."""
    
    # Email validation regex (basic)
    EMAIL_REGEX = re.compile(
        r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    )
    
    def __init__(self):
        """Initialize email service with settings."""
        self.host = settings.smtp_host
        self.port = settings.smtp_port
        self.use_starttls = settings.smtp_use_starttls
        self.user = settings.smtp_user
        self.password = settings.smtp_password
        self.from_email = settings.smtp_from or settings.smtp_user
        self.reply_to = settings.smtp_reply_to
        self.timeout = settings.smtp_timeout_seconds
        self.max_retries = settings.smtp_max_retries
        self.retry_backoff = settings.smtp_retry_backoff_seconds
        self.subject_prefix = settings.email_subject_prefix
        self.max_attachment_size = settings.email_max_attachment_size_mb * 1024 * 1024  # Convert to bytes
    
    def validate_email(self, email: str) -> bool:
        """Validate email address format."""
        if not email or not isinstance(email, str):
            return False
        return bool(self.EMAIL_REGEX.match(email.strip()))
    
    def validate_emails(self, emails: List[str]) -> List[str]:
        """Validate list of email addresses and return valid ones."""
        valid_emails = []
        for email in emails:
            email = email.strip()
            if self.validate_email(email):
                valid_emails.append(email)
            else:
                logger.warning(f"Invalid email address: {email}")
        return valid_emails
    
    def _create_message(
        self,
        to: List[str],
        subject: str,
        text_body: str,
        html_body: Optional[str] = None,
        attachments: Optional[List[Tuple[str, bytes, str]]] = None,
        cc: Optional[List[str]] = None,
        bcc: Optional[List[str]] = None,
        reply_to: Optional[str] = None
    ) -> EmailMessage:
        """Create email message."""
        msg = EmailMessage()
        
        # Headers
        msg['From'] = formataddr(("", self.from_email)) if self.from_email else self.user
        msg['To'] = ', '.join(to)
        if cc:
            msg['Cc'] = ', '.join(cc)
        if bcc:
            msg['Bcc'] = ', '.join(bcc)
        if reply_to or self.reply_to:
            msg['Reply-To'] = reply_to or self.reply_to
        
        # Subject with prefix
        full_subject = f"{self.subject_prefix} {subject}" if self.subject_prefix else subject
        msg['Subject'] = full_subject
        
        # Message ID
        msg['Message-ID'] = make_msgid()
        
        # Body
        if html_body:
            msg.set_content(text_body)
            msg.add_alternative(html_body, subtype='html')
        else:
            msg.set_content(text_body)
        
        # Attachments
        if attachments:
            for filename, content, mimetype in attachments:
                # Check attachment size
                if len(content) > self.max_attachment_size:
                    raise EmailAttachmentError(
                        f"Attachment {filename} exceeds maximum size of {self.max_attachment_size / (1024*1024):.1f}MB"
                    )
                
                msg.add_attachment(
                    content,
                    maintype=mimetype.split('/')[0] if '/' in mimetype else 'application',
                    subtype=mimetype.split('/')[1] if '/' in mimetype else 'octet-stream',
                    filename=filename
                )
        
        return msg
    
    def _send_with_retry(self, msg: EmailMessage) -> Dict[str, str]:
        """
        Send email with retry logic.
        
        Returns:
            dict with message_id, status, and optional error
        """
        last_exception = None
        
        for attempt in range(self.max_retries + 1):
            try:
                # Connect to SMTP server
                with smtplib.SMTP(
                    host=self.host,
                    port=self.port,
                    timeout=self.timeout
                ) as server:
                    # STARTTLS flow
                    server.ehlo()
                    if self.use_starttls:
                        server.starttls()
                        server.ehlo()
                    
                    # Authenticate
                    if self.user and self.password:
                        server.login(self.user, self.password)
                    
                    # Send message
                    server.send_message(msg)
                
                # Success
                message_id = msg['Message-ID']
                logger.info(
                    "Email sent successfully",
                    extra={
                        "message_id": message_id,
                        "to": msg['To'],
                        "subject": msg['Subject'],
                        "attempt": attempt + 1
                    }
                )
                
                return {
                    "message_id": message_id,
                    "status": "SENT"
                }
            
            except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError) as e:
                # Transient connection errors - retry
                last_exception = e
                if attempt < self.max_retries:
                    wait_time = self.retry_backoff * (attempt + 1)
                    logger.warning(
                        f"SMTP connection error (attempt {attempt + 1}/{self.max_retries + 1}), retrying in {wait_time}s",
                        extra={"error": str(e), "attempt": attempt + 1}
                    )
                    time.sleep(wait_time)
                else:
                    logger.error(
                        "SMTP connection failed after retries",
                        extra={"error": str(e), "attempts": attempt + 1}
                    )
            
            except smtplib.SMTPDataError as e:
                # Check if it's a 4xx error (transient) or 5xx (permanent)
                error_code = getattr(e, 'smtp_code', 0)
                if 400 <= error_code < 500 and attempt < self.max_retries:
                    # Transient 4xx - retry
                    last_exception = e
                    wait_time = self.retry_backoff * (attempt + 1)
                    logger.warning(
                        f"SMTP 4xx error (attempt {attempt + 1}/{self.max_retries + 1}), retrying in {wait_time}s",
                        extra={"error": str(e), "error_code": error_code, "attempt": attempt + 1}
                    )
                    time.sleep(wait_time)
                else:
                    # Permanent error - don't retry
                    logger.error(
                        "SMTP permanent error",
                        extra={"error": str(e), "error_code": error_code}
                    )
                    return {
                        "message_id": msg.get('Message-ID', ''),
                        "status": "FAILED",
                        "error": f"SMTP error: {str(e)}"
                    }
            
            except Exception as e:
                # Other errors - log and fail
                logger.error(
                    "Unexpected email error",
                    extra={"error": str(e), "error_type": type(e).__name__},
                    exc_info=True
                )
                return {
                    "message_id": msg.get('Message-ID', ''),
                    "status": "FAILED",
                    "error": f"Unexpected error: {str(e)}"
                }
        
        # All retries exhausted
        return {
            "message_id": msg.get('Message-ID', ''),
            "status": "FAILED",
            "error": f"Failed after {self.max_retries + 1} attempts: {str(last_exception)}"
        }
    
    async def send_email(
        self,
        to: List[str] | str,
        subject: str,
        text_body: str,
        html_body: Optional[str] = None,
        attachments: Optional[List[Tuple[str, bytes, str]]] = None,
        cc: Optional[List[str]] = None,
        bcc: Optional[List[str]] = None,
        reply_to: Optional[str] = None
    ) -> Dict[str, str]:
        """
        Send email via SMTP.
        
        Args:
            to: Recipient email(s) - string or list
            subject: Email subject
            text_body: Plain text body
            html_body: Optional HTML body
            attachments: List of (filename, bytes, mimetype) tuples
            cc: Optional CC recipients
            bcc: Optional BCC recipients
            reply_to: Optional reply-to address
            
        Returns:
            dict with message_id, status, and optional error
        """
        # Validate configuration
        if not self.user or not self.password:
            raise EmailServiceError("SMTP credentials not configured (SMTP_USER and SMTP_PASSWORD required)")
        
        if not self.from_email:
            raise EmailServiceError("SMTP_FROM not configured")
        
        # Normalize recipients
        if isinstance(to, str):
            to = [to]
        
        # Validate email addresses
        to = self.validate_emails(to)
        if not to:
            raise EmailValidationError("No valid recipient email addresses")
        
        if cc:
            cc = self.validate_emails(cc)
        if bcc:
            bcc = self.validate_emails(bcc)
        
        # Create message
        try:
            msg = self._create_message(
                to=to,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                attachments=attachments,
                cc=cc,
                bcc=bcc,
                reply_to=reply_to
            )
        except EmailAttachmentError as e:
            logger.error(f"Attachment error: {e}")
            return {
                "message_id": "",
                "status": "FAILED",
                "error": str(e)
            }
        
        # Send with retry
        result = self._send_with_retry(msg)
        
        return result
    
    async def send_invoice_email(
        self,
        issuer: Issuer,
        customer: Customer,
        invoice: Invoice,
        pdf_bytes: bytes,
        pdf_filename: str,
        additional_attachments: Optional[List[Tuple[str, bytes, str]]] = None
    ) -> Dict[str, str]:
        """
        Send invoice email with PDF attachment.
        
        Args:
            issuer: Issuer (sender)
            customer: Customer (recipient)
            invoice: Invoice object
            pdf_bytes: PDF content as bytes
            pdf_filename: PDF filename
            additional_attachments: Optional additional attachments
            
        Returns:
            dict with message_id, status, and optional error
        """
        # Validate recipient
        if not customer.email:
            raise EmailValidationError("Customer email address not provided")
        
        if not self.validate_email(customer.email):
            raise EmailValidationError(f"Invalid customer email: {customer.email}")
        
        # Build email content
        customer_name = customer.legal_name or customer.person_name or "Geachte klant"
        
        subject = f"Factuur {invoice.invoice_number or invoice.id}"
        
        # Plain text body
        text_body = f"""
Geachte {customer_name},

Bijgevoegd vindt u factuur {invoice.invoice_number or invoice.id}.

Factuurgegevens:
- Factuurnummer: {invoice.invoice_number or 'N/A'}
- Datum: {invoice.issue_date.strftime('%d/%m/%Y') if invoice.issue_date else 'N/A'}
- Vervaldatum: {invoice.due_date.strftime('%d/%m/%Y') if invoice.due_date else 'N/A'}
- Bedrag: € {invoice.total_incl_vat:,.2f}

{issuer.legal_name}
{issuer.address_street}
{issuer.address_postal_code} {issuer.address_city}
{f'BTW: {issuer.vat_number}' if issuer.vat_number else ''}

Voor vragen kunt u contact opnemen via {self.reply_to or self.from_email}.
"""
        
        # HTML body
        html_body = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <style>
        body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
        .header {{ background: #f5f5f5; padding: 20px; border-radius: 5px; }}
        .content {{ padding: 20px; }}
        .invoice-details {{ background: #f9f9f9; padding: 15px; border-radius: 5px; margin: 20px 0; }}
        .footer {{ margin-top: 30px; padding-top: 20px; border-top: 1px solid #ddd; font-size: 12px; color: #666; }}
    </style>
</head>
<body>
    <div class="header">
        <h2>Factuur {invoice.invoice_number or invoice.id}</h2>
    </div>
    
    <div class="content">
        <p>Geachte {customer_name},</p>
        
        <p>Bijgevoegd vindt u factuur <strong>{invoice.invoice_number or invoice.id}</strong>.</p>
        
        <div class="invoice-details">
            <h3>Factuurgegevens:</h3>
            <ul>
                <li><strong>Factuurnummer:</strong> {invoice.invoice_number or 'N/A'}</li>
                <li><strong>Datum:</strong> {invoice.issue_date.strftime('%d/%m/%Y') if invoice.issue_date else 'N/A'}</li>
                <li><strong>Vervaldatum:</strong> {invoice.due_date.strftime('%d/%m/%Y') if invoice.due_date else 'N/A'}</li>
                <li><strong>Bedrag:</strong> € {invoice.total_incl_vat:,.2f}</li>
            </ul>
        </div>
    </div>
    
    <div class="footer">
        <p><strong>{issuer.legal_name}</strong><br>
        {issuer.address_street}<br>
        {issuer.address_postal_code} {issuer.address_city}<br>
        {f'BTW: {issuer.vat_number}' if issuer.vat_number else ''}</p>
        
        <p>Voor vragen kunt u contact opnemen via <a href="mailto:{self.reply_to or self.from_email}">{self.reply_to or self.from_email}</a>.</p>
    </div>
</body>
</html>
"""
        
        # Prepare attachments
        attachments = [
            (pdf_filename, pdf_bytes, "application/pdf")
        ]
        
        if additional_attachments:
            attachments.extend(additional_attachments)
        
        # Log email send attempt
        logger.info(
            "Sending invoice email",
            extra={
                "invoice_id": invoice.id,
                "invoice_number": invoice.invoice_number,
                "issuer_id": issuer.id,
                "customer_id": customer.id,
                "customer_email": customer.email,
                "platform_code": invoice.platform_code,
                "pdf_size_bytes": len(pdf_bytes)
            }
        )
        
        # Send email
        result = await self.send_email(
            to=customer.email,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            attachments=attachments,
            reply_to=self.reply_to
        )
        
        # Log result
        logger.info(
            "Invoice email send result",
            extra={
                "invoice_id": invoice.id,
                "invoice_number": invoice.invoice_number,
                "customer_email": customer.email,
                "status": result.get("status"),
                "message_id": result.get("message_id"),
                "error": result.get("error")
            }
        )
        
        return result


email_service = EmailService()
