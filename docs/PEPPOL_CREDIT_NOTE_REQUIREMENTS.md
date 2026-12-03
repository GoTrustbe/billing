# Peppol BIS Billing 3 Credit Note Requirements

## Overzicht

Een creditnota (Credit Note) in Peppol BIS Billing 3 moet voldoen aan specifieke UBL 2.1 vereisten. Dit document beschrijft wat nodig is voor een volledig conforme creditnota.

## Belangrijkste Verschillen met Factuur

### 1. Document Type
- **Factuur**: `InvoiceTypeCode = "380"` (Commercial Invoice)
- **Creditnota**: `InvoiceTypeCode = "381"` (Credit Note)

### 2. CustomizationID en ProfileID
- **Zelfde als factuur**:
  - `CustomizationID = "urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0"`
  - `ProfileID = "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0"`

### 3. Bedragen
- **Creditnota bedragen zijn NEGATIEF** (of positief maar met negatieve betekenis)
- In UBL 2.1 kunnen bedragen negatief zijn, maar Peppol BIS Billing 3 accepteert beide:
  - **Optie A**: Negatieve bedragen (aanbevolen)
    - `LineExtensionAmount = "-100.00"`
    - `TaxAmount = "-21.00"`
    - `PayableAmount = "-121.00"`
  - **Optie B**: Positieve bedragen met InvoiceTypeCode="381" (ook acceptabel)
    - `LineExtensionAmount = "100.00"`
    - `TaxAmount = "21.00"`
    - `PayableAmount = "121.00"`
    - Maar dan moet InvoiceTypeCode duidelijk "381" zijn

### 4. Referentie naar Originele Factuur
- **VERPLICHT**: Creditnota moet verwijzen naar de originele factuur
- Dit gebeurt via:
  - `cac:DiscrepancyResponse/cac:OriginalDocumentReference`
    - `cbc:ID` = originele factuurnummer
    - `cbc:IssueDate` = originele factuurdatum
  - OF via:
    - `cac:BillingReference/cac:InvoiceDocumentReference`
      - `cbc:ID` = originele factuurnummer
      - `cbc:IssueDate` = originele factuurdatum

### 5. Reden voor Creditnota
- **AANBEVOLEN**: Reden voor creditnota vermelden
- Via `cbc:Note` of `cac:DiscrepancyResponse/cbc:Description`

## UBL 2.1 Structuur voor Credit Note

```xml
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2">
  <!-- Basis velden (zelfde als factuur) -->
  <cbc:UBLVersionID>2.1</cbc:UBLVersionID>
  <cbc:CustomizationID>urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0</cbc:CustomizationID>
  <cbc:ProfileID>urn:fdc:peppol.eu:2017:poacc:billing:01:1.0</cbc:ProfileID>
  
  <!-- BELANGRIJK: Credit Note type -->
  <cbc:ID>CN-2025-000001</cbc:ID>  <!-- Creditnota nummer -->
  <cbc:IssueDate>2025-01-03</cbc:IssueDate>
  <cbc:InvoiceTypeCode>381</cbc:InvoiceTypeCode>  <!-- 381 = Credit Note -->
  <cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>
  
  <!-- Referentie naar originele factuur (VERPLICHT) -->
  <cac:BillingReference>
    <cac:InvoiceDocumentReference>
      <cbc:ID>INV-2025-000001</cbc:ID>  <!-- Originele factuurnummer -->
      <cbc:IssueDate>2025-01-01</cbc:IssueDate>  <!-- Originele factuurdatum -->
    </cac:InvoiceDocumentReference>
  </cac:BillingReference>
  
  <!-- Buyer Reference (aanbevolen) -->
  <cbc:BuyerReference>CLIENT-REF-12345</cbc:BuyerReference>
  
  <!-- Reden voor creditnota (aanbevolen) -->
  <cbc:Note>Creditnota: Retour goederen</cbc:Note>
  
  <!-- Discrepancy Response met reden (aanbevolen) -->
  <cac:DiscrepancyResponse>
    <cbc:Description>Retour goederen - product beschadigd</cbc:Description>
  </cac:DiscrepancyResponse>
  
  <!-- Supplier en Customer (zelfde als factuur) -->
  <cac:AccountingSupplierParty>...</cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty>...</cac:AccountingCustomerParty>
  
  <!-- Tax Total (NEGATIEF voor creditnota) -->
  <cac:TaxTotal>
    <cbc:TaxAmount currencyID="EUR">-21.00</cbc:TaxAmount>  <!-- Negatief -->
    <cac:TaxSubtotal>
      <cbc:TaxableAmount currencyID="EUR">-100.00</cbc:TaxableAmount>
      <cbc:TaxAmount currencyID="EUR">-21.00</cbc:TaxAmount>
      <cac:TaxCategory>
        <cbc:ID>S</cbc:ID>
        <cbc:Percent>21.00</cbc:Percent>
        <cac:TaxScheme>
          <cbc:ID>VAT</cbc:ID>
        </cac:TaxScheme>
      </cac:TaxCategory>
    </cac:TaxSubtotal>
  </cac:TaxTotal>
  
  <!-- Invoice Lines (VEILIG: positieve quantity, negatieve bedragen) -->
  <cac:InvoiceLine>
    <cbc:ID>1</cbc:ID>
    <cbc:InvoicedQuantity unitCode="C62">1</cbc:InvoicedQuantity>  <!-- Positief (veiliger) -->
    <cbc:LineExtensionAmount currencyID="EUR">-100.00</cbc:LineExtensionAmount>  <!-- Negatief -->
    <cac:Item>
      <cbc:Description>Retour: Product X</cbc:Description>
      <cbc:Name>Product X</cbc:Name>
      <cac:ClassifiedTaxCategory>
        <cbc:ID>S</cbc:ID>
        <cbc:Percent>21.00</cbc:Percent>
        <cac:TaxScheme>
          <cbc:ID>VAT</cbc:ID>
        </cac:TaxScheme>
      </cac:ClassifiedTaxCategory>
    </cac:Item>
    <cac:Price>
      <cbc:PriceAmount currencyID="EUR">-100.00</cbc:PriceAmount>  <!-- Negatief (veiliger dan negatieve quantity) -->
    </cac:Price>
    <cac:TaxTotal>
      <cbc:TaxAmount currencyID="EUR">-21.00</cbc:TaxAmount>  <!-- Negatief -->
      <cac:TaxSubtotal>
        <cbc:TaxableAmount currencyID="EUR">-100.00</cbc:TaxableAmount>
        <cbc:TaxAmount currencyID="EUR">-21.00</cbc:TaxAmount>
        <cac:TaxCategory>
          <cbc:ID>S</cbc:ID>
          <cbc:Percent>21.00</cbc:Percent>
          <cac:TaxScheme>
            <cbc:ID>VAT</cbc:ID>
          </cac:TaxScheme>
        </cac:TaxCategory>
      </cac:TaxSubtotal>
    </cac:TaxTotal>
  </cac:InvoiceLine>
  
  <!-- Payment Means (30 voor refund, 42 voor settlement) -->
  <cac:PaymentMeans>
    <cbc:PaymentMeansCode>30</cbc:PaymentMeansCode>  <!-- 30 = Credit transfer (refund), 42 = Settlement -->
    <cac:PayeeFinancialAccount>
      <cbc:ID>BE68539007547034</cbc:ID>
      <cbc:Name>Test Company BV</cbc:Name>
    </cac:PayeeFinancialAccount>
  </cac:PaymentMeans>
  
  <!-- Legal Monetary Total (NEGATIEF voor creditnota) -->
  <cac:LegalMonetaryTotal>
    <cbc:LineExtensionAmount currencyID="EUR">-100.00</cbc:LineExtensionAmount>
    <cbc:TaxExclusiveAmount currencyID="EUR">-100.00</cbc:TaxExclusiveAmount>
    <cbc:TaxInclusiveAmount currencyID="EUR">-121.00</cbc:TaxInclusiveAmount>
    <cbc:PayableAmount currencyID="EUR">-121.00</cbc:PayableAmount>  <!-- Negatief -->
  </cac:LegalMonetaryTotal>
</Invoice>
```

## Vereisten Samenvatting

### MUST HAVE
1. ✅ `InvoiceTypeCode = "381"` (Credit Note)
2. ✅ `BillingReference` met referentie naar originele factuur
3. ✅ Negatieve bedragen (of positief met type 381)
4. ✅ Alle andere Peppol BIS Billing 3 vereisten (EndpointID, PaymentMeans, etc.)

### SHOULD HAVE
1. ✅ Reden voor creditnota in `cbc:Note`
2. ✅ Originele factuurdatum in `BillingReference`
3. ✅ `cac:DiscrepancyResponse` met reden (voor complexere scenario's)
4. ✅ `cbc:BuyerReference` (klant referentie nummer)

## Implementatie Checklist

- [ ] Peppol XML generator ondersteunt InvoiceTypeCode="381"
- [ ] Negatieve bedragen worden correct geformatteerd
- [ ] BillingReference wordt toegevoegd met originele factuur info
- [ ] Creditnota kan via Peppol worden verstuurd (Maventa)
- [ ] Frontend navigatie naar creditnota's
- [ ] Frontend filter op type (INVOICE vs CREDIT_NOTE)
- [ ] PDF generator ondersteunt creditnota's
- [ ] Validatie dat creditnota verwijst naar bestaande factuur

## Implementatie Richtlijnen

### 1. PaymentMeans Code
- **Optie A**: `PaymentMeansCode = "30"` (Credit transfer) - voor refunds
- **Optie B**: `PaymentMeansCode = "42"` (Settlement) - voor settlement/verrekening
- **Aanbeveling**: Gebruik "30" voor standaard creditnota's, "42" voor verrekening binnen bestaande facturen

### 2. Quantities en Bedragen
- **Veiligste aanpak**: Positieve quantities + negatieve bedragen
  - `cbc:InvoicedQuantity = "1"` (positief)
  - `cbc:PriceAmount = "-100.00"` (negatief)
  - `cbc:LineExtensionAmount = "-100.00"` (negatief)
  - Dit voorkomt verwarring en is duidelijk voor validators

### 3. Credit Note Nummering
- **Aparte nummering/prefix voor credit notes**
  - Bijvoorbeeld: `CN-2025-000001` of `CREDIT-2025-000001`
  - Gebruik aparte sequence voor `InvoiceType.CREDIT_NOTE`
  - Zorg dat prefix duidelijk maakt dat het een creditnota is

### 4. PDF Juridische Context
- **Verplichte tekst in PDF**:
  - "Creditnota bij factuur [ORIGINEEL_FACTUURNUMMER]"
  - "Datum originele factuur: [ORIGINELE_DATUM]"
  - Duidelijke visuele indicatie dat het een creditnota is (niet een factuur)
  - Negatieve bedragen duidelijk weergeven (bijv. met rood of tussen haakjes)

## Bestaande Code Status

✅ **Al geïmplementeerd:**
- InvoiceType.CREDIT_NOTE enum
- credit_note_for veld in Invoice model
- create_credit_note API endpoint
- Credit notes worden gemaakt met negatieve bedragen

❌ **Nog te implementeren:**
- Peppol XML generator voor credit notes
- BillingReference in UBL XML
- Frontend navigatie/filtering
- PDF generator voor credit notes
- Peppol verzending voor credit notes

