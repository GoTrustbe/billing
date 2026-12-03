# GoTrust Billing — Platform Integration Guide

**Base URL:** `https://billing.example.com/api/v1`  
**Issuer ID:** `00000000-0000-0000-0000-000000000000`

---

## Authentication

Every request requires one header:

```
X-API-Key: <your_api_key>
```

---

## Integration Flow (Stripe → GoTrust)

Trigger this flow on `payment_intent.succeeded` (or `checkout.session.completed`).  
**Never create an invoice if the Stripe payment failed.**

### Step 1 — Upsert customer

```
POST /issuers/{issuer_id}/customers
```

```json
{
  "external_id": "<your_internal_user_id>",
  "type": "B2B",
  "legal_name": "Acme BV",
  "email": "finance@acme.be",
  "vat_number": "BE0123456789",
  "address_street": "Kerkstraat 1",
  "address_city": "Gent",
  "address_postal_code": "9000",
  "address_country_code": "BE"
}
```

- `type`: `"B2B"` if VAT number present, otherwise `"B2C"`
- `peppol_participant_id` is **auto-derived** from the VAT number — do not send it
- Uses `external_id` as upsert key — safe to call on every payment

**Response:** save `id` as `gotrust_customer_id`

---

### Step 2 — Create invoice (DRAFT)

```
POST /issuers/{issuer_id}/invoices
Header: Idempotency-Key: <stripe_payment_intent_id>
```

```json
{
  "customer_id": "<gotrust_customer_id>",
  "platform_code": "<YOUR_PLATFORM_CODE>",
  "lines": [
    {
      "description": "Platform subscription — June 2026",
      "quantity": 1,
      "unit_price_excl_vat": 49.00,
      "vat_rate": 0.21,
      "product_code": "SUBSCRIPTION-MONTHLY"
    }
  ],
  "payment_terms_days": 0,
  "stripe_payment_intent_id": "<stripe_pi_id>"
}
```

**Response:** save `id` as `gotrust_invoice_id`

---

### Step 3 — Issue (generate number + PDF)

```
POST /invoices/{gotrust_invoice_id}/issue
```

**Response:** `invoice_number` is now set, PDF is generated.

---

### Step 4 — Send

```
POST /invoices/{gotrust_invoice_id}/send
```

- **B2B + Belgian VAT** → sent via Peppol automatically
- **B2C or foreign** → invoice available as PDF only

**Response:** `peppol_status` = `SENT` or `NOT_SENT`

---

### Step 5 — Mark as paid

```
POST /invoices/{gotrust_invoice_id}/mark-paid
```

---

### Step 6 — Retrieve PDF

```
GET /invoices/{gotrust_invoice_id}/pdf
```

Returns binary PDF (`application/pdf`). Store or serve directly to your customer.

---

## What to store in your database

| Field | Source |
|-------|--------|
| `gotrust_customer_id` | Step 1 response `.id` |
| `gotrust_invoice_id` | Step 2 response `.id` |
| `invoice_number` | Step 3 response `.invoice_number` |
| `peppol_status` | Step 4 response `.peppol_status` |

---

## Peppol delivery status polling

After `/send`, poll `GET /invoices/{id}` and check `peppol_status`:

| Value | Meaning |
|-------|---------|
| `NOT_SENT` | Not sent via Peppol (B2C or no Peppol ID) |
| `SENT` | Transmitted to Peppol network, in transit |
| `DELIVERED` | Confirmed received by customer |
| `FAILED` | Delivery failed → call `/resend` |

Recommended: poll every 30s for 10 min, then every 5 min for 1h.

---

## VAT rates

| Rate | Code | Use for |
|------|------|---------|
| `0.21` | S | Standard — most services |
| `0.06` | S | Reduced — specific goods |
| `0.00` | Z | Zero-rated / exempt |

---

## Error responses

```json
{ "detail": "Error message" }
```

| Code | Meaning |
|------|---------|
| `400` | Wrong state (e.g. sending a DRAFT) |
| `401` | Invalid API key |
| `403` | Access denied |
| `422` | Validation error (missing/wrong field) |

---

## Minimal client (TypeScript)

```typescript
const BASE = "https://billing.example.com/api/v1";
const ISSUER = "00000000-0000-0000-0000-000000000000";

async function req(method: string, path: string, body?: object, idempotencyKey?: string) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: {
      "X-API-Key": process.env.GOTRUST_API_KEY!,
      "Content-Type": "application/json",
      ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`GoTrust ${res.status}: ${await res.text()}`);
  return res.headers.get("content-type")?.includes("json") ? res.json() : res.arrayBuffer();
}

export async function handleStripePayment(payment: {
  stripeId: string;
  userId: string;
  companyName: string;
  email: string;
  vatNumber?: string;
  address: { street: string; city: string; postal: string; country: string };
  amountExclVat: number;
  description: string;
  productCode: string;
}) {
  // 1. Upsert customer
  const customer = await req("POST", `/issuers/${ISSUER}/customers`, {
    external_id: payment.userId,
    type: payment.vatNumber ? "B2B" : "B2C",
    legal_name: payment.companyName,
    email: payment.email,
    vat_number: payment.vatNumber,
    address_street: payment.address.street,
    address_city: payment.address.city,
    address_postal_code: payment.address.postal,
    address_country_code: payment.address.country,
  });

  // 2. Create draft
  const draft = await req("POST", `/issuers/${ISSUER}/invoices`, {
    customer_id: customer.id,
    platform_code: process.env.GOTRUST_PLATFORM_CODE,
    lines: [{
      description: payment.description,
      quantity: 1,
      unit_price_excl_vat: payment.amountExclVat,
      vat_rate: 0.21,
      product_code: payment.productCode,
    }],
    payment_terms_days: 0,
    stripe_payment_intent_id: payment.stripeId,
  }, payment.stripeId);

  // 3. Issue
  const issued = await req("POST", `/invoices/${draft.id}/issue`);

  // 4. Send (Peppol for B2B BE, otherwise PDF only)
  const sent = await req("POST", `/invoices/${issued.id}/send`);

  // 5. Mark paid
  await req("POST", `/invoices/${sent.id}/mark-paid`);

  // 6. Get PDF
  const pdf = await req("GET", `/invoices/${sent.id}/pdf`) as ArrayBuffer;

  return {
    gotrust_customer_id: customer.id,
    gotrust_invoice_id: sent.id,
    invoice_number: issued.invoice_number,
    peppol_status: sent.peppol_status,
    pdf: Buffer.from(pdf),
  };
}
```

---

## Minimal client (Python)

```python
import httpx, os

BASE = "https://billing.example.com/api/v1"
ISSUER = "00000000-0000-0000-0000-000000000000"
HEADERS = {"X-API-Key": os.environ["GOTRUST_API_KEY"]}

async def handle_stripe_payment(stripe_id, user_id, company_name, email,
                                 amount_excl_vat, description, product_code,
                                 vat_number=None, street="", city="", postal="", country="BE"):
    async with httpx.AsyncClient(timeout=30) as c:
        # 1. Upsert customer
        r = await c.post(f"{BASE}/issuers/{ISSUER}/customers", headers=HEADERS, json={
            "external_id": user_id, "type": "B2B" if vat_number else "B2C",
            "legal_name": company_name, "email": email, "vat_number": vat_number,
            "address_street": street, "address_city": city,
            "address_postal_code": postal, "address_country_code": country,
        })
        customer_id = r.raise_for_status().json()["id"]

        # 2-5. Create → issue → send → mark-paid
        draft = (await c.post(f"{BASE}/issuers/{ISSUER}/invoices", headers={
            **HEADERS, "Idempotency-Key": stripe_id}, json={
            "customer_id": customer_id, "platform_code": os.environ["GOTRUST_PLATFORM_CODE"],
            "lines": [{"description": description, "quantity": 1,
                       "unit_price_excl_vat": amount_excl_vat, "vat_rate": 0.21,
                       "product_code": product_code}],
            "payment_terms_days": 0, "stripe_payment_intent_id": stripe_id,
        })).raise_for_status().json()

        for action in ["issue", "send", "mark-paid"]:
            resp = (await c.post(f"{BASE}/invoices/{draft['id']}/{action}", headers=HEADERS)).raise_for_status().json()

        # 6. PDF
        pdf = (await c.get(f"{BASE}/invoices/{draft['id']}/pdf", headers=HEADERS)).raise_for_status().content
        return {"invoice_number": resp["invoice_number"], "pdf": pdf}
```

---

*GoTrust BV — billing@example.com*
