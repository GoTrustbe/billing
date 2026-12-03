# API Examples

This document provides practical examples for using the Central Invoicing & Peppol Hub API.

## Base URL

All examples assume the API is running at `http://localhost:8000/api/v1`

## Authentication

All requests (except health check) require an API key in the header:

```
X-API-Key: your-api-key-here
```

Admin endpoints require the admin API key:

```
X-API-Key: your-admin-api-key-here
```

## Examples

### 1. Create Issuer (Admin)

```bash
curl -X POST "http://localhost:8000/api/v1/issuers" \
  -H "X-API-Key: admin-key" \
  -H "Content-Type: application/json" \
  -d '{
    "legal_name": "NormNest BV",
    "trade_name": "NormNest",
    "address_street": "Example Street 123",
    "address_city": "Brussels",
    "address_postal_code": "1000",
    "address_country_code": "BE",
    "vat_number": "BE0123456789",
    "bank_iban": "BE68539007547034",
    "bank_bic": "GKCCBEBB",
    "bank_name": "Example Bank",
    "invoice_prefix": "NN",
    "invoice_sequence_scope": "YEARLY",
    "peppol_participant_id": "0208:BE0123456789"
  }'
```

### 2. Create API Client (Admin)

```bash
curl -X POST "http://localhost:8000/api/v1/issuers/{issuer_id}/clients" \
  -H "X-API-Key: admin-key" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Samenveilig Platform",
    "platform_code": "SAMENVEILIG",
    "api_key": "generated-secure-key-12345"
  }'
```

### 3. Create Customer

```bash
curl -X POST "http://localhost:8000/api/v1/issuers/{issuer_id}/customers" \
  -H "X-API-Key: platform-api-key" \
  -H "Content-Type: application/json" \
  -d '{
    "external_id": "customer-123",
    "type": "B2B",
    "legal_name": "Client Company BV",
    "email": "billing@client.com",
    "phone": "+32 2 123 45 67",
    "address_street": "Client Street 456",
    "address_city": "Antwerp",
    "address_postal_code": "2000",
    "address_country_code": "BE",
    "vat_number": "BE0987654321",
    "peppol_participant_id": "0208:BE0987654321"
  }'
```

### 4. Create Invoice (Draft)

```bash
curl -X POST "http://localhost:8000/api/v1/issuers/{issuer_id}/invoices" \
  -H "X-API-Key: platform-api-key" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: unique-key-12345" \
  -d '{
    "customer_id": "customer-uuid",
    "platform_code": "SAMENVEILIG",
    "channel": "API",
    "cost_center": "MARKETING",
    "campaign_code": "SUMMER2024",
    "external_reference": "platform-invoice-123",
    "lines": [
      {
        "description": "Service fee - Monthly subscription",
        "quantity": 1,
        "unit_price_excl_vat": 100.00,
        "vat_rate": 0.21,
        "product_code": "SERVICE-001"
      },
      {
        "description": "Setup fee",
        "quantity": 1,
        "unit_price_excl_vat": 50.00,
        "vat_rate": 0.21,
        "product_code": "SETUP-001"
      }
    ],
    "due_date": "2024-02-15",
    "notes": "Payment terms: 30 days",
    "stripe_payment_intent_id": "pi_1234567890"
  }'
```

### 5. Issue Invoice

```bash
curl -X POST "http://localhost:8000/api/v1/invoices/{invoice_id}/issue" \
  -H "X-API-Key: platform-api-key"
```

This will:
- Assign an invoice number (e.g., `NN-2024-000123`)
- Calculate and lock totals
- Generate PDF
- Generate Peppol XML

### 6. Send Invoice

```bash
curl -X POST "http://localhost:8000/api/v1/invoices/{invoice_id}/send" \
  -H "X-API-Key: platform-api-key"
```

This will:
- For B2B customers with Peppol ID: Send via Peppol
- For others: Send via email (if email available)

### 7. Get Invoice PDF

```bash
curl -X GET "http://localhost:8000/api/v1/invoices/{invoice_id}/pdf" \
  -H "X-API-Key: platform-api-key" \
  --output invoice.pdf
```

### 8. Get Invoice Details

```bash
curl -X GET "http://localhost:8000/api/v1/invoices/{invoice_id}" \
  -H "X-API-Key: platform-api-key"
```

### 9. List Invoices

```bash
curl -X GET "http://localhost:8000/api/v1/issuers/{issuer_id}/invoices?date_from=2024-01-01&date_to=2024-01-31&platform_code=SAMENVEILIG&status=ISSUED" \
  -H "X-API-Key: platform-api-key"
```

### 10. Mark Invoice as Paid

```bash
curl -X POST "http://localhost:8000/api/v1/invoices/{invoice_id}/mark-paid" \
  -H "X-API-Key: platform-api-key"
```

### 11. Get Revenue Report

```bash
curl -X GET "http://localhost:8000/api/v1/issuers/{issuer_id}/reports/revenue?date_from=2024-01-01&date_to=2024-01-31&group_by=platform_code" \
  -H "X-API-Key: platform-api-key"
```

### 12. Get Monthly Revenue

```bash
curl -X GET "http://localhost:8000/api/v1/issuers/{issuer_id}/reports/revenue/monthly?year=2024&platform_code=SAMENVEILIG" \
  -H "X-API-Key: platform-api-key"
```

### 13. Create Manual Invoice (Admin)

```bash
curl -X POST "http://localhost:8000/api/v1/admin/issuers/{issuer_id}/invoices/manual" \
  -H "X-API-Key: admin-key" \
  -H "Content-Type: application/json" \
  -d '{
    "customer": {
      "type": "B2B",
      "legal_name": "Consultancy Client BV",
      "email": "billing@consultancy-client.com",
      "vat_number": "BE0123456789"
    },
    "platform_code": "MANUAL",
    "channel": "WEB",
    "lines": [
      {
        "description": "Consultancy hours - January 2024",
        "quantity": 8,
        "unit_price_excl_vat": 150.00,
        "vat_rate": 0.21,
        "product_code": "CONSULT-001"
      }
    ],
    "due_date": "2024-02-15",
    "notes": "Consultancy work",
    "auto_issue": true
  }'
```

## Python Example

```python
import httpx

BASE_URL = "http://localhost:8000/api/v1"
API_KEY = "your-api-key"

headers = {
    "X-API-Key": API_KEY,
    "Content-Type": "application/json"
}

# Create invoice
response = httpx.post(
    f"{BASE_URL}/issuers/{issuer_id}/invoices",
    headers=headers,
    json={
        "customer_id": "customer-uuid",
        "platform_code": "SAMENVEILIG",
        "channel": "API",
        "lines": [
            {
                "description": "Service fee",
                "quantity": 1,
                "unit_price_excl_vat": 100.00,
                "vat_rate": 0.21,
                "product_code": "SERVICE-001"
            }
        ]
    }
)

invoice = response.json()
invoice_id = invoice["id"]

# Issue invoice
httpx.post(
    f"{BASE_URL}/invoices/{invoice_id}/issue",
    headers=headers
)

# Send invoice
httpx.post(
    f"{BASE_URL}/invoices/{invoice_id}/send",
    headers=headers
)
```

## Error Responses

All errors follow this format:

```json
{
  "detail": "Error message here"
}
```

Common status codes:
- `400`: Bad Request (validation error)
- `401`: Unauthorized (invalid API key)
- `403`: Forbidden (access denied)
- `404`: Not Found (resource doesn't exist)
- `500`: Internal Server Error



