"""PDF generation service using WeasyPrint."""
from datetime import datetime, date
from pathlib import Path
from typing import Optional, List
from decimal import Decimal

from weasyprint import HTML, CSS
from weasyprint.text.fonts import FontConfiguration

from app.db.models import (
    Invoice, Issuer, Customer, InvoiceType, InvoiceStatus,
    PurchaseInvoice, Supplier, PurchaseInvoiceStatus,
    DiversTransaction, DiversTransactionType, DiversTransactionStatus,
)
from app.services.storage_service import storage_service
from app.core.logging import logger


class PDFService:
    """Service for generating invoice PDFs."""
    
    def generate_invoice_pdf(
        self,
        invoice: Invoice,
        issuer: Issuer,
        customer: Customer,
        original_invoice: Optional[Invoice] = None
    ) -> bytes:
        """
        Generate PDF for invoice or credit note.
        
        Args:
            invoice: Invoice or Credit Note
            issuer: Issuer (supplier)
            customer: Customer (buyer)
            original_invoice: Original invoice (required for credit notes)
        
        Returns:
            PDF content as bytes
        """
        html_content = self._render_invoice_html(invoice, issuer, customer, original_invoice=original_invoice)
        
        # Generate PDF
        font_config = FontConfiguration()
        pdf_bytes = HTML(string=html_content).write_pdf(font_config=font_config)
        
        doc_type = "credit note" if invoice.type == InvoiceType.CREDIT_NOTE else "invoice"
        logger.info(f"Generated PDF for {doc_type} {invoice.invoice_number}")
        
        return pdf_bytes
    
    def _render_invoice_html(
        self,
        invoice: Invoice,
        issuer: Issuer,
        customer: Customer,
        original_invoice: Optional[Invoice] = None
    ) -> str:
        """Render invoice or credit note as HTML."""
        
        is_credit_note = invoice.type == InvoiceType.CREDIT_NOTE
        
        # Format amounts (for credit notes, show negative amounts with parentheses or red)
        def format_amount(amount: Decimal) -> str:
            formatted = f"€ {abs(amount):,.2f}".replace(",", " ").replace(".", ",")
            if is_credit_note and amount < 0:
                # Show negative amounts in parentheses for credit notes
                return f"({formatted})"
            return formatted
        
        # Customer name
        customer_name = customer.legal_name or customer.person_name or "N/A"
        
        # Customer address
        customer_address_lines = []
        if customer.address_street:
            customer_address_lines.append(customer.address_street)
        if customer.address_city or customer.address_postal_code:
            customer_address_lines.append(
                f"{customer.address_postal_code or ''} {customer.address_city or ''}".strip()
            )
        if customer.address_country_code:
            customer_address_lines.append(customer.address_country_code)
        customer_address = "<br>".join(customer_address_lines) if customer_address_lines else ""
        
        # Issuer address
        issuer_address = f"""
        {issuer.address_street}<br>
        {issuer.address_postal_code} {issuer.address_city}<br>
        {issuer.address_country_code}
        """
        
        # Payment reference
        payment_ref = ""
        if invoice.stripe_payment_intent_id:
            payment_ref = f"Stripe Payment Intent: {invoice.stripe_payment_intent_id}"
        elif invoice.stripe_charge_id:
            payment_ref = f"Stripe Charge: {invoice.stripe_charge_id}"
        
        # Invoice lines HTML
        lines_html = ""
        for line in sorted(invoice.lines, key=lambda x: x.line_no):
            # For credit notes, use absolute value for quantity display (positive)
            quantity_display = abs(line.quantity) if is_credit_note else line.quantity
            lines_html += f"""
            <tr>
                <td>{line.product_code}</td>
                <td>{line.description}</td>
                <td style="text-align: right;">{quantity_display}</td>
                <td style="text-align: right;">{format_amount(line.unit_price_excl_vat)}</td>
                <td style="text-align: right;">{line.vat_rate * 100:.0f}%</td>
                <td style="text-align: right;">{format_amount(line.line_total_excl_vat)}</td>
                <td style="text-align: right;">{format_amount(line.line_total_incl_vat)}</td>
            </tr>
            """
        
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <style>
                @page {{
                    size: A4;
                    margin: 2cm;
                }}
                body {{
                    font-family: Arial, sans-serif;
                    font-size: 10pt;
                    color: #333;
                }}
                .header {{
                    margin-bottom: 2cm;
                }}
                .logo {{
                    float: left;
                    width: 150px;
                    height: 60px;
                    background: #f0f0f0;
                    border: 1px solid #ddd;
                    text-align: center;
                    line-height: 60px;
                    color: #999;
                }}
                .issuer-info {{
                    float: right;
                    text-align: right;
                }}
                .clear {{
                    clear: both;
                }}
                .invoice-info {{
                    margin: 1cm 0;
                }}
                .customer-info {{
                    margin-bottom: 1cm;
                }}
                table {{
                    width: 100%;
                    border-collapse: collapse;
                    margin: 1cm 0;
                }}
                th {{
                    background: #f5f5f5;
                    padding: 8px;
                    text-align: left;
                    border-bottom: 2px solid #ddd;
                }}
                td {{
                    padding: 8px;
                    border-bottom: 1px solid #eee;
                }}
                .totals {{
                    margin-top: 1cm;
                    text-align: right;
                }}
                .totals table {{
                    width: 300px;
                    margin-left: auto;
                }}
                .totals td {{
                    border: none;
                    padding: 4px;
                }}
                .totals .label {{
                    text-align: right;
                    font-weight: bold;
                }}
                .footer {{
                    margin-top: 2cm;
                    padding-top: 1cm;
                    border-top: 1px solid #ddd;
                    font-size: 8pt;
                    color: #666;
                    text-align: center;
                }}
                .platform-badge {{
                    display: inline-block;
                    background: #007bff;
                    color: white;
                    padding: 4px 8px;
                    border-radius: 4px;
                    font-size: 9pt;
                    margin-bottom: 0.5cm;
                }}
            </style>
        </head>
        <body>
            <div class="header">
                <div class="logo">LOGO</div>
                <div class="issuer-info">
                    <strong>{issuer.legal_name}</strong><br>
                    {issuer_address}
                    {f'<br>BTW: {issuer.vat_number}' if issuer.vat_number else ''}
                    {f'<br>Peppol ID: {issuer.peppol_participant_id}' if issuer.peppol_participant_id else ''}
                    {f'<br>IBAN: {issuer.bank_iban}' if issuer.bank_iban else ''}
                </div>
                <div class="clear"></div>
            </div>
            
            <div class="platform-badge">Platform: {invoice.platform_code}</div>
            
            {f'<div class="credit-note-badge">CREDITNOTA / CREDIT NOTE</div>' if is_credit_note else ''}
            
            {f'''
            <div class="credit-note-info">
                <p style="margin: 0; font-weight: bold; font-size: 11pt;">
                    Creditnota bij factuur {original_invoice.invoice_number if original_invoice and original_invoice.invoice_number else 'N/A'}
                </p>
                {f'<p style="margin: 4px 0 0 0; font-size: 10pt;">Datum originele factuur: {original_invoice.issue_date.strftime("%d/%m/%Y") if original_invoice and original_invoice.issue_date else "N/A"}</p>' if original_invoice else ''}
            </div>
            ''' if is_credit_note else ''}
            
            <div class="invoice-info">
                <h1>{'CREDITNOTA / CREDIT NOTE' if is_credit_note else 'FACTUUR / INVOICE'}</h1>
                <p><strong>{'Creditnota nummer' if is_credit_note else 'Factuurnummer'}:</strong> {invoice.invoice_number or 'DRAFT'}</p>
                {f'<p><strong>Platform nummer:</strong> {invoice.platform_invoice_number}</p>' if invoice.platform_invoice_number else ''}
                <p><strong>Datum:</strong> {invoice.issue_date.strftime('%d/%m/%Y') if invoice.issue_date else 'N/A'}</p>
                <p><strong>Vervaldatum:</strong> {invoice.due_date.strftime('%d/%m/%Y') if invoice.due_date else 'N/A'}</p>
            </div>
            
            <div class="customer-info">
                <h3>Klant / Customer</h3>
                <p>
                    <strong>{customer_name}</strong><br>
                    {customer_address}
                    {f'<br>BTW: {customer.vat_number}' if customer.vat_number else ''}
                    {f'<br>Peppol ID: {customer.peppol_participant_id}' if customer.peppol_participant_id else ''}
                </p>
            </div>
            
            <table>
                <thead>
                    <tr>
                        <th>Product</th>
                        <th>Omschrijving</th>
                        <th style="text-align: right;">Aantal</th>
                        <th style="text-align: right;">Prijs excl. BTW</th>
                        <th style="text-align: right;">BTW %</th>
                        <th style="text-align: right;">Subtotaal excl.</th>
                        <th style="text-align: right;">Totaal incl.</th>
                    </tr>
                </thead>
                <tbody>
                    {lines_html}
                </tbody>
            </table>
            
            <div class="totals">
                <table>
                    <tr>
                        <td class="label">Subtotaal excl. BTW:</td>
                        <td>{format_amount(invoice.subtotal_excl_vat)}</td>
                    </tr>
                    <tr>
                        <td class="label">BTW:</td>
                        <td>{format_amount(invoice.vat_total)}</td>
                    </tr>
                    <tr style="border-top: 2px solid #333; font-size: 12pt;">
                        <td class="label"><strong>Totaal incl. BTW:</strong></td>
                        <td><strong>{format_amount(invoice.total_incl_vat)}</strong></td>
                    </tr>
                </table>
            </div>
            
            {f'<p><strong>Betaalreferentie:</strong> {payment_ref}</p>' if payment_ref else ''}
            
            {f'<p><strong>Opmerkingen:</strong><br>{invoice.notes}</p>' if invoice.notes else ''}
            
            <div class="footer">
                <p>Algemene voorwaarden van toepassing. / General terms and conditions apply.</p>
            </div>
        </body>
        </html>
        """
        
        return html
    
    def save_invoice_pdf(
        self,
        invoice: Invoice,
        issuer: Issuer,
        customer: Customer,
        original_invoice: Optional[Invoice] = None
    ) -> str:
        """
        Generate and save invoice or credit note PDF.
        
        Args:
            invoice: Invoice or Credit Note
            issuer: Issuer (supplier)
            customer: Customer (buyer)
            original_invoice: Original invoice (required for credit notes)
        
        Returns:
            Storage path
        """
        pdf_bytes = self.generate_invoice_pdf(invoice, issuer, customer, original_invoice=original_invoice)
        
        year = invoice.issue_date.year if invoice.issue_date else datetime.now().year
        if invoice.type == InvoiceType.CREDIT_NOTE:
            filename = f"credit_note_{invoice.invoice_number or invoice.id}.pdf"
        else:
            filename = f"invoice_{invoice.invoice_number or invoice.id}.pdf"
        
        storage_path = storage_service.save_document(
            invoice.issuer_id,
            pdf_bytes,
            filename,
            year=year
        )
        
        return storage_path

    def generate_dagboek_pdf(
        self,
        issuer: Issuer,
        dagboek_type: str,  # "AANKOOP", "VERKOOP", "DIVERS"
        entries: List,
        year: int,
        period_from: Optional[date] = None,
        period_to: Optional[date] = None,
    ) -> bytes:
        """
        Generate PDF for dagboek (aankoopdagboek, verkoopdagboek, diversendagboek).
        
        Args:
            issuer: Issuer
            dagboek_type: Type of dagboek ("AANKOOP", "VERKOOP", "DIVERS")
            entries: List of entries (PurchaseInvoice, Invoice, or DiversTransaction)
            year: Year for the dagboek
            period_from: Start date (optional)
            period_to: End date (optional)
        
        Returns:
            PDF content as bytes
        """
        html_content = self._render_dagboek_html(
            issuer, dagboek_type, entries, year, period_from, period_to
        )
        
        font_config = FontConfiguration()
        pdf_bytes = HTML(string=html_content).write_pdf(font_config=font_config)
        
        logger.info(f"Generated PDF for {dagboek_type} dagboek {year}")
        return pdf_bytes
    
    def generate_vat_listing_pdf(
        self,
        issuer: Issuer,
        vat_report: dict,  # VatReportResponse-like dict
        date_from: date,
        date_to: date,
    ) -> bytes:
        """
        Generate PDF for BTW listing (BTW-aangifte) for Belgian tax authorities.
        
        Args:
            issuer: Issuer
            vat_report: VAT report data with buckets
            date_from: Start date
            date_to: End date
        
        Returns:
            PDF content as bytes
        """
        html_content = self._render_vat_listing_html(issuer, vat_report, date_from, date_to)
        
        font_config = FontConfiguration()
        pdf_bytes = HTML(string=html_content).write_pdf(font_config=font_config)
        
        logger.info(f"Generated PDF for BTW listing {date_from} to {date_to}")
        return pdf_bytes
    
    def _render_vat_listing_html(
        self,
        issuer: Issuer,
        vat_report: dict,
        date_from: date,
        date_to: date,
    ) -> str:
        """Render BTW listing as HTML."""
        
        def format_amount(amount: Decimal) -> str:
            return f"€ {amount:,.2f}".replace(",", " ").replace(".", ",")
        
        # Calculate totals
        total_sales_base = Decimal("0.00")
        total_sales_vat = Decimal("0.00")
        total_purchase_base = Decimal("0.00")
        total_purchase_vat = Decimal("0.00")
        
        buckets = vat_report.get("buckets", [])
        sales_rows = []
        purchase_rows = []
        
        for bucket in buckets:
            kind = bucket.get("kind")
            vat_rate = bucket.get("vat_rate")
            vat_code = bucket.get("vat_code")
            base_amount = Decimal(bucket.get("base_amount", "0"))
            vat_amount = Decimal(bucket.get("vat_amount", "0"))
            
            rate_display = f"{(float(vat_rate) * 100):.0f}%" if vat_rate else "-"
            code_display = vat_code or "-"
            
            row = f"""
            <tr>
                <td>{rate_display}</td>
                <td>{code_display}</td>
                <td style="text-align: right;">{format_amount(base_amount)}</td>
                <td style="text-align: right;">{format_amount(vat_amount)}</td>
            </tr>
            """
            
            if kind == "SALE":
                total_sales_base += base_amount
                total_sales_vat += vat_amount
                sales_rows.append(row)
            else:  # PURCHASE
                total_purchase_base += base_amount
                total_purchase_vat += vat_amount
                purchase_rows.append(row)
        
        # Net VAT to pay/receive
        net_vat = total_sales_vat - total_purchase_vat
        
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <style>
                body {{
                    font-family: Arial, sans-serif;
                    margin: 40px;
                    color: #333;
                }}
                .header {{
                    text-align: center;
                    margin-bottom: 30px;
                    border-bottom: 2px solid #333;
                    padding-bottom: 20px;
                }}
                .header h1 {{
                    margin: 0;
                    font-size: 24px;
                    font-weight: bold;
                }}
                .header h2 {{
                    margin: 10px 0 0 0;
                    font-size: 18px;
                    font-weight: normal;
                }}
                .info {{
                    margin-bottom: 30px;
                }}
                .info table {{
                    width: 100%;
                    border-collapse: collapse;
                }}
                .info td {{
                    padding: 5px 10px;
                }}
                .section {{
                    margin-bottom: 40px;
                }}
                .section h3 {{
                    background-color: #f0f0f0;
                    padding: 10px;
                    margin: 0 0 10px 0;
                    border-left: 4px solid #333;
                }}
                table {{
                    width: 100%;
                    border-collapse: collapse;
                    margin-bottom: 20px;
                }}
                th {{
                    background-color: #333;
                    color: white;
                    padding: 10px;
                    text-align: left;
                    font-weight: bold;
                }}
                td {{
                    padding: 8px 10px;
                    border-bottom: 1px solid #ddd;
                }}
                tr:hover {{
                    background-color: #f5f5f5;
                }}
                .total-row {{
                    font-weight: bold;
                    background-color: #f0f0f0;
                    border-top: 2px solid #333;
                }}
                .summary {{
                    margin-top: 30px;
                    padding: 20px;
                    background-color: #f9f9f9;
                    border: 2px solid #333;
                }}
                .summary h3 {{
                    margin-top: 0;
                }}
                .summary table {{
                    margin-top: 10px;
                }}
                .net-vat {{
                    font-size: 18px;
                    font-weight: bold;
                    color: {'#d32f2f' if net_vat < 0 else '#2e7d32'};
                }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1>BTW-AANGIFTE</h1>
                <h2>Belastingaangifte voor de periode {date_from.strftime('%d/%m/%Y')} tot {date_to.strftime('%d/%m/%Y')}</h2>
            </div>
            
            <div class="info">
                <table>
                    <tr>
                        <td><strong>Naam:</strong></td>
                        <td>{issuer.legal_name}</td>
                    </tr>
                    <tr>
                        <td><strong>BTW-nummer:</strong></td>
                        <td>{issuer.vat_number or 'Niet opgegeven'}</td>
                    </tr>
                    <tr>
                        <td><strong>Adres:</strong></td>
                        <td>{issuer.address_street}, {issuer.address_postal_code} {issuer.address_city}</td>
                    </tr>
                    <tr>
                        <td><strong>Periode:</strong></td>
                        <td>{date_from.strftime('%d/%m/%Y')} tot {date_to.strftime('%d/%m/%Y')}</td>
                    </tr>
                </table>
            </div>
            
            <div class="section">
                <h3>VERKOOP (BTW AF TE DRAGEN)</h3>
                <table>
                    <thead>
                        <tr>
                            <th>BTW Tarief</th>
                            <th>BTW Code</th>
                            <th style="text-align: right;">Basis Bedrag</th>
                            <th style="text-align: right;">BTW Bedrag</th>
                        </tr>
                    </thead>
                    <tbody>
                        {''.join(sales_rows) if sales_rows else '<tr><td colspan="4" style="text-align: center;">Geen verkoop in deze periode</td></tr>'}
                        <tr class="total-row">
                            <td colspan="2"><strong>TOTAAL VERKOOP</strong></td>
                            <td style="text-align: right;"><strong>{format_amount(total_sales_base)}</strong></td>
                            <td style="text-align: right;"><strong>{format_amount(total_sales_vat)}</strong></td>
                        </tr>
                    </tbody>
                </table>
            </div>
            
            <div class="section">
                <h3>AANKOOP (BTW AF TE TREKKEN)</h3>
                <table>
                    <thead>
                        <tr>
                            <th>BTW Tarief</th>
                            <th>BTW Code</th>
                            <th style="text-align: right;">Basis Bedrag</th>
                            <th style="text-align: right;">BTW Bedrag</th>
                        </tr>
                    </thead>
                    <tbody>
                        {''.join(purchase_rows) if purchase_rows else '<tr><td colspan="4" style="text-align: center;">Geen aankoop in deze periode</td></tr>'}
                        <tr class="total-row">
                            <td colspan="2"><strong>TOTAAL AANKOOP</strong></td>
                            <td style="text-align: right;"><strong>{format_amount(total_purchase_base)}</strong></td>
                            <td style="text-align: right;"><strong>{format_amount(total_purchase_vat)}</strong></td>
                        </tr>
                    </tbody>
                </table>
            </div>
            
            <div class="summary">
                <h3>SAMENVATTING</h3>
                <table>
                    <tr>
                        <td><strong>BTW op verkoop (af te dragen):</strong></td>
                        <td style="text-align: right;">{format_amount(total_sales_vat)}</td>
                    </tr>
                    <tr>
                        <td><strong>BTW op aankoop (af te trekken):</strong></td>
                        <td style="text-align: right;">{format_amount(total_purchase_vat)}</td>
                    </tr>
                    <tr class="net-vat">
                        <td><strong>Netto BTW {'te betalen' if net_vat >= 0 else 'terug te krijgen'}:</strong></td>
                        <td style="text-align: right;">{format_amount(abs(net_vat))}</td>
                    </tr>
                </table>
            </div>
            
            <div style="margin-top: 40px; font-size: 12px; color: #666; text-align: center;">
                <p>Dit document is gegenereerd op {datetime.now().strftime('%d/%m/%Y %H:%M')}</p>
                <p>Voor gebruik bij de Belgische belastingaangifte</p>
            </div>
        </body>
        </html>
        """
        
        return html
    
    def _render_dagboek_html(
        self,
        issuer: Issuer,
        dagboek_type: str,
        entries: List,
        year: int,
        period_from: Optional[date],
        period_to: Optional[date],
    ) -> str:
        """Render dagboek as HTML."""
        
        # Format amount
        def format_amount(amount: Decimal) -> str:
            return f"€ {amount:,.2f}".replace(",", " ").replace(".", ",")
        
        # Determine title
        titles = {
            "AANKOOP": "Aankoopdagboek",
            "VERKOOP": "Verkoopdagboek",
            "DIVERS": "Diversendagboek",
        }
        title = titles.get(dagboek_type, "Dagboek")
        
        # Period text
        if period_from and period_to:
            period_text = f"{period_from.strftime('%d/%m/%Y')} tot {period_to.strftime('%d/%m/%Y')}"
        else:
            period_text = f"Jaar {year}"
        
        # Generate table rows based on type
        rows_html = ""
        entry_number = 1
        
        if dagboek_type == "AANKOOP":
            for entry in entries:
                if isinstance(entry, PurchaseInvoice):
                    entry_date = entry.issue_date.strftime('%d/%m/%Y') if entry.issue_date else ''
                    supplier_name = entry.supplier.legal_name if entry.supplier else 'Onbekend'
                    invoice_num = entry.invoice_number or ''
                    rows_html += f"""
                    <tr>
                        <td>{entry_number}</td>
                        <td>{entry_date}</td>
                        <td>{supplier_name}</td>
                        <td>{invoice_num}</td>
                        <td style="text-align: right;">{format_amount(entry.subtotal_excl_vat)}</td>
                        <td style="text-align: right;">{format_amount(entry.vat_total)}</td>
                        <td style="text-align: right;">{format_amount(entry.total_incl_vat)}</td>
                    </tr>
                    """
                    entry_number += 1
        
        elif dagboek_type == "VERKOOP":
            for entry in entries:
                if isinstance(entry, Invoice):
                    entry_date = entry.issue_date.strftime('%d/%m/%Y') if entry.issue_date else ''
                    customer_name = entry.customer.legal_name or entry.customer.person_name if entry.customer else 'Onbekend'
                    invoice_num = entry.invoice_number or entry.platform_invoice_number or ''
                    rows_html += f"""
                    <tr>
                        <td>{entry_number}</td>
                        <td>{entry_date}</td>
                        <td>{customer_name}</td>
                        <td>{invoice_num}</td>
                        <td style="text-align: right;">{format_amount(entry.subtotal_excl_vat)}</td>
                        <td style="text-align: right;">{format_amount(entry.vat_total)}</td>
                        <td style="text-align: right;">{format_amount(entry.total_incl_vat)}</td>
                    </tr>
                    """
                    entry_number += 1
        
        elif dagboek_type == "DIVERS":
            for entry in entries:
                if isinstance(entry, DiversTransaction):
                    entry_date = entry.transaction_date.strftime('%d/%m/%Y') if entry.transaction_date else ''
                    description = entry.description[:50] + '...' if len(entry.description) > 50 else entry.description
                    ref_num = entry.reference_number or ''
                    rows_html += f"""
                    <tr>
                        <td>{entry_number}</td>
                        <td>{entry_date}</td>
                        <td>{description}</td>
                        <td>{ref_num}</td>
                        <td>{entry.transaction_type.value}</td>
                        <td style="text-align: right;">{format_amount(entry.amount_excl_vat)}</td>
                        <td style="text-align: right;">{format_amount(entry.vat_amount)}</td>
                        <td style="text-align: right;">{format_amount(entry.amount_incl_vat)}</td>
                    </tr>
                    """
                    entry_number += 1
        
        # Calculate totals
        if dagboek_type == "DIVERS":
            total_excl = sum(Decimal(e.amount_excl_vat) for e in entries if isinstance(e, DiversTransaction))
            total_vat = sum(Decimal(e.vat_amount) for e in entries if isinstance(e, DiversTransaction))
            total_incl = sum(Decimal(e.amount_incl_vat) for e in entries if isinstance(e, DiversTransaction))
        else:
            total_excl = sum(Decimal(e.subtotal_excl_vat) for e in entries)
            total_vat = sum(Decimal(e.vat_total) for e in entries)
            total_incl = sum(Decimal(e.total_incl_vat) for e in entries)
        
        # Table headers based on type
        if dagboek_type == "DIVERS":
            table_headers = """
            <th>Nr</th>
            <th>Datum</th>
            <th>Omschrijving</th>
            <th>Referentie</th>
            <th>Type</th>
            <th style="text-align: right;">Bedrag excl. BTW</th>
            <th style="text-align: right;">BTW</th>
            <th style="text-align: right;">Bedrag incl. BTW</th>
            """
        else:
            table_headers = """
            <th>Nr</th>
            <th>Datum</th>
            <th>Leverancier/Klant</th>
            <th>Factuurnummer</th>
            <th style="text-align: right;">Bedrag excl. BTW</th>
            <th style="text-align: right;">BTW</th>
            <th style="text-align: right;">Bedrag incl. BTW</th>
            """
        
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <style>
                @page {{
                    size: A4;
                    margin: 2cm;
                }}
                body {{
                    font-family: Arial, sans-serif;
                    font-size: 9pt;
                    color: #333;
                }}
                .header {{
                    margin-bottom: 1.5cm;
                    border-bottom: 2px solid #333;
                    padding-bottom: 0.5cm;
                }}
                .header h1 {{
                    margin: 0;
                    font-size: 18pt;
                }}
                .header .subtitle {{
                    font-size: 11pt;
                    color: #666;
                    margin-top: 0.3cm;
                }}
                .issuer-info {{
                    margin-top: 0.5cm;
                    font-size: 9pt;
                }}
                table {{
                    width: 100%;
                    border-collapse: collapse;
                    margin-top: 1cm;
                }}
                th {{
                    background: #f5f5f5;
                    padding: 6px;
                    text-align: left;
                    border: 1px solid #ddd;
                    font-weight: bold;
                }}
                td {{
                    padding: 6px;
                    border: 1px solid #ddd;
                }}
                .totals {{
                    margin-top: 1cm;
                    text-align: right;
                }}
                .totals table {{
                    width: 300px;
                    margin-left: auto;
                }}
                .totals td {{
                    border: none;
                    padding: 4px;
                }}
                .totals .label {{
                    font-weight: bold;
                }}
                .totals .amount {{
                    border-top: 2px solid #333;
                    font-weight: bold;
                    font-size: 11pt;
                }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1>{title}</h1>
                <div class="subtitle">{issuer.legal_name} - {period_text}</div>
                <div class="issuer-info">
                    {issuer.address_street}<br>
                    {issuer.address_postal_code} {issuer.address_city}<br>
                    {f'BTW: {issuer.vat_number}' if issuer.vat_number else ''}
                </div>
            </div>
            
            <table>
                <thead>
                    <tr>
                        {table_headers}
                    </tr>
                </thead>
                <tbody>
                    {rows_html}
                </tbody>
            </table>
            
            <div class="totals">
                <table>
                    <tr>
                        <td class="label">Totaal excl. BTW:</td>
                        <td style="text-align: right;">{format_amount(total_excl)}</td>
                    </tr>
                    <tr>
                        <td class="label">Totaal BTW:</td>
                        <td style="text-align: right;">{format_amount(total_vat)}</td>
                    </tr>
                    <tr>
                        <td class="label amount">Totaal incl. BTW:</td>
                        <td class="amount" style="text-align: right;">{format_amount(total_incl)}</td>
                    </tr>
                </table>
            </div>
        </body>
        </html>
        """
        
        return html
    
    def generate_resultatenbalans_pdf(
        self,
        issuer: Issuer,
        resultatenbalans: dict,
        date_from: date,
        date_to: date,
    ) -> bytes:
        """
        Generate PDF for resultatenbalans (profit & loss statement).
        
        Args:
            issuer: Issuer
            resultatenbalans: Resultatenbalans data dict
            date_from: Start date
            date_to: End date
        
        Returns:
            PDF content as bytes
        """
        html_content = self._render_resultatenbalans_html(issuer, resultatenbalans, date_from, date_to)
        
        font_config = FontConfiguration()
        pdf_bytes = HTML(string=html_content).write_pdf(font_config=font_config)
        
        logger.info(f"Generated PDF for resultatenbalans {date_from} to {date_to}")
        return pdf_bytes
    
    def _render_resultatenbalans_html(
        self,
        issuer: Issuer,
        resultatenbalans: dict,
        date_from: date,
        date_to: date,
    ) -> str:
        """Render resultatenbalans as HTML."""
        
        def format_amount(amount: Decimal) -> str:
            return f"€ {amount:,.2f}".replace(",", " ").replace(".", ",")
        
        omzet = Decimal(resultatenbalans.get("omzet", "0"))
        diversen_inkomsten = Decimal(resultatenbalans.get("diversen_inkomsten", "0"))
        inkoop = Decimal(resultatenbalans.get("inkoop", "0"))
        diversen_kosten = Decimal(resultatenbalans.get("diversen_kosten", "0"))
        totale_opbrengsten = Decimal(resultatenbalans.get("totale_opbrengsten", "0"))
        totale_kosten = Decimal(resultatenbalans.get("totale_kosten", "0"))
        winst_verlies = Decimal(resultatenbalans.get("winst_verlies", "0"))
        items = resultatenbalans.get("items", [])
        
        # Group items by category
        omzet_items = [item for item in items if item.get("category") == "OMZET"]
        inkoop_items = [item for item in items if item.get("category") == "INKOOP"]
        diversen_inkomsten_items = [item for item in items if item.get("category") == "DIVERSEN_INKOMSTEN"]
        diversen_kosten_items = [item for item in items if item.get("category") == "DIVERSEN_KOSTEN"]
        
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <style>
                @page {{
                    size: A4;
                    margin: 2cm;
                }}
                body {{
                    font-family: Arial, sans-serif;
                    font-size: 10pt;
                    color: #333;
                }}
                .header {{
                    margin-bottom: 1.5cm;
                    border-bottom: 2px solid #333;
                    padding-bottom: 0.5cm;
                }}
                .header h1 {{
                    margin: 0;
                    font-size: 20pt;
                }}
                .header .subtitle {{
                    font-size: 12pt;
                    color: #666;
                    margin-top: 0.3cm;
                }}
                .section {{
                    margin-top: 1cm;
                    margin-bottom: 1cm;
                }}
                .section h2 {{
                    font-size: 14pt;
                    margin-bottom: 0.5cm;
                    border-bottom: 1px solid #ddd;
                    padding-bottom: 0.3cm;
                }}
                table {{
                    width: 100%;
                    border-collapse: collapse;
                    margin-top: 0.5cm;
                }}
                th {{
                    background: #f5f5f5;
                    padding: 8px;
                    text-align: left;
                    border: 1px solid #ddd;
                    font-weight: bold;
                }}
                td {{
                    padding: 6px 8px;
                    border: 1px solid #ddd;
                }}
                .summary {{
                    margin-top: 1.5cm;
                    padding: 1cm;
                    background-color: #f9f9f9;
                    border: 2px solid #333;
                }}
                .summary h2 {{
                    margin-top: 0;
                }}
                .summary table {{
                    margin-top: 0.5cm;
                }}
                .summary .total-row {{
                    font-weight: bold;
                    font-size: 12pt;
                    border-top: 2px solid #333;
                }}
                .winst {{
                    color: #2e7d32;
                    font-weight: bold;
                }}
                .verlies {{
                    color: #d32f2f;
                    font-weight: bold;
                }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1>Resultatenbalans</h1>
                <div class="subtitle">{issuer.legal_name}</div>
                <div style="margin-top: 0.5cm; font-size: 10pt;">
                    Periode: {date_from.strftime('%d/%m/%Y')} tot {date_to.strftime('%d/%m/%Y')}<br>
                    {issuer.address_street}, {issuer.address_postal_code} {issuer.address_city}<br>
                    {f'BTW: {issuer.vat_number}' if issuer.vat_number else ''}
                </div>
            </div>
            
            <div class="section">
                <h2>OPBRENGSTEN</h2>
                <table>
                    <thead>
                        <tr>
                            <th>Omschrijving</th>
                            <th style="text-align: right;">Bedrag</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr>
                            <td><strong>Omzet</strong></td>
                            <td style="text-align: right;"><strong>{format_amount(omzet)}</strong></td>
                        </tr>
                        {''.join([f'<tr><td style="padding-left: 20px;">{item.get("description", "")}</td><td style="text-align: right;">{format_amount(Decimal(item.get("amount", "0")))}</td></tr>' for item in omzet_items])}
                        <tr>
                            <td><strong>Diversen Inkomsten</strong></td>
                            <td style="text-align: right;"><strong>{format_amount(diversen_inkomsten)}</strong></td>
                        </tr>
                        {''.join([f'<tr><td style="padding-left: 20px;">{item.get("description", "")}</td><td style="text-align: right;">{format_amount(Decimal(item.get("amount", "0")))}</td></tr>' for item in diversen_inkomsten_items])}
                        <tr class="total-row">
                            <td><strong>TOTALE OPBRENGSTEN</strong></td>
                            <td style="text-align: right;"><strong>{format_amount(totale_opbrengsten)}</strong></td>
                        </tr>
                    </tbody>
                </table>
            </div>
            
            <div class="section">
                <h2>KOSTEN</h2>
                <table>
                    <thead>
                        <tr>
                            <th>Omschrijving</th>
                            <th style="text-align: right;">Bedrag</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr>
                            <td><strong>Inkoop</strong></td>
                            <td style="text-align: right;"><strong>{format_amount(inkoop)}</strong></td>
                        </tr>
                        {''.join([f'<tr><td style="padding-left: 20px;">{item.get("description", "")}</td><td style="text-align: right;">{format_amount(Decimal(item.get("amount", "0")))}</td></tr>' for item in inkoop_items])}
                        <tr>
                            <td><strong>Diversen Kosten</strong></td>
                            <td style="text-align: right;"><strong>{format_amount(diversen_kosten)}</strong></td>
                        </tr>
                        {''.join([f'<tr><td style="padding-left: 20px;">{item.get("description", "")}</td><td style="text-align: right;">{format_amount(Decimal(item.get("amount", "0")))}</td></tr>' for item in diversen_kosten_items])}
                        <tr class="total-row">
                            <td><strong>TOTALE KOSTEN</strong></td>
                            <td style="text-align: right;"><strong>{format_amount(totale_kosten)}</strong></td>
                        </tr>
                    </tbody>
                </table>
            </div>
            
            <div class="summary">
                <h2>RESULTAAT</h2>
                <table>
                    <tr>
                        <td><strong>Totale Opbrengsten:</strong></td>
                        <td style="text-align: right;">{format_amount(totale_opbrengsten)}</td>
                    </tr>
                    <tr>
                        <td><strong>Totale Kosten:</strong></td>
                        <td style="text-align: right;">{format_amount(totale_kosten)}</td>
                    </tr>
                    <tr class="total-row {'winst' if winst_verlies >= 0 else 'verlies'}">
                        <td><strong>Winst / Verlies:</strong></td>
                        <td style="text-align: right;"><strong>{format_amount(abs(winst_verlies))}</strong></td>
                    </tr>
                </table>
            </div>
            
            <div style="margin-top: 2cm; font-size: 9pt; color: #666; text-align: center;">
                <p>Gegenereerd op {datetime.now().strftime('%d/%m/%Y %H:%M')}</p>
            </div>
        </body>
        </html>
        """
        
        return html


pdf_service = PDFService()


