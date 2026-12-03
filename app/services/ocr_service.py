"""OCR and AI-based invoice extraction service."""
import base64
import re
from typing import Optional, Dict, Any, List
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from pathlib import Path
import io

# Anthropic API caps PDF inputs at 32MB. Reject above 30MB to leave a margin.
_PDF_VISION_MAX_BYTES = 30 * 1024 * 1024

try:
    import pdfplumber
    PDFPLUMBER_AVAILABLE = True
except ImportError:
    PDFPLUMBER_AVAILABLE = False

try:
    import pytesseract
    from PIL import Image
    TESSERACT_AVAILABLE = True
except ImportError:
    TESSERACT_AVAILABLE = False

try:
    from anthropic import Anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False

from app.core.config import settings
from app.core.logging import logger


class OCRService:
    """Service for extracting invoice data from PDFs and images using OCR and AI."""
    
    def __init__(self):
        self.anthropic_client = None
        if ANTHROPIC_AVAILABLE and hasattr(settings, 'anthropic_api_key') and settings.anthropic_api_key:
            try:
                self.anthropic_client = Anthropic(api_key=settings.anthropic_api_key)
            except Exception as e:
                logger.warning(f"Failed to initialize Anthropic client: {e}")
    
    def extract_invoice_data(
        self,
        file_bytes: bytes,
        filename: str,
        content_type: str,
        use_ai: bool = True,
        issuer_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Extract invoice data from PDF or image file.

        ``issuer_name`` (the legal name of the receiving entity) is used by
        the AI-extraction prompt as an explicit anchor: the supplier on a
        purchase invoice is **never** the issuer, so passing this value lets
        Claude flip the layout when text-extraction collapses a 2-column
        supplier/buyer split.
        """
        if content_type == "application/pdf":
            return self._extract_from_pdf(file_bytes, filename, use_ai, issuer_name)
        elif content_type.startswith("image/"):
            return self._extract_from_image(file_bytes, filename, use_ai, issuer_name)
        else:
            raise ValueError(f"Unsupported content type: {content_type}")

    def _extract_from_pdf(
        self,
        pdf_bytes: bytes,
        filename: str,
        use_ai: bool,
        issuer_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Extract invoice data from PDF.

        Preferred path: vision-mode — send the PDF directly to Claude as a
        ``document`` content block so the model sees the visual layout
        (logos, two-column supplier/buyer splits, header banding). Falls
        back to text-mode (pdfplumber → Claude with extracted text) if the
        PDF is too large for vision-mode or vision fails. Last resort:
        regex extraction.
        """
        # Vision-mode first if AI is available and the file fits.
        if use_ai and self.anthropic_client and len(pdf_bytes) <= _PDF_VISION_MAX_BYTES:
            try:
                return self._extract_with_ai_from_pdf(pdf_bytes, filename, issuer_name)
            except Exception as e:
                logger.warning(
                    "AI vision-mode extraction failed, falling back to text-mode: %s", e
                )

        if not PDFPLUMBER_AVAILABLE:
            raise RuntimeError("pdfplumber is not installed. Install with: pip install pdfplumber")

        try:
            pdf_file = io.BytesIO(pdf_bytes)
            with pdfplumber.open(pdf_file) as pdf:
                full_text = ""
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        full_text += text + "\n"

                if use_ai and self.anthropic_client:
                    try:
                        return self._extract_with_ai(full_text, filename, issuer_name)
                    except Exception as e:
                        logger.warning(f"AI text-mode extraction failed, falling back to regex: {e}")

                return self._extract_with_regex(full_text, filename)

        except Exception as e:
            logger.error(f"PDF extraction failed: {e}", exc_info=True)
            raise

    def _extract_from_image(
        self,
        image_bytes: bytes,
        filename: str,
        use_ai: bool,
        issuer_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Extract invoice data from image. Sends the image directly to
        Claude as an ``image`` content block when AI is available — this
        gives the same layout-aware extraction as vision-mode for PDFs.
        Falls back to Tesseract OCR + AI text-mode, then regex.
        """
        if use_ai and self.anthropic_client:
            try:
                return self._extract_with_ai_from_image(image_bytes, filename, issuer_name)
            except Exception as e:
                logger.warning(
                    "AI vision-mode extraction (image) failed, falling back to OCR: %s", e
                )

        if not TESSERACT_AVAILABLE:
            raise RuntimeError("pytesseract is not installed. Install with: pip install pytesseract Pillow")

        try:
            image = Image.open(io.BytesIO(image_bytes))
            text = pytesseract.image_to_string(image, lang='nld+eng')

            if use_ai and self.anthropic_client:
                try:
                    return self._extract_with_ai(text, filename, issuer_name)
                except Exception as e:
                    logger.warning(f"AI text-mode extraction failed, falling back to regex: {e}")

            return self._extract_with_regex(text, filename)

        except Exception as e:
            logger.error(f"Image OCR extraction failed: {e}", exc_info=True)
            raise
    
    def _extract_with_ai_from_pdf(
        self,
        pdf_bytes: bytes,
        filename: str,
        issuer_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Vision-mode extraction: send the PDF directly as a document
        content block so Claude sees the visual layout (logos, two-column
        supplier/buyer splits, header banding). Best accuracy for invoices
        where text-extraction loses spatial information."""
        if not self.anthropic_client:
            raise RuntimeError("Anthropic client not available")
        if len(pdf_bytes) > _PDF_VISION_MAX_BYTES:
            raise ValueError(
                f"PDF too large for vision-mode extraction: {len(pdf_bytes)} bytes"
            )
        b64 = base64.standard_b64encode(pdf_bytes).decode("utf-8")
        prompt = self._build_extraction_prompt(invoice_text=None, issuer_name=issuer_name)
        content_blocks = [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": b64,
                },
            },
            {"type": "text", "text": prompt},
        ]
        return self._call_claude_extract(content_blocks, filename)

    def _extract_with_ai_from_image(
        self,
        image_bytes: bytes,
        filename: str,
        issuer_name: Optional[str] = None,
        media_type: str = "image/jpeg",
    ) -> Dict[str, Any]:
        """Vision-mode extraction for image uploads (JPG/PNG receipts)."""
        if not self.anthropic_client:
            raise RuntimeError("Anthropic client not available")
        # Sniff a plausible media type from the filename if the caller didn't say.
        ext = Path(filename).suffix.lower()
        if ext in (".png",):
            media_type = "image/png"
        elif ext in (".webp",):
            media_type = "image/webp"
        elif ext in (".gif",):
            media_type = "image/gif"
        b64 = base64.standard_b64encode(image_bytes).decode("utf-8")
        prompt = self._build_extraction_prompt(invoice_text=None, issuer_name=issuer_name)
        content_blocks = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type,
                    "data": b64,
                },
            },
            {"type": "text", "text": prompt},
        ]
        return self._call_claude_extract(content_blocks, filename)

    def _extract_with_ai(
        self,
        text: str,
        filename: str,
        issuer_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Text-mode extraction: kept as a fallback when vision-mode is
        unavailable (PDF too large, API error). Loses layout information,
        so it's strictly worse than the vision path for ambiguous Belgian
        layouts — use only when vision-mode can't run."""
        if not self.anthropic_client:
            raise RuntimeError("Anthropic client not available")
        prompt = self._build_extraction_prompt(invoice_text=text, issuer_name=issuer_name)
        content_blocks = [{"type": "text", "text": prompt}]
        return self._call_claude_extract(content_blocks, filename)

    def _build_extraction_prompt(
        self,
        invoice_text: Optional[str],
        issuer_name: Optional[str],
    ) -> str:
        """Compose the extraction prompt. ``invoice_text`` is appended at
        the end for text-mode; for vision-mode pass ``None`` and the model
        reads from the attached document/image. ``issuer_name`` is woven
        into STEP 1 as an explicit anchor against supplier/buyer flip."""
        issuer_anchor = ""
        if issuer_name:
            issuer_anchor = (
                f"\n\n**CRITICAL ANCHOR — KEEP THIS IN MIND THROUGHOUT:**\n"
                f"This is a PURCHASE invoice received by **'{issuer_name}'**. "
                f"The SUPPLIER on this invoice is NEVER '{issuer_name}' — "
                f"that name only appears in the buyer/recipient block. "
                f"If your first reading places '{issuer_name}' in the supplier slot, "
                f"you have flipped the two-column layout: re-read the page, "
                f"swap supplier and buyer, AND set "
                f"`needs_review=true` with `review_reason` mentioning the flip.\n"
            )
        prompt = f"""You are an expert invoice data extraction system for Belgian accounting.
Extract ALL financial data with correct VAT split per rate.
Return ONLY valid JSON, no explanation, no markdown.

## STEP 1 — IDENTIFY SUPPLIER VS BUYER (most common error: layout flip)
Belgian invoices often have a two-column header where text-OCR loses spatial cues.
Apply these rules **in order**, top down — stop at the first one that resolves:

1. **Logo / brand-mark anchor.** The party with the logo/letterhead is the SUPPLIER.
   Buyers don't put the supplier's logo on their own invoice.
2. **VAT-number anchor.** Belgian invoices typically show **two** VAT numbers
   when both parties are B2B: one near the header/footer (supplier) and one in
   the "addressed to" block (buyer). The supplier's VAT number is the one
   accompanied by phrases like "RPR/RPM", "Ondernemingsnummer", or appearing
   alongside bank IBANs and "verkoopvoorwaarden". If only ONE VAT number
   is present, it is almost always the supplier's.
3. **"FACTUUR / FACTURE / INVOICE" header position.** The block adjacent to
   this header — usually slightly below or to its left — is the SUPPLIER's
   contact block. The block under "Aan / À / To / Klant / Customer / Bill to"
   is the BUYER.
4. **Bank IBANs anchor.** Bank account numbers on the invoice (where the
   buyer must pay) belong to the SUPPLIER. The supplier's name is the one
   immediately above or alongside those IBANs.
5. **Style cue.** Suppliers usually display their name in larger / bolder
   type; buyer names appear in plain body text inside an address block.

**Never** treat a bare name appearing first in the text-extracted output as
the supplier — text extraction often groups the buyer block above the
supplier when both occupy the top of the page in different columns.

If a structured "Addresses / Supplier / Customer" table is present, use
those labels directly and skip the heuristics above.

## STEP 2 — EXTRACT INVOICE LINES WITH INDIVIDUAL VAT RATE
Each line has its OWN VAT rate. Extract per line:
- description, quantity, unit_price_excl_vat, vat_rate (integer: 0, 6, 12, 21), line_amount_excl_vat
Do NOT assume all lines share the same VAT rate.

## STEP 3 — BUILD VAT BREAKDOWN PER RATE
Group lines by VAT rate. For each unique rate:
- taxable_base = sum of line_amount_excl_vat for that rate
- vat_amount = taxable_base × (rate / 100), rounded to 2 decimals
- Cross-check against "VAT Summary" section if present — trust the summary over your own rounding.

## STEP 4 — CALCULATE TOTALS
net_excl_vat   = sum of ALL line_amount_excl_vat values
total_vat      = sum of ALL vat_breakdown[].vat_amount
total_incl_vat = net_excl_vat + total_vat
prepaid        = value of "Prepaid" or "Acompte" field if present, else 0
amount_due     = total_incl_vat - prepaid

IMPORTANT: If "Total amount due" = 0.00 because the invoice was fully prepaid,
  do NOT set total_incl_vat to 0. Calculate it as net_excl_vat + total_vat.

For VAT-exempt invoices (art. 44 / "VRIJSTELLING" / 0% / "exempt"):
  net_excl_vat = full amount, total_vat = 0, total_incl_vat = net_excl_vat
  vat_breakdown = [{{"rate": 0, "taxable_base": <amount>, "vat_amount": 0}}]
  vat_regime = "exempt"

## STEP 5 — SUGGEST LEDGER ACCOUNTS (Belgian MAR — KB 12 sept 2019)
Suggest ONE overall account for the invoice, and one per line. Use ONLY the codes below
(these are the actual accounts loaded for this issuer; codes outside this list will fail to post).

Available accounts (klasse 6 — kosten):
  600  Aankopen handelsgoederen
  610  Onderhoud en herstellingen
  611  Huur en huurlasten
  612  Water, gas, elektriciteit
  613  Telefoon, internet en hosting datalines
  614  Verzekeringen (niet-personeel)
  6125 Leasing voertuigen (operationele lease — auto-leasingmaatschappij maandfactuur)
  6150 Onderhoud wagens
  6151 Brandstof wagens
  6160 Erelonen (boekhouder, advocaat, consultancy)
  6161 IT/SaaS-licenties en cloudkosten
  6162 Domeinnamen en SSL-certificaten
  617  Uitzendkrachten en externe IT-dienstverleners
  618  Kantoorbenodigdheden en drukwerk
  619  Andere diensten en diverse kosten (FALLBACK if nothing else fits)
  6371 Restaurantkosten en horeca (BTW NIET aftrekbaar — art. 45 §3, 3°)
  6372 Hotelovernachtingen (BTW NIET aftrekbaar)
  6379 Receptie- en representatiekosten (BTW NIET aftrekbaar)
  640  Bedrijfsbelastingen (niet inkomstenbelasting)
  650  Rentekosten op leningen
  651  Bankkosten en kosten betalingsverkeer
  654  Wisselkoersverliezen
  660  Uitzonderlijke kosten

Mapping rules (apply most-specific first):
  Restaurant / catering / banqueting / food + 12%  → 6371   (BTW niet aftrekbaar)
  Hotel / overnight stay / lodging                 → 6372   (BTW niet aftrekbaar)
  Receptie / representation / events / cadeaux     → 6379   (BTW niet aftrekbaar)
  Telecom / internet / mobile / hosting line       → 613
  Software / cloud / SaaS / API service / licenses → 6161
  Domain name / SSL certificate / DNS              → 6162
  Operational car lease (recurring HUUR/ONDERHOUD/VERZEKERING bundle from a
   leasing company — CIACfleet, Athlon, Alphabet, Belfius Lease, KBC Autolease,
   ING Lease, BNP Paribas Lease, Arval, Volkswagen Financial Services, Mercedes-Benz
   Financial Services, ALD Automotive, Leaseplan, Sixt Leasing) → 6125 (50% BTW aftrekbaar)
  Fuel / petrol / diesel                           → 6151   (50% BTW aftrekbaar)
  Car maintenance / car wash / repair / parts      → 6150   (50% BTW aftrekbaar)
  Insurance                                        → 614
  Water / gas / electricity / utilities            → 612
  Rent / lease / coworking                         → 611
  Office supplies / printer / paper / printing     → 618
  Bank fees / payment processor                    → 651
  Accountant / lawyer / notary / consultant        → 6160
  Goods bought for resale                          → 600
  Postage / shipping / courier                     → 619
  Marketing / advertising / SEO / domain ads       → 619
  Default (unclear)                                → 619

## STEP 6 — SELF-VALIDATION (correct before outputting)
1. sum(lines[].line_amount_excl_vat) == net_excl_vat ?
2. sum(vat_breakdown[].vat_amount) == total_vat ?
3. net_excl_vat + total_vat == total_incl_vat ?
4. total_incl_vat - prepaid == amount_due ?
If any check fails: re-read the source and correct the numbers.

## NEVER DO THIS
- Do NOT use a VAT amount as the net excl. VAT
- Do NOT report total_incl_vat as 0 because amount_due is 0
- Do NOT invent accounts outside the list above
- Do NOT mix supplier and customer

## OUTPUT (strict JSON, no other text)
{{
  "document_type": "invoice" | "credit_note",
  "supplier": {{
    "name": string,
    "vat_number": string | null,
    "country": string,
    "address": string | null,
    "iban": string | null,
    "bic": string | null
  }},
  "invoice": {{
    "number": string,
    "date": "YYYY-MM-DD",
    "due_date": "YYYY-MM-DD" | null,
    "period_start": "YYYY-MM-DD" | null,
    "period_end": "YYYY-MM-DD" | null,
    "currency": "ISO 4217 code printed on the document (EUR, USD, GBP...). A $ sign without other info means USD, never default to EUR when the document shows another currency"
  }},
  "lines": [
    {{
      "description": string,
      "quantity": number,
      "unit_price_excl_vat": number,
      "vat_rate": number,
      "line_amount_excl_vat": number,
      "suggested_ledger": "6xxx"
    }}
  ],
  "vat_breakdown": [
    {{
      "rate": number,
      "taxable_base": number,
      "vat_amount": number
    }}
  ],
  "amounts": {{
    "excl_vat": number,
    "vat_total": number,
    "incl_vat": number,
    "prepaid": number,
    "amount_due": number
  }},
  "payment": {{
    "method": "bank_transfer" | "direct_debit" | "clearing" | "card" | "unknown",
    "iban": string | null,
    "bic": string | null,
    "structured_reference": string | null,
    "status": "unpaid" | "paid" | "auto_settled"
  }},
  "accounting": {{
    "suggested_ledger_account": "6xxx",
    "vat_regime": "standard" | "eu_reverse_charge" | "non_eu_reverse_charge" | "exempt",
    "requires_reverse_charge": boolean,
    "needs_review": boolean,
    "review_reason": string | null
  }},
  "validation": {{
    "lines_sum_matches_net": boolean,
    "vat_calculations_correct": boolean,
    "totals_consistent": boolean
  }}
}}{issuer_anchor}"""
        if invoice_text is not None:
            prompt += f"\n\nInvoice text:\n{invoice_text[:6000]}"
        else:
            prompt += (
                "\n\nThe invoice itself is attached as a document/image — read it "
                "directly from there. Do NOT request the invoice text."
            )
        return prompt

    def _call_claude_extract(
        self,
        content_blocks: List[Dict[str, Any]],
        filename: str,
    ) -> Dict[str, Any]:
        """Send extraction request to Claude and parse the JSON response.
        Shared by text-mode and vision-mode call sites."""
        import json
        if not hasattr(self.anthropic_client, 'messages'):
            raise RuntimeError(
                "Anthropic SDK is too old for messages API — upgrade the `anthropic` package"
            )
        model_name = getattr(settings, 'anthropic_model', 'claude-sonnet-4-6')
        try:
            response = self.anthropic_client.messages.create(
                model=model_name,
                max_tokens=4000,  # PDFs with many lines can produce large structured output
                messages=[{"role": "user", "content": content_blocks}],
            )
        except Exception as e:
            # Surface 413 (PDF too large) as a clean ValueError so the caller
            # can fall back to text-mode without retrying. Other API errors
            # propagate and the caller's try/except already handles fallback.
            msg = str(e)
            if "413" in msg or "too large" in msg.lower():
                raise ValueError(f"Document too large for Claude API: {e}") from e
            raise

        if hasattr(response, 'content') and isinstance(response.content, list):
            content = next(
                (b.text for b in response.content if hasattr(b, 'text')),
                "",
            )
        else:
            content = str(response)

        try:
            json_match = re.search(r'\{[\s\S]*\}', content)
            if json_match:
                data = json.loads(json_match.group())
            else:
                data = json.loads(content)
        except Exception:
            md_match = re.search(r'```json\s*(\{[\s\S]*\})\s*```', content)
            if not md_match:
                raise ValueError(f"Could not extract JSON from response: {content[:200]}")
            data = json.loads(md_match.group(1))

        # Transform nested structure to flat structure expected by the rest of the app
        flat_data = self._transform_ai_response_to_flat(data)

        total_incl = self._to_decimal(flat_data.get("total_incl_vat"), default=0)
        paid = self._to_decimal(flat_data.get("paid_amount"), default=0)

        result = {
            "supplier_name": flat_data.get("supplier_name", ""),
            "invoice_number": flat_data.get("invoice_number", ""),
            "issue_date": self._parse_date(flat_data.get("issue_date", "")),
            "due_date": self._parse_date(flat_data.get("due_date")) if flat_data.get("due_date") else None,
            "invoice_period_start": self._parse_date(flat_data.get("invoice_period_start")) if flat_data.get("invoice_period_start") else None,
            "invoice_period_end": self._parse_date(flat_data.get("invoice_period_end")) if flat_data.get("invoice_period_end") else None,
            "document_type": flat_data.get("document_type", "invoice"),
            "subtotal_excl_vat": self._to_decimal(flat_data.get("subtotal_excl_vat"), default=0),
            "vat_total": self._to_decimal(flat_data.get("vat_total"), default=0),
            "total_incl_vat": total_incl,
            "paid_amount": paid,
            "amount_payable": total_incl - paid,
            "vat_lines": flat_data.get("vat_lines", []),
            "vat_rate": self._to_decimal(flat_data.get("vat_rate"), default=0.21) if flat_data.get("vat_rate") is not None else None,
            "supplier_vat_number": flat_data.get("supplier_vat_number"),
            "supplier_country": flat_data.get("supplier_country", "BE"),
            "supplier_address": flat_data.get("supplier_address"),
            "payment_method": flat_data.get("payment_method", "unknown"),
            "payment_status": flat_data.get("payment_status", "auto_settled" if paid >= total_incl else "unpaid"),
            "payment_iban": flat_data.get("payment_iban"),
            "payment_bic": flat_data.get("payment_bic"),
            "payment_structured_reference": flat_data.get("payment_structured_reference"),
            "currency": flat_data.get("currency", "EUR"),
            "suggested_ledger_account": flat_data.get("suggested_ledger_account", "619"),
            "vat_regime": flat_data.get("vat_regime", "standard"),
            "requires_reverse_charge": flat_data.get("requires_reverse_charge", False),
            "needs_review": flat_data.get("needs_review", False),
            "review_reason": flat_data.get("review_reason"),
            "confidence": 0.85,
        }
        return result

    def _to_decimal(self, value: Any, default: float | int = 0) -> Decimal:
        """Safely convert various value types to Decimal without raising.

        - Accepts None, int, float, Decimal, or string values.
        - Strips currency symbols, spaces and normalizes comma/point usage.
        - Falls back to the provided default on any parsing error.
        """
        try:
            if value is None:
                return Decimal(str(default))

            if isinstance(value, Decimal):
                return value

            if isinstance(value, (int, float)):
                return Decimal(str(value))

            # Normalize string input
            text = str(value).strip()
            if not text:
                return Decimal(str(default))

            # Remove common currency symbols and spaces
            for ch in ["€", "$", "£"]:
                text = text.replace(ch, "")
            text = text.replace(" ", "")

            # Convert European decimal comma to dot
            text = text.replace(",", ".")

            return Decimal(text)
        except (InvalidOperation, ValueError, TypeError):
            return Decimal(str(default))
    
    def _transform_ai_response_to_flat(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Transform nested AI response structure to flat structure expected by the application."""
        # Handle both old flat structure and new nested structure
        if "supplier" not in data and "supplier_name" in data:
            # Already flat structure, return as-is
            return data
        
        # Transform nested structure to flat
        supplier = data.get("supplier", {})
        invoice = data.get("invoice", {})
        amounts = data.get("amounts", {})
        payment = data.get("payment", {})
        accounting = data.get("accounting", {})

        # New schema uses "vat_breakdown" with "taxable_base"; old schema used "vat_lines" with "taxable_amount".
        # Normalise to a single list using the "rate" / "taxable_amount" / "vat_amount" keys expected downstream.
        vat_breakdown = data.get("vat_breakdown") or data.get("vat_lines") or []
        vat_lines_normalised = []
        for vb in vat_breakdown:
            raw_rate = vb.get("rate", 0) or 0
            # Normalise to decimal: AI may return 21 (percent) or 0.21 (decimal)
            rate_decimal = float(raw_rate) / 100 if float(raw_rate) > 1 else float(raw_rate)
            vat_lines_normalised.append({
                "rate": rate_decimal,
                "taxable_amount": vb.get("taxable_base") or vb.get("taxable_amount", 0),
                "vat_amount": vb.get("vat_amount", 0),
            })

        # amount_due / amount_payable
        incl_vat = amounts.get("incl_vat", 0)
        prepaid = amounts.get("prepaid", 0) or amounts.get("paid_amount", 0) or 0
        amount_due = amounts.get("amount_due", amounts.get("amount_payable", incl_vat))

        # Build flat structure
        flat = {
            "document_type": data.get("document_type", "invoice"),
            "supplier_name": supplier.get("name", ""),
            "supplier_vat_number": supplier.get("vat_number"),
            "supplier_country": supplier.get("country", "BE"),
            "supplier_address": supplier.get("address"),
            "invoice_number": invoice.get("number", ""),
            "issue_date": invoice.get("date"),
            "due_date": invoice.get("due_date"),
            "invoice_period_start": invoice.get("period_start"),
            "invoice_period_end": invoice.get("period_end"),
            "currency": invoice.get("currency", "EUR"),
            "subtotal_excl_vat": amounts.get("excl_vat", 0),
            "vat_total": amounts.get("vat_total", 0),
            "total_incl_vat": incl_vat,
            "paid_amount": prepaid,
            "amount_payable": amount_due,
            "vat_lines": vat_lines_normalised,
            "vat_rate": vat_lines_normalised[0].get("rate") if vat_lines_normalised else None,
            "payment_method": payment.get("method", "unknown"),
            "payment_iban": payment.get("iban") or supplier.get("iban"),
            "payment_bic": payment.get("bic") or supplier.get("bic"),
            "payment_structured_reference": payment.get("structured_reference"),
            "payment_status": payment.get("status") or accounting.get("payment_status", "unpaid"),
            "suggested_ledger_account": accounting.get("suggested_ledger_account", "619"),
            "vat_regime": accounting.get("vat_regime", "standard"),
            "requires_reverse_charge": accounting.get("requires_reverse_charge", False),
            "needs_review": accounting.get("needs_review", False),
            "review_reason": accounting.get("review_reason"),
        }

        return flat
    
    def _extract_with_regex(
        self,
        text: str,
        filename: str,
    ) -> Dict[str, Any]:
        """Extract invoice data using regex patterns."""
        result = {
            "supplier_name": "",
            "invoice_number": "",
            "issue_date": None,
            "due_date": None,
            "subtotal_excl_vat": Decimal("0.00"),
            "vat_total": Decimal("0.00"),
            "total_incl_vat": Decimal("0.00"),
            "vat_rate": None,
            "supplier_vat_number": None,
            "supplier_address": None,
            "currency": "EUR",
            "suggested_ledger_account": "619",  # Default; will be refined below
            "confidence": 0.5,  # Lower confidence for regex extraction
        }

        # Quick keyword-based ledger suggestion from filename + text excerpt
        from app.services.invoice_processing_service import LEDGER_ACCOUNT_KEYWORDS
        search_blob = (filename + " " + text[:500]).lower()
        for account_code, keywords in LEDGER_ACCOUNT_KEYWORDS.items():
            if account_code == '619':
                continue
            if any(kw in search_blob for kw in keywords):
                result["suggested_ledger_account"] = account_code
                break
        
        # Extract invoice number (various patterns)
        invoice_patterns = [
            r'(?:invoice|factuur|factuurnummer|invoice\s*number|nr\.?|no\.?)[\s:]*([A-Z0-9\-/]+)',
            r'(?:invoice|factuur)[\s#]*([0-9]{4,})',
            r'INV[-/]?([0-9]+)',
            r'(?:GIG|ININV)[\s\-]*([0-9]+)',  # Specific patterns like GIG2025032
        ]
        for pattern in invoice_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                result["invoice_number"] = match.group(1).strip()
                break
        
        # Detect credit note
        credit_patterns = [r'credit\s*note', r'kredietnota', r'cn[-_]', r'cr[-_]']
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in credit_patterns):
            result["document_type"] = "credit_note"
        
        # Extract dates (DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD)
        date_patterns = [
            r'(\d{1,2})[/-](\d{1,2})[/-](\d{4})',
            r'(\d{4})[/-](\d{1,2})[/-](\d{1,2})',
        ]
        dates_found = []
        for pattern in date_patterns:
            matches = re.finditer(pattern, text)
            for match in matches:
                try:
                    if len(match.group(1)) == 4:  # YYYY-MM-DD
                        d = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
                    else:  # DD-MM-YYYY
                        d = date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
                    dates_found.append(d)
                except:
                    continue
        
        if dates_found:
            result["issue_date"] = dates_found[0].isoformat()
            if len(dates_found) > 1:
                result["due_date"] = dates_found[1].isoformat()
        
        # Extract amounts (EUR, €, etc.)
        amount_patterns = [
            r'totaal[\s:]*€?\s*([0-9.,]+)',
            r'total[\s:]*€?\s*([0-9.,]+)',
            r'€\s*([0-9.,]+)',
            r'EUR\s*([0-9.,]+)',
        ]
        amounts_found = []
        for pattern in amount_patterns:
            matches = re.finditer(pattern, text, re.IGNORECASE)
            for match in matches:
                try:
                    amount_str = match.group(1).replace('.', '').replace(',', '.')
                    amount = Decimal(amount_str)
                    amounts_found.append(amount)
                except:
                    continue
        
        if amounts_found:
            # Largest amount is usually the total
            result["total_incl_vat"] = max(amounts_found)
            result["amount_payable"] = result["total_incl_vat"]
            
            # Try to find VAT amount
            vat_patterns = [
                r'btw[\s:]*€?\s*([0-9.,]+)',
                r'vat[\s:]*€?\s*([0-9.,]+)',
                r'tva[\s:]*€?\s*([0-9.,]+)',
                r'btw[\s\-]*bedrag[\s:]*€?\s*([0-9.,]+)',
            ]
            for pattern in vat_patterns:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    try:
                        vat_str = match.group(1).replace('.', '').replace(',', '.')
                        result["vat_total"] = Decimal(vat_str)
                        result["subtotal_excl_vat"] = result["total_incl_vat"] - result["vat_total"]
                        break
                    except:
                        pass
            
            # Try to find paid amount
            paid_patterns = [
                r'betaald[\s:]*€?\s*([0-9.,]+)',
                r'paid[\s:]*€?\s*([0-9.,]+)',
                r'amount\s*payable[\s:]*€?\s*([0-9.,]+)',
            ]
            for pattern in paid_patterns:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    try:
                        paid_str = match.group(1).replace('.', '').replace(',', '.')
                        result["paid_amount"] = Decimal(paid_str)
                        result["amount_payable"] = result["total_incl_vat"] - result["paid_amount"]
                        if result["paid_amount"] >= result["total_incl_vat"]:
                            result["payment_status"] = "auto_settled"
                        break
                    except:
                        pass
        
        # Extract supplier name (usually at the top of the document)
        lines = text.split('\n')[:20]  # First 20 lines
        for line in lines:
            line = line.strip()
            if len(line) > 3 and len(line) < 100:
                # Skip common headers
                if not any(skip in line.lower() for skip in ['invoice', 'factuur', 'date', 'datum', 'page', 'pagina']):
                    result["supplier_name"] = line
                    break
        
        # Extract VAT number
        vat_patterns = [
            r'BTW[:\s]*([A-Z]{2}[0-9A-Z\.]+)',
            r'VAT[:\s]*([A-Z]{2}[0-9A-Z\.]+)',
            r'BE[0-9]{2}\.[0-9]{3}\.[0-9]{3}',  # BE format with dots
            r'BE[0-9]{10}',  # BE format without dots
        ]
        for pattern in vat_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                result["supplier_vat_number"] = match.group(1) if match.groups() else match.group(0)
                # Extract country code from VAT number
                if not result.get("supplier_country") and len(result["supplier_vat_number"]) >= 2:
                    result["supplier_country"] = result["supplier_vat_number"][:2].upper()
                break
        
        # Extract IBAN
        iban_pattern = r'IBAN[:\s]*([A-Z]{2}[0-9]{2}[A-Z0-9]{4,30})'
        iban_match = re.search(iban_pattern, text, re.IGNORECASE)
        if iban_match:
            result["payment_iban"] = iban_match.group(1).replace(' ', '').upper()
            result["payment_method"] = "bank_transfer"
        
        # Extract BIC
        bic_pattern = r'BIC[:\s/]*([A-Z]{4}[A-Z]{2}[A-Z0-9]{2}[A-Z0-9]{0,3})'
        bic_match = re.search(bic_pattern, text, re.IGNORECASE)
        if bic_match:
            result["payment_bic"] = bic_match.group(1).upper()
        
        # Extract structured reference
        struct_ref_pattern = r'\+\+\+([0-9]{3}/[0-9]{4}/[0-9]{5})\+\+\+'
        struct_ref_match = re.search(struct_ref_pattern, text)
        if struct_ref_match:
            result["payment_structured_reference"] = struct_ref_match.group(1)
        
        return result
    
    def _parse_date(self, date_str: str) -> Optional[str]:
        """Parse date string to YYYY-MM-DD format."""
        if not date_str:
            return None
        
        # Try various formats
        formats = [
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%Y/%m/%d",
        ]
        
        for fmt in formats:
            try:
                d = datetime.strptime(date_str.strip(), fmt)
                return d.date().isoformat()
            except:
                continue
        
        return None


ocr_service = OCRService()
