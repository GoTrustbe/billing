# API Integration Guide

**Central Invoicing & Peppol Hub - API Documentation**

Version: 1.0.0  
Last Updated: January 2026

---

## Table of Contents

1. [Overview](#overview)
2. [Authentication](#authentication)
3. [Base URL & Versioning](#base-url--versioning)
4. [API Endpoints](#api-endpoints)
5. [Data Models](#data-models)
6. [Error Handling](#error-handling)
7. [Best Practices](#best-practices)
8. [Code Examples](#code-examples)
9. [Webhooks](#webhooks)

---

## Overview

This API allows platforms to integrate with the Central Invoicing & Peppol Hub for:

- Creating and managing invoices
- Sending invoices via Peppol (B2B) or Email (B2C)
- Managing customers and products
- Creating credit notes
- Retrieving invoices and documents

### Features

- **Peppol BIS Billing 3** compliant UBL 2.1 XML generation
- **Dual invoice numbering**: Global issuer-level + platform-specific
- **Automatic PDF generation**
- **Email delivery** for B2C customers
- **Peppol delivery** for B2B customers via Maventa
- **Credit notes** support
- **Audit logging** for all operations

---

## Authentication

### API Key Authentication

All API requests require authentication using an API key in the `X-API-Key` header.

```http
X-API-Key: your-api-key-here
```

### Getting an API Key

1. Contact your administrator to create a **Platform Code** (API Client) for your platform
2. The administrator will provide you with:
   - **API Key**: A secure token for authentication
   - **Issuer ID**: The issuer you'll be creating invoices for
   - **Platform Code**: Your unique platform identifier

### JWT Token Authentication (Optional)

For better performance, you can exchange your API key for a JWT token:

**Request:**
```http
POST /api/v1/auth/session
X-API-Key: your-api-key-here
```

**Response:**
```json
{
  "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "role": "client",
  "issuer_id": "00000000-0000-0000-0000-000000000000",
  "scopes": ["invoices:read", "invoices:create", "customers:read"],
  "expires_at": "2026-01-04T18:00:00Z"
}
```

Then use the token in subsequent requests:
```http
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
```

---

## Base URL & Versioning

### Base URL

- **Production**: `https://billing.example.com`
- **Staging**: `https://billing-staging.example.com`

### API Version

All endpoints are prefixed with `/api/v1`

**Example:**
```
https://billing.example.com/api/v1/invoices
```

### Content Type

All requests and responses use `application/json`:

```http
Content-Type: application/json
Accept: application/json
```

---

## API Endpoints

### Registration

#### Register New Issuer (Self-Registration)
```http
POST /api/v1/register/issuer
Content-Type: application/json
```

> **Disabled by default.** This endpoint needs no authentication: when it is on, anyone who can
> reach the API can create an issuer and receive an API key. It answers `403` unless
> `ALLOW_SELF_REGISTRATION=true` is set. Leave it off unless you deliberately run this as a
> service for others, and then only behind rate limiting and an approval step.

**Request:**
```json
{
  "legal_name": "Acme Corporation BV",
  "trade_name": "Acme Corp",
  "address_street": "Main Street 123",
  "address_city": "Brussels",
  "address_postal_code": "1000",
  "address_country_code": "BE",
  "vat_number": "BE0123456789",
  "bank_iban": "BE68539007547034",
  "bank_bic": "GKCCBEBB",
  "invoice_prefix": "ACME",
  "invoice_sequence_scope": "YEARLY",
  "peppol_participant_id": "0208:BE0123456789"
}
```

**Response:**
```json
{
  "issuer": {
    "id": "00000000-0000-0000-0000-000000000000",
    "legal_name": "Acme Corporation BV",
    "trade_name": "Acme Corp",
    "vat_number": "BE0123456789",
    "invoice_prefix": "ACME"
  },
  "api_client": {
    "id": "client-uuid",
    "name": "Acme Corporation BV",
    "platform_code": "ACME"
  },
  "api_key": "generated-api-key-here",
  "message": "Issuer registered successfully. Save your API key - it will not be shown again."
}
```

**Important:** The API key is only returned once during registration. Save it immediately!

**Note:** If an issuer with the same VAT number already exists, registration will fail.

---

### Authentication

#### Create Session
```http
POST /api/v1/auth/session
X-API-Key: your-api-key
```

#### Get Current User
```http
GET /api/v1/auth/me
Authorization: Bearer {token}
# OR
X-API-Key: your-api-key
```

---

### Customers

#### Create Customer
```http
POST /api/v1/issuers/{issuer_id}/customers
X-API-Key: your-api-key
Content-Type: application/json

{
  "external_id": "CUST-001",
  "legal_name": "Acme Corporation",
  "person_name": "John Doe",
  "email": "john@acme.com",
  "phone": "+32 123 456 789",
  "address_street": "Main Street 123",
  "address_city": "Brussels",
  "address_postal_code": "1000",
  "address_country_code": "BE",
  "vat_number": "BE0123456789",
  "peppol_participant_id": "0208:BE0123456789",
  "customer_type": "B2B"
}
```

**Note:** If `external_id` is provided and a customer with that ID already exists, the customer will be **updated** instead of created.

#### List Customers
```http
GET /api/v1/issuers/{issuer_id}/customers?search=acme&limit=20
X-API-Key: your-api-key
```

#### Get Customer
```http
GET /api/v1/customers/{customer_id}
X-API-Key: your-api-key
```

#### Update Customer
```http
PATCH /api/v1/customers/{customer_id}
X-API-Key: your-api-key
Content-Type: application/json

{
  "email": "newemail@acme.com",
  "phone": "+32 987 654 321"
}
```

#### Delete Customer
```http
DELETE /api/v1/customers/{customer_id}
X-API-Key: your-api-key
```

---

### Products

#### Create Product
```http
POST /api/v1/issuers/{issuer_id}/products
X-API-Key: your-api-key
Content-Type: application/json

{
  "product_code": "PROD-001",
  "description": "Premium Subscription",
  "unit_price": 99.99,
  "vat_rate": 21.00,
  "currency": "EUR",
  "is_active": true
}
```

#### List Products
```http
GET /api/v1/issuers/{issuer_id}/products?is_active=true&search=premium
X-API-Key: your-api-key
```

#### Get Product
```http
GET /api/v1/products/{product_id}
X-API-Key: your-api-key
```

#### Update Product
```http
PATCH /api/v1/products/{product_id}
X-API-Key: your-api-key
Content-Type: application/json

{
  "unit_price": 129.99,
  "is_active": false
}
```

#### Delete Product
```http
DELETE /api/v1/products/{product_id}
X-API-Key: your-api-key
```

---

### Invoices

#### Create Invoice (Draft)
```http
POST /api/v1/issuers/{issuer_id}/invoices
X-API-Key: your-api-key
Content-Type: application/json
Idempotency-Key: unique-request-id-12345  # Optional

{
  "customer_id": "customer-uuid-here",
  "platform_code": "YOUR-PLATFORM-CODE",
  "external_reference": "ORDER-12345",
  "channel": "online",
  "cost_center": "sales",
  "campaign_code": "SUMMER2025",
  "due_date": "2026-02-15",
  "payment_terms_days": 30,
  "notes": "Payment terms: 30 days",
  "lines": [
    {
      "product_code": "PROD-001",
      "description": "Premium Subscription - Monthly",
      "quantity": 1,
      "unit_price_excl_vat": 99.99,
      "vat_rate": 21.00,
      "line_number": 1
    },
    {
      "product_code": "PROD-002",
      "description": "Setup Fee",
      "quantity": 1,
      "unit_price_excl_vat": 50.00,
      "vat_rate": 21.00,
      "line_number": 2
    }
  ]
}
```

**Response:**
```json
{
  "id": "invoice-uuid",
  "invoice_number": null,
  "platform_invoice_number": null,
  "status": "DRAFT",
  "type": "INVOICE",
  "customer_id": "customer-uuid",
  "issuer_id": "issuer-uuid",
  "platform_code": "YOUR-PLATFORM-CODE",
  "total_excl_vat": 149.99,
  "total_vat": 31.50,
  "total_incl_vat": 181.49,
  "currency": "EUR",
  "issue_date": null,
  "due_date": "2026-02-15",
  "created_at": "2026-01-03T18:00:00Z",
  "updated_at": "2026-01-03T18:00:00Z"
}
```

#### Issue Invoice
```http
POST /api/v1/invoices/{invoice_id}/issue
X-API-Key: your-api-key
```

This will:
- Generate invoice numbers (global + platform-specific)
- Create PDF
- Change status from `DRAFT` → `ISSUED`

**Response:** Invoice object with `invoice_number` and `platform_invoice_number` populated.

#### Send Invoice
```http
POST /api/v1/invoices/{invoice_id}/send
X-API-Key: your-api-key
```

This will:
- **B2B customers** (with `peppol_participant_id`): Send via Peppol/Maventa
- **B2C customers** (without `peppol_participant_id`): Send via Email

Status changes: `ISSUED` → `SENT` or `DELIVERED`

#### List Invoices
```http
GET /api/v1/issuers/{issuer_id}/invoices?page=1&limit=25&sort=-created_at&status=ISSUED&type=INVOICE
X-API-Key: your-api-key
```

**Query Parameters:**
- `page`: Page number (default: 1)
- `limit`: Items per page (default: 25, max: 100)
- `sort`: Sort field with direction (`-created_at` = descending, `created_at` = ascending)
- `status`: Filter by status (`DRAFT`, `ISSUED`, `SENT`, `DELIVERED`, `PAID`)
- `type`: Filter by type (`INVOICE`, `CREDIT_NOTE`)
- `search`: Search in invoice number, customer name, etc.

#### Get Invoice
```http
GET /api/v1/invoices/{invoice_id}
X-API-Key: your-api-key
```

#### Update Invoice (Draft only)
```http
PATCH /api/v1/invoices/{invoice_id}
X-API-Key: your-api-key
Content-Type: application/json

{
  "due_date": "2026-03-15",
  "notes": "Updated payment terms"
}
```

**Note:** Only invoices with status `DRAFT` can be updated.

#### Delete Invoice (Draft only)
```http
DELETE /api/v1/invoices/{invoice_id}
X-API-Key: your-api-key
```

**Note:** Only invoices with status `DRAFT` can be deleted.

#### Mark Invoice as Paid
```http
POST /api/v1/invoices/{invoice_id}/mark-paid
X-API-Key: your-api-key
Content-Type: application/json

{
  "paid_date": "2026-01-15",
  "payment_reference": "PAY-12345"
}
```

#### Create Credit Note
```http
POST /api/v1/invoices/{invoice_id}/credit-note
X-API-Key: your-api-key
Content-Type: application/json

{
  "reason": "Product returned",
  "lines": [
    {
      "product_code": "PROD-001",
      "description": "Premium Subscription - Refund",
      "quantity": 1,
      "unit_price_excl_vat": 99.99,
      "vat_rate": 21.00,
      "line_number": 1
    }
  ]
}
```

**Note:** Credit notes use **positive quantities** but **negative amounts** are calculated automatically.

---

### Documents

#### Get Invoice PDF
```http
GET /api/v1/invoices/{invoice_id}/pdf
X-API-Key: your-api-key
```

Returns: PDF file (binary)

#### Get Invoice Peppol XML
```http
GET /api/v1/invoices/{invoice_id}/peppol-xml
X-API-Key: your-api-key
```

Returns: UBL 2.1 XML file (text/xml)

#### List Documents
```http
GET /api/v1/documents?issuer_id={issuer_id}&page=1&limit=25
X-API-Key: your-api-key
```

#### Get Document
```http
GET /api/v1/documents/{document_id}
X-API-Key: your-api-key
```

---

### Reports

#### Revenue Report
```http
GET /api/v1/issuers/{issuer_id}/reports/revenue?date_from=2026-01-01&date_to=2026-01-31
X-API-Key: your-api-key
```

#### Monthly Revenue Report
```http
GET /api/v1/issuers/{issuer_id}/reports/revenue/monthly?year=2026
X-API-Key: your-api-key
```

#### Export Invoices CSV
```http
GET /api/v1/issuers/{issuer_id}/exports/invoices.csv?date_from=2026-01-01&date_to=2026-01-31
X-API-Key: your-api-key
```

---

## Data Models

### Customer

```typescript
interface Customer {
  id: string;                    // UUID
  issuer_id: string;             // UUID
  external_id?: string;           // Your platform's customer ID
  legal_name?: string;            // Company name (B2B)
  person_name?: string;           // Person name (B2C)
  email: string;                 // Required
  phone?: string;
  address_street?: string;
  address_city?: string;
  address_postal_code?: string;
  address_country_code?: string;  // ISO 3166-1 alpha-2 (e.g., "BE")
  vat_number?: string;           // VAT number (B2B)
  peppol_participant_id?: string; // Format: "0208:BE0123456789" (B2B)
  type: "B2B" | "B2C";            // Customer type
  created_at: string;            // ISO 8601
  updated_at: string;            // ISO 8601
}
```

### Product

```typescript
interface Product {
  id: string;                    // UUID
  issuer_id: string;             // UUID
  product_code: string;           // Unique per issuer
  description: string;
  unit_price: number;            // Decimal (e.g., 99.99)
  vat_rate: number;              // Percentage (e.g., 21.00)
  currency: string;               // ISO 4217 (e.g., "EUR")
  is_active: boolean;
  created_at: string;            // ISO 8601
  updated_at: string;            // ISO 8601
}
```

### Invoice

```typescript
interface Invoice {
  id: string;                    // UUID
  invoice_number: string;         // Global invoice number (e.g., "GT-BEHOST-00-00001")
  platform_invoice_number?: string; // Platform-specific number (e.g., "BE-HOSTED0001")
  status: "DRAFT" | "ISSUED" | "SENT" | "DELIVERED" | "PAID";
  type: "INVOICE" | "CREDIT_NOTE";
  customer_id: string;           // UUID
  issuer_id: string;             // UUID
  platform_code: string;          // Your platform code
  external_reference?: string;    // Your order/reference ID
  channel?: string;               // e.g., "online", "phone"
  cost_center?: string;
  campaign_code?: string;
  total_excl_vat: number;         // Decimal
  total_vat: number;              // Decimal
  total_incl_vat: number;         // Decimal
  currency: string;               // ISO 4217
  issue_date?: string;            // ISO 8601
  due_date?: string;              // ISO 8601
  paid_date?: string;             // ISO 8601
  sent_at?: string;               // ISO 8601
  notes?: string;
  lines: InvoiceLine[];
  created_at: string;            // ISO 8601
  updated_at: string;            // ISO 8601
}

interface InvoiceLine {
  id: string;                     // UUID
  invoice_id: string;             // UUID
  line_no: number;                // Line number (1, 2, 3, ...)
  product_code: string;
  description: string;
  quantity: number;               // Decimal (positive for credit notes too)
  unit_price_excl_vat: number;   // Decimal
  vat_rate: number;               // Percentage
  vat_amount: number;             // Decimal
  line_total_excl_vat: number;   // Decimal
  line_total_incl_vat: number;    // Decimal
  metadata_json?: object;         // Optional metadata
}
```

### Invoice Create Request

```typescript
interface InvoiceCreate {
  customer_id: string;            // UUID - Required
  platform_code: string;          // Your platform code - Required
  external_reference?: string;   // Your order/reference ID
  channel?: string;
  cost_center?: string;
  campaign_code?: string;
  due_date?: string;             // ISO 8601 (YYYY-MM-DD)
  payment_terms_days?: number;    // e.g., 30
  notes?: string;
  lines: InvoiceLineCreate[];    // At least 1 line required
}

interface InvoiceLineCreate {
  product_code: string;           // Product code (required)
  description: string;            // Required
  quantity: number;              // Decimal, positive
  unit_price_excl_vat: number;   // Decimal (price excluding VAT)
  vat_rate: number;              // Percentage (e.g., 21.00)
  line_number: number;           // Sequential (1, 2, 3, ...)
  metadata_json?: object;        // Optional metadata
}
```

---

## Error Handling

### HTTP Status Codes

- `200 OK`: Success
- `201 Created`: Resource created successfully
- `204 No Content`: Success (no response body)
- `400 Bad Request`: Invalid request data
- `401 Unauthorized`: Missing or invalid API key
- `403 Forbidden`: Access denied
- `404 Not Found`: Resource not found
- `422 Unprocessable Entity`: Validation error
- `500 Internal Server Error`: Server error
- `502 Bad Gateway`: External service error (e.g., email/Peppol)

### Error Response Format

```json
{
  "detail": "Error message here"
}
```

**Validation Error (422):**
```json
{
  "detail": [
    {
      "type": "missing",
      "loc": ["body", "customer_id"],
      "msg": "Field required",
      "input": null
    }
  ]
}
```

### Common Errors

| Status | Error | Solution |
|--------|-------|----------|
| 401 | `API key required` | Include `X-API-Key` header |
| 401 | `Invalid API key` | Check API key is correct |
| 403 | `Access denied to this issuer` | Verify API key belongs to correct issuer |
| 404 | `Customer not found` | Check `customer_id` is correct |
| 400 | `Cannot send invoice in status DRAFT` | Issue invoice first (`/issue` endpoint) |
| 400 | `Platform code already exists` | Use different platform code |
| 422 | `Field required` | Check request body includes all required fields |

---

## Best Practices

### 1. Idempotency

Use `Idempotency-Key` header for invoice creation to prevent duplicates:

```http
POST /api/v1/issuers/{issuer_id}/invoices
X-API-Key: your-api-key
Idempotency-Key: order-12345-unique-id
```

### 2. Error Handling

Always check HTTP status codes and handle errors gracefully:

```javascript
try {
  const response = await fetch(url, options);
  if (!response.ok) {
    const error = await response.json();
    console.error('API Error:', error.detail);
    // Handle error
  }
  const data = await response.json();
} catch (error) {
  console.error('Network error:', error);
}
```

### 3. Rate Limiting

The API may implement rate limiting. If you receive `429 Too Many Requests`, implement exponential backoff:

```javascript
async function fetchWithRetry(url, options, maxRetries = 3) {
  for (let i = 0; i < maxRetries; i++) {
    try {
      const response = await fetch(url, options);
      if (response.status === 429 && i < maxRetries - 1) {
        const delay = Math.pow(2, i) * 1000; // Exponential backoff
        await new Promise(resolve => setTimeout(resolve, delay));
        continue;
      }
      return response;
    } catch (error) {
      if (i === maxRetries - 1) throw error;
    }
  }
}
```

### 4. Customer Management

- Use `external_id` to link your platform's customer IDs
- Update customers instead of creating duplicates
- Always provide `peppol_participant_id` for B2B customers

### 5. Invoice Workflow

1. **Create** invoice (status: `DRAFT`)
2. **Issue** invoice (status: `ISSUED`, generates numbers)
3. **Send** invoice (status: `SENT`/`DELIVERED`)

### 6. Platform Code

- Always use your assigned `platform_code` when creating invoices
- Platform code is normalized to uppercase automatically
- Used for platform-specific invoice numbering

---

## Code Examples

### JavaScript/TypeScript (Fetch API)

```typescript
const API_BASE_URL = 'https://billing.example.com/api/v1';
const API_KEY = 'your-api-key-here';
const ISSUER_ID = 'your-issuer-id-here';

// Helper function
async function apiRequest(endpoint: string, options: RequestInit = {}) {
  const url = `${API_BASE_URL}${endpoint}`;
  const headers = {
    'X-API-Key': API_KEY,
    'Content-Type': 'application/json',
    ...options.headers,
  };

  const response = await fetch(url, { ...options, headers });
  
  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.detail || `HTTP ${response.status}`);
  }
  
  return response.json();
}

// Create Customer
async function createCustomer(customerData: any) {
  return apiRequest(`/issuers/${ISSUER_ID}/customers`, {
    method: 'POST',
    body: JSON.stringify(customerData),
  });
}

// Create Invoice
async function createInvoice(invoiceData: any) {
  return apiRequest(`/issuers/${ISSUER_ID}/invoices`, {
    method: 'POST',
    headers: {
      'Idempotency-Key': `order-${Date.now()}`,
    },
    body: JSON.stringify(invoiceData),
  });
}

// Issue Invoice
async function issueInvoice(invoiceId: string) {
  return apiRequest(`/invoices/${invoiceId}/issue`, {
    method: 'POST',
  });
}

// Send Invoice
async function sendInvoice(invoiceId: string) {
  return apiRequest(`/invoices/${invoiceId}/send`, {
    method: 'POST',
  });
}

// Complete workflow
async function createAndSendInvoice(orderData: any) {
  try {
    // 1. Ensure customer exists
    let customer = await createCustomer({
      external_id: orderData.customerId,
      email: orderData.email,
      legal_name: orderData.companyName,
      customer_type: 'B2B',
      peppol_participant_id: orderData.peppolId,
    });

    // 2. Create invoice
    const invoice = await createInvoice({
      customer_id: customer.id,
      platform_code: 'YOUR-PLATFORM-CODE',
      external_reference: orderData.orderId,
      due_date: orderData.dueDate,
      lines: orderData.items.map((item: any, index: number) => ({
        product_code: item.productCode,
        description: item.description,
        quantity: item.quantity,
        unit_price_excl_vat: item.price,
        vat_rate: 21.00,
        line_number: index + 1,
      })),
    });

    // 3. Issue invoice
    const issuedInvoice = await issueInvoice(invoice.id);

    // 4. Send invoice
    const sentInvoice = await sendInvoice(issuedInvoice.id);

    console.log('Invoice sent:', sentInvoice.invoice_number);
    return sentInvoice;
  } catch (error) {
    console.error('Error creating invoice:', error);
    throw error;
  }
}
```

### Python (requests)

```python
import requests
from typing import Dict, Any, Optional

API_BASE_URL = "https://billing.example.com/api/v1"
API_KEY = "your-api-key-here"
ISSUER_ID = "your-issuer-id-here"

headers = {
    "X-API-Key": API_KEY,
    "Content-Type": "application/json",
}

def api_request(method: str, endpoint: str, data: Optional[Dict] = None) -> Dict[str, Any]:
    """Make API request with error handling."""
    url = f"{API_BASE_URL}{endpoint}"
    response = requests.request(method, url, headers=headers, json=data)
    response.raise_for_status()
    return response.json()

def create_customer(customer_data: Dict[str, Any]) -> Dict[str, Any]:
    """Create or update customer."""
    return api_request("POST", f"/issuers/{ISSUER_ID}/customers", customer_data)

def create_invoice(invoice_data: Dict[str, Any], idempotency_key: Optional[str] = None) -> Dict[str, Any]:
    """Create invoice."""
    request_headers = headers.copy()
    if idempotency_key:
        request_headers["Idempotency-Key"] = idempotency_key
    url = f"{API_BASE_URL}/issuers/{ISSUER_ID}/invoices"
    response = requests.post(url, headers=request_headers, json=invoice_data)
    response.raise_for_status()
    return response.json()

def issue_invoice(invoice_id: str) -> Dict[str, Any]:
    """Issue invoice."""
    return api_request("POST", f"/invoices/{invoice_id}/issue")

def send_invoice(invoice_id: str) -> Dict[str, Any]:
    """Send invoice."""
    return api_request("POST", f"/invoices/{invoice_id}/send")

# Complete workflow
def create_and_send_invoice(order_data: Dict[str, Any]) -> Dict[str, Any]:
    """Create and send invoice in one workflow."""
    # 1. Ensure customer exists
    customer = create_customer({
        "external_id": order_data["customer_id"],
        "email": order_data["email"],
        "legal_name": order_data.get("company_name"),
        "customer_type": "B2B",
        "peppol_participant_id": order_data.get("peppol_id"),
    })
    
    # 2. Create invoice
    invoice = create_invoice({
        "customer_id": customer["id"],
        "platform_code": "YOUR-PLATFORM-CODE",
        "external_reference": order_data["order_id"],
        "due_date": order_data["due_date"],
        "lines": [
            {
                "product_code": item["product_code"],
                "description": item["description"],
                "quantity": item["quantity"],
                "unit_price_excl_vat": item["price"],
                "vat_rate": 21.00,
                "line_number": idx + 1,
            }
            for idx, item in enumerate(order_data["items"])
        ],
    }, idempotency_key=f"order-{order_data['order_id']}")
    
    # 3. Issue invoice
    issued_invoice = issue_invoice(invoice["id"])
    
    # 4. Send invoice
    sent_invoice = send_invoice(issued_invoice["id"])
    
    print(f"Invoice sent: {sent_invoice['invoice_number']}")
    return sent_invoice
```

### cURL Examples

```bash
# Create Customer
curl -X POST "https://billing.example.com/api/v1/issuers/{issuer_id}/customers" \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{
    "external_id": "CUST-001",
    "email": "customer@example.com",
    "legal_name": "Acme Corp",
    "customer_type": "B2B",
    "peppol_participant_id": "0208:BE0123456789"
  }'

# Create Invoice
curl -X POST "https://billing.example.com/api/v1/issuers/{issuer_id}/invoices" \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: order-12345" \
  -d '{
    "customer_id": "customer-uuid",
    "platform_code": "YOUR-PLATFORM-CODE",
    "external_reference": "ORDER-12345",
    "due_date": "2026-02-15",
    "lines": [
      {
        "product_code": "PROD-001",
        "description": "Product A",
        "quantity": 1,
        "unit_price_excl_vat": 99.99,
        "vat_rate": 21.00,
        "line_number": 1
      }
    ]
  }'

# Issue Invoice
curl -X POST "https://billing.example.com/api/v1/invoices/{invoice_id}/issue" \
  -H "X-API-Key: your-api-key"

# Send Invoice
curl -X POST "https://billing.example.com/api/v1/invoices/{invoice_id}/send" \
  -H "X-API-Key: your-api-key"
```

---

## Webhooks

### Inbound Webhooks (Maventa)

The platform receives webhooks from Maventa for Peppol delivery status updates:

```http
POST /api/v1/webhooks/maventa/inbound
Content-Type: application/json
```

**Note:** Webhook endpoints are configured server-side. Contact support for webhook URL configuration.

---

## Support & Contact

For API support, integration questions, or to report issues:

- **Email**: billing@example.com
- **Documentation**: This guide
- **API Base URL**: `https://billing.example.com/api/v1`

---

## Changelog

### Version 1.0.0 (January 2026)
- Initial API release
- Invoice creation and management
- Peppol B2B integration
- Email B2C delivery
- Credit notes support
- Dual invoice numbering
- Customer and product management

---

**Last Updated:** January 3, 2026

