"""Maventa API client for Peppol transmission."""
import httpx
import time
import threading
import asyncio
from typing import Optional, Dict, Any, List, Tuple
from datetime import datetime, timedelta
from io import BytesIO

from app.core.config import settings
from app.core.logging import logger
from app.db.models import Issuer


class MaventaTokenCache:
    """Thread-safe token cache per issuer."""
    
    def __init__(self):
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()
    
    def get(self, issuer_id: str) -> Optional[Dict[str, Any]]:
        """Get cached token for issuer."""
        with self._lock:
            token_data = self._cache.get(issuer_id)
            if token_data:
                # Check if expired
                expires_at = token_data.get("expires_at")
                if expires_at and datetime.now() < expires_at:
                    return token_data
                # Expired, remove
                del self._cache[issuer_id]
            return None
    
    def set(self, issuer_id: str, token: str, expires_in: int, refresh_skew: int = 60):
        """Cache token with expiry."""
        with self._lock:
            expires_at = datetime.now() + timedelta(seconds=expires_in - refresh_skew)
            self._cache[issuer_id] = {
                "token": token,
                "expires_at": expires_at,
                "expires_in": expires_in
            }
    
    def clear(self, issuer_id: str):
        """Clear cached token for issuer."""
        with self._lock:
            if issuer_id in self._cache:
                del self._cache[issuer_id]


# Global token cache
_token_cache = MaventaTokenCache()


class MaventaClientError(Exception):
    """Base exception for Maventa client errors."""
    pass


class MaventaAuthenticationError(MaventaClientError):
    """Authentication error."""
    pass


class MaventaClient:
    """Client for Maventa Peppol API."""
    
    # Multipart form field names (per Maventa API documentation)
    INVOICE_FILE_FIELD = "file"  # Maventa expects "file", not "invoice"
    METADATA_FIELD = "metadata"
    ATTACHMENT_FIELD_PREFIX = "attachment"
    
    def __init__(
        self,
        base_url: Optional[str] = None,
        vendor_api_key: Optional[str] = None,
        company_uuid: Optional[str] = None,
        client_secret: Optional[str] = None,
        http_client: Optional[httpx.AsyncClient] = None
    ):
        self.base_url = (base_url or settings.maventa_base_url).rstrip("/")
        self.vendor_api_key = vendor_api_key or settings.maventa_vendor_api_key
        self.company_uuid = company_uuid
        self.client_secret = client_secret
        self.http_client = http_client or httpx.AsyncClient(timeout=settings.maventa_timeout_seconds)
        self.max_retries = settings.maventa_max_retries
        self.retry_backoff = settings.maventa_retry_backoff_seconds
        self.token_refresh_skew = settings.maventa_token_refresh_skew_seconds
    
    async def get_token(self, issuer_id: str) -> str:
        """
        Get OAuth2 access token (cached per issuer).
        
        Uses client credentials flow:
        - client_id = company_uuid (Maventa Company UUID)
        - client_secret = api_key/secret (Maventa User API Key)
        - vendor_api_key in request body (Maventa Vendor API Key) - NOT in header!
        - scope = "eui" (required as per Maventa documentation)
        
        IMPORTANT: Make sure the correct values are mapped:
        - company_uuid should be the Company UUID from Maventa dashboard
        - client_secret should be the User API Key (NOT the Vendor API Key!)
        - vendor_api_key should be the Vendor API Key (from .env or settings) - sent in request body
        - scope must be "eui" for full access
        """
        # Check cache
        cached = _token_cache.get(issuer_id)
        if cached:
            logger.debug(f"Using cached token for issuer {issuer_id}")
            return cached["token"]
        
        # Request new token
        if not self.company_uuid or not self.company_uuid.strip():
            raise MaventaAuthenticationError(
                "Maventa credentials not configured (company_uuid is required and cannot be empty)"
            )
        
        if not self.client_secret or not self.client_secret.strip():
            raise MaventaAuthenticationError(
                "Maventa credentials not configured (client_secret/API key is required and cannot be empty)"
            )
        
        if not self.vendor_api_key or not self.vendor_api_key.strip():
            raise MaventaAuthenticationError("Maventa vendor_api_key not configured or empty")
        
        url = f"{self.base_url}/oauth2/token"
        
        data = {
            "grant_type": "client_credentials",
            "client_id": self.company_uuid,
            "client_secret": self.client_secret,
            "vendor_api_key": self.vendor_api_key,  # Must be in request body, not header
            "scope": "eui"  # Required scope as per Maventa documentation
        }
        
        headers = {
            "Content-Type": "application/x-www-form-urlencoded"
        }
        
        try:
            # Log request shape only — never log secret values.
            logger.info(
                "Requesting Maventa OAuth2 token",
                extra={
                    "url": url,
                    "grant_type": data.get("grant_type"),
                    "client_id_length": len(data.get("client_id", "")),
                    "client_secret_length": len(data.get("client_secret", "")),
                    "vendor_api_key_length": len(self.vendor_api_key) if self.vendor_api_key else 0,
                    "scope": data.get("scope"),
                }
            )
            
            response = await self.http_client.post(url, data=data, headers=headers)
            response.raise_for_status()
            
            token_data = response.json()
            access_token = token_data.get("access_token")
            expires_in = token_data.get("expires_in", 3600)  # Default 1 hour
            
            if not access_token:
                raise MaventaAuthenticationError("No access_token in response")
            
            # Cache token
            _token_cache.set(issuer_id, access_token, expires_in, self.token_refresh_skew)
            
            logger.info(
                f"Obtained Maventa token for issuer {issuer_id}",
                extra={"issuer_id": issuer_id, "expires_in": expires_in}
            )
            
            return access_token
        
        except httpx.HTTPStatusError as e:
            # Get full response text for debugging
            try:
                response_text = e.response.text
                response_json = e.response.json() if e.response.headers.get("content-type", "").startswith("application/json") else None
            except:
                response_text = str(e.response.content[:500])
                response_json = None
            
            logger.error(
                f"Maventa token request failed: {e.response.status_code}",
                extra={
                    "status_code": e.response.status_code,
                    "response": response_text[:500],
                    "response_json": response_json,
                    "client_id_length": len(self.company_uuid) if self.company_uuid else 0,
                    "client_secret_length": len(self.client_secret) if self.client_secret else 0,
                    "vendor_api_key_length": len(self.vendor_api_key) if self.vendor_api_key else 0,
                    "url": url,
                    "request_headers": headers,  # vendor_api_key is now in request body, not header
                    "request_body_fields": ["grant_type", "client_id", "client_secret", "vendor_api_key", "scope"]
                }
            )
            # Provide more helpful error message
            error_detail = "Invalid credentials"
            if response_json:
                error_detail = response_json.get("message", error_detail)
            elif response_text:
                # Try to extract message from text
                if "invalid" in response_text.lower():
                    error_detail = "Invalid credentials - please verify Company UUID and API Key"
            
            # More specific error message based on common issues
            if e.response.status_code == 400:
                error_msg = (
                    f"Token request failed: {e.response.status_code} - {error_detail}. "
                    f"This usually means:\n"
                    f"1. The credentials are correct but the account needs activation\n"
                    f"2. The User API Key is not properly linked to the Company UUID\n"
                    f"3. The Vendor API Key doesn't match the Company UUID\n"
                    f"4. The account has restrictions (check 'Debited from partner' setting)\n\n"
                    f"Please contact Maventa support to verify:\n"
                    f"- Company UUID: {self.company_uuid[:8]}...{self.company_uuid[-8:]}\n"
                    f"- User API Key is active and linked to this Company UUID\n"
                    f"- Vendor API Key permissions\n"
                    f"- Account status and any restrictions"
                )
            else:
                error_msg = (
                    f"Token request failed: {e.response.status_code} - {error_detail}. "
                    f"Please verify that the Maventa Company UUID and API Key are correct in the issuer settings."
                )
            
            raise MaventaAuthenticationError(error_msg)
        except Exception as e:
            logger.error(f"Maventa token request error: {e}", exc_info=True)
            raise MaventaAuthenticationError(f"Token request error: {str(e)}")
    
    async def _request(
        self,
        method: str,
        path: str,
        issuer_id: str,
        *,
        headers: Optional[Dict[str, str]] = None,
        params: Optional[Dict[str, Any]] = None,
        json: Optional[Dict[str, Any]] = None,
        files: Optional[Dict[str, Any]] = None,
        retry_on_auth_error: bool = True
    ) -> httpx.Response:
        """
        Make authenticated request with retries.
        
        Automatically handles token refresh on 401.
        """
        headers = headers or {}
        token = await self.get_token(issuer_id)
        headers["Authorization"] = f"Bearer {token}"
        
        url = f"{self.base_url}{path}"
        
        last_exception = None
        
        for attempt in range(self.max_retries + 1):
            try:
                response = await self.http_client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    params=params,
                    json=json,
                    files=files
                )
                
                # Handle 401 - refresh token and retry once
                if response.status_code == 401 and retry_on_auth_error and attempt == 0:
                    logger.warning(f"Maventa 401, refreshing token for issuer {issuer_id}")
                    _token_cache.clear(issuer_id)
                    token = await self.get_token(issuer_id)
                    headers["Authorization"] = f"Bearer {token}"
                    continue
                
                # Handle transient errors (5xx, timeouts)
                if response.status_code >= 500:
                    if attempt < self.max_retries:
                        wait_time = self.retry_backoff * (attempt + 1)
                        logger.warning(
                            f"Maventa {response.status_code} error (attempt {attempt + 1}/{self.max_retries + 1}), retrying in {wait_time}s",
                            extra={"url": url, "status_code": response.status_code}
                        )
                        await asyncio.sleep(wait_time)
                        continue
                
                response.raise_for_status()
                return response
            
            except httpx.TimeoutException as e:
                last_exception = e
                if attempt < self.max_retries:
                    wait_time = self.retry_backoff * (attempt + 1)
                    logger.warning(
                        f"Maventa timeout (attempt {attempt + 1}/{self.max_retries + 1}), retrying in {wait_time}s",
                        extra={"url": url}
                    )
                    await asyncio.sleep(wait_time)
                    continue
                raise
            
            except httpx.HTTPStatusError as e:
                # Log 4xx errors for debugging (but don't retry them)
                if 400 <= e.response.status_code < 500:
                    try:
                        response_text = e.response.text
                        response_json = e.response.json() if e.response.headers.get("content-type", "").startswith("application/json") else None
                    except:
                        response_text = str(e.response.content[:1000])
                        response_json = None
                    
                    logger.error(
                        f"Maventa {e.response.status_code} error for {path}",
                        extra={
                            "url": url,
                            "status_code": e.response.status_code,
                            "response": response_text[:1000],
                            "response_json": response_json,
                            "method": method
                        }
                    )
                
                # Non-retryable errors
                if e.response.status_code < 500:
                    raise
                last_exception = e
                if attempt < self.max_retries:
                    wait_time = self.retry_backoff * (attempt + 1)
                    await asyncio.sleep(wait_time)
                    continue
                raise
        
        # All retries exhausted
        raise MaventaClientError(f"Request failed after {self.max_retries + 1} attempts: {last_exception}")
    
    async def upload_invoice(
        self,
        issuer_id: str,
        xml_bytes: bytes,
        filename: str = "invoice.xml",
        metadata: Optional[Dict[str, Any]] = None,
        attachments: Optional[List[Tuple[str, bytes, str]]] = None
    ) -> Dict[str, Any]:
        """
        Upload invoice to Maventa via multipart/form-data.
        
        Args:
            issuer_id: Issuer ID for token caching
            xml_bytes: UBL XML content
            filename: XML filename
            metadata: Optional metadata dict (will be JSON encoded)
            attachments: Optional list of (filename, bytes, mimetype) tuples
            
        Returns:
            dict with invoice_id (UUID) and other response data
        """
        # Build multipart form data
        files = {}
        
        # Invoice XML file
        files[self.INVOICE_FILE_FIELD] = (filename, xml_bytes, "application/xml")
        
        # Metadata (if provided)
        if metadata:
            import json
            metadata_json = json.dumps(metadata)
            files[self.METADATA_FIELD] = (None, metadata_json, "application/json")
        
        # Attachments
        if attachments:
            for idx, (att_filename, att_bytes, att_mimetype) in enumerate(attachments):
                field_name = f"{self.ATTACHMENT_FIELD_PREFIX}_{idx}"
                files[field_name] = (att_filename, att_bytes, att_mimetype)
        
        # Log request shape (without content)
        logger.info(
            "Uploading invoice to Maventa",
            extra={
                "issuer_id": issuer_id,
                "xml_filename": filename,
                "xml_size": len(xml_bytes),
                "has_metadata": metadata is not None,
                "attachment_count": len(attachments) if attachments else 0
            }
        )
        
        try:
            response = await self._request(
                method="POST",
                path="/v1/invoices",
                issuer_id=issuer_id,
                files=files
            )
            
            result = response.json()
            invoice_id = result.get("id") or result.get("invoice_id")
            
            logger.info(
                "Invoice uploaded to Maventa",
                extra={
                    "issuer_id": issuer_id,
                    "maventa_invoice_id": invoice_id,
                    "status": result.get("status")
                }
            )
            
            return {
                "invoice_id": invoice_id,
                "status": result.get("status", "queued"),
                "raw_response": result
            }
        
        except httpx.HTTPStatusError as e:
            # Get full response text for debugging
            try:
                response_text = e.response.text
                response_json = e.response.json() if e.response.headers.get("content-type", "").startswith("application/json") else None
            except:
                response_text = str(e.response.content[:1000])
                response_json = None
            
            logger.error(
                f"Failed to upload invoice to Maventa: {e.response.status_code}",
                extra={
                    "issuer_id": issuer_id,
                    "xml_filename": filename,
                    "status_code": e.response.status_code,
                    "response": response_text[:1000],
                    "response_json": response_json,
                    "url": f"{self.base_url}/v1/invoices"
                },
                exc_info=True
            )
            # Provide more helpful error message
            error_detail = "Invalid request"
            if response_json:
                error_detail = response_json.get("message") or response_json.get("error") or str(response_json)
            elif response_text:
                error_detail = response_text[:200]
            
            raise MaventaClientError(
                f"Invoice upload failed: {e.response.status_code} - {error_detail}. "
                f"Please check the invoice XML format and Maventa API documentation."
            )
        except Exception as e:
            logger.error(
                f"Failed to upload invoice to Maventa: {e}",
                extra={"issuer_id": issuer_id, "xml_filename": filename},
                exc_info=True
            )
            raise
    
    async def get_invoice(
        self,
        issuer_id: str,
        invoice_id: str,
        fields: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Get invoice details from Maventa.
        
        Args:
            issuer_id: Issuer ID for token caching
            invoice_id: Maventa invoice ID (UUID)
            fields: Optional list of fields to include
            
        Returns:
            Invoice data dict
        """
        params = {}
        if fields:
            params["fields"] = ",".join(fields)
        
        response = await self._request(
            method="GET",
            path=f"/v1/invoices/{invoice_id}",
            issuer_id=issuer_id,
            params=params
        )
        
        return response.json()
    
    async def list_invoices(
        self,
        issuer_id: str,
        direction: Optional[str] = None,  # "SENT" or "RECEIVED"
        received_at_start: Optional[datetime] = None,
        received_at_end: Optional[datetime] = None,
        fields: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        List invoices from Maventa.
        
        Args:
            issuer_id: Issuer ID for token caching
            direction: "SENT" or "RECEIVED"
            received_at_start: Start date for received invoices
            received_at_end: End date for received invoices
            fields: Optional list of fields to include
            
        Returns:
            Response with invoices list
        """
        params = {}
        if direction:
            params["direction"] = direction
        if received_at_start:
            params["received_at_start"] = received_at_start.isoformat()
        if received_at_end:
            params["received_at_end"] = received_at_end.isoformat()
        if fields:
            params["fields"] = ",".join(fields)
        
        response = await self._request(
            method="GET",
            path="/v1/invoices",
            issuer_id=issuer_id,
            params=params
        )
        
        return response.json()
    
    async def get_received_invoice_data(
        self,
        issuer_id: str,
        invoice_id: str,
    ) -> Dict[str, Any]:
        """
        Fetch all available data for a received invoice.

        Maventa exposes the invoice in two forms:
        - Metadata JSON:  GET /v1/invoices/{id}
          Contains sender, amounts, dates, reference, currency, files list.
        - Files:          GET /v1/invoices/{id}/files/{file_id}
          Typically only a PDF attachment; the original Peppol XML is *not*
          exposed through the REST API.

        Returns a dict with:
          meta        – raw Maventa metadata dict
          xml_bytes   – UBL XML bytes if found, else None
          pdf_bytes   – PDF bytes if found in files, else None
          pdf_filename – original filename of the PDF
        """
        # 1. Fetch metadata (always available)
        meta_resp = await self._request(
            method="GET",
            path=f"/v1/invoices/{invoice_id}",
            issuer_id=issuer_id,
            headers={"Accept": "application/json"},
        )
        meta = meta_resp.json()
        logger.info(
            f"Fetched Maventa metadata for {invoice_id}",
            extra={"issuer_id": issuer_id, "invoice_id": invoice_id,
                   "source_format": meta.get("source_format"),
                   "meta_keys": list(meta.keys())}
        )

        result: Dict[str, Any] = {
            "meta": meta,
            "xml_bytes": None,
            "pdf_bytes": None,
            "pdf_filename": None,
        }

        # 2. Try /file endpoint — works for some formats (returns XML for UBL sources)
        try:
            file_resp = await self._request(
                method="GET",
                path=f"/v1/invoices/{invoice_id}/file",
                issuer_id=issuer_id,
                headers={"Accept": "application/xml, application/octet-stream, */*"},
            )
            content = file_resp.content
            if content and content.lstrip()[:1] == b"<":
                result["xml_bytes"] = content
                logger.info(
                    f"Got XML from /file for {invoice_id} ({len(content)} bytes)",
                    extra={"issuer_id": issuer_id, "invoice_id": invoice_id}
                )
            elif content and content[:4] == b"%PDF" and not result["pdf_bytes"]:
                result["pdf_bytes"] = content
                result["pdf_filename"] = f"{invoice_id}.pdf"
        except Exception as e:
            logger.debug(f"/file endpoint failed for {invoice_id}: {e}")

        # 3. Download files from the files list (usually contains a PDF)
        token = await self.get_token(issuer_id)
        for f in (meta.get("files") or []):
            if not isinstance(f, dict):
                continue
            href = f.get("href") or f.get("url")
            if not href:
                continue
            mimetype = (f.get("mimetype") or "").lower()
            filename = f.get("filename") or ""
            try:
                dl = await self.http_client.get(
                    href,
                    headers={"Authorization": f"Bearer {token}", "Accept": "*/*"},
                )
                dl.raise_for_status()
                content = dl.content
                if not result["xml_bytes"] and (
                    "xml" in mimetype or (content and content.lstrip()[:1] == b"<")
                ):
                    result["xml_bytes"] = content
                    logger.info(f"Got XML from files list for {invoice_id}")
                elif not result["pdf_bytes"] and (
                    "pdf" in mimetype or (content and content[:4] == b"%PDF")
                ):
                    result["pdf_bytes"] = content
                    result["pdf_filename"] = filename or f"{invoice_id}.pdf"
                    logger.info(
                        f"Got PDF from files list for {invoice_id} ({len(content)} bytes) — {filename}",
                        extra={"issuer_id": issuer_id, "pdf_fname": filename}
                    )
            except Exception as e:
                logger.warning(f"Failed to download file {href}: {e}")

        return result

    async def download_invoice_xml(
        self,
        issuer_id: str,
        invoice_id: str
    ) -> bytes:
        """
        Download invoice XML from Maventa.

        Maventa REST API: GET /v1/invoices/{id} returns JSON metadata.
        The actual UBL XML document is at GET /v1/invoices/{id}/file.
        Falls back to checking the metadata for a download_url if /file fails.

        Returns the UBL XML content as bytes.
        """
        # Primary: GET /v1/invoices/{id}/file — returns the raw XML document bytes
        try:
            response = await self._request(
                method="GET",
                path=f"/v1/invoices/{invoice_id}/file",
                issuer_id=issuer_id,
                headers={"Accept": "application/xml, application/octet-stream, */*"},
            )
            content = response.content
            # Verify we got XML (not JSON)
            if content and content.lstrip()[:1] == b"<":
                logger.info(
                    f"Downloaded XML for invoice {invoice_id} via /file endpoint ({len(content)} bytes)",
                    extra={"issuer_id": issuer_id, "invoice_id": invoice_id}
                )
                return content
            else:
                logger.warning(
                    f"GET /v1/invoices/{invoice_id}/file returned non-XML content "
                    f"(first 100 bytes: {content[:100]}), trying metadata fallback",
                    extra={"issuer_id": issuer_id, "invoice_id": invoice_id}
                )
        except Exception as e:
            logger.warning(
                f"GET /v1/invoices/{invoice_id}/file failed: {e}, trying metadata fallback",
                extra={"issuer_id": issuer_id, "invoice_id": invoice_id}
            )

        # Fallback: fetch metadata JSON, look for download_url or links
        try:
            meta_response = await self._request(
                method="GET",
                path=f"/v1/invoices/{invoice_id}",
                issuer_id=issuer_id,
                headers={"Accept": "application/json"},
            )
            meta = meta_response.json()
            logger.info(
                f"Got invoice metadata for {invoice_id}, keys: {list(meta.keys())}",
                extra={"issuer_id": issuer_id, "invoice_id": invoice_id, "meta_keys": list(meta.keys())}
            )

            # Try known top-level download URL field names
            download_url = (
                meta.get("download_url")
                or meta.get("file_url")
                or meta.get("xml_url")
                or meta.get("document_url")
            )

            # Maventa returns a 'files' list — find the XML (or first) entry
            if not download_url:
                files = meta.get("files") or []
                if isinstance(files, list):
                    # Prefer XML file, fall back to first file
                    for f in files:
                        if isinstance(f, dict):
                            furl = f.get("url") or f.get("href") or f.get("download_url")
                            ftype = (f.get("type") or f.get("content_type") or f.get("mime_type") or "").lower()
                            fname = (f.get("filename") or f.get("name") or "").lower()
                            if furl and ("xml" in ftype or "xml" in fname or "ubl" in ftype):
                                download_url = furl
                                break
                    if not download_url and files:
                        # Take first file with a URL
                        first = files[0]
                        if isinstance(first, dict):
                            download_url = first.get("url") or first.get("href") or first.get("download_url")
                        elif isinstance(first, str):
                            download_url = first

                elif isinstance(files, dict):
                    # Sometimes it's a dict keyed by type
                    download_url = (
                        files.get("xml") or files.get("ubl")
                        or files.get("original") or next(iter(files.values()), None)
                    )

            # Also check 'actions' list for a download action
            if not download_url:
                actions = meta.get("actions") or []
                if isinstance(actions, list):
                    for action in actions:
                        if isinstance(action, dict):
                            atype = (action.get("type") or action.get("name") or action.get("rel") or "").lower()
                            aurl = action.get("url") or action.get("href")
                            if aurl and ("download" in atype or "file" in atype or "xml" in atype):
                                download_url = aurl
                                break

            if download_url:
                logger.info(
                    f"Fetching invoice XML from: {download_url}",
                    extra={"issuer_id": issuer_id, "invoice_id": invoice_id}
                )
                token = await self.get_token(issuer_id)
                dl_response = await self.http_client.get(
                    download_url,
                    headers={
                        "Accept": "application/xml, application/octet-stream, */*",
                        "Authorization": f"Bearer {token}",
                    },
                )
                dl_response.raise_for_status()
                content = dl_response.content
                if content and content.lstrip()[:1] == b"<":
                    logger.info(
                        f"Downloaded XML for {invoice_id} via files list ({len(content)} bytes)",
                        extra={"issuer_id": issuer_id, "invoice_id": invoice_id}
                    )
                    return content
                else:
                    logger.warning(
                        f"files download returned non-XML (first 200b): {content[:200]}",
                        extra={"issuer_id": issuer_id, "invoice_id": invoice_id}
                    )

            # Log full metadata to help diagnose
            logger.error(
                f"Could not find XML for Maventa invoice {invoice_id}. "
                f"Metadata: {meta}",
                extra={"issuer_id": issuer_id, "invoice_id": invoice_id, "meta": meta}
            )
            raise MaventaClientError(
                f"Cannot download XML for invoice {invoice_id}: "
                f"exhausted all strategies. files={meta.get('files')}, "
                f"actions={meta.get('actions')}"
            )
        except MaventaClientError:
            raise
        except Exception as e:
            logger.error(
                f"Failed to download invoice XML for {invoice_id}: {e}",
                extra={"issuer_id": issuer_id, "invoice_id": invoice_id},
                exc_info=True
            )
            raise MaventaClientError(f"Failed to download invoice XML: {str(e)}")

    async def confirm_document_delivery(
        self,
        issuer_id: str,
        document_id: str
    ) -> bool:
        """
        Confirm delivery of a received document to Maventa (CONFIRMED_DELIVERY).

        Must be called after successfully downloading and processing a received
        invoice. Without this, Maventa considers the download incomplete and may
        re-deliver the same document.

        Args:
            issuer_id: Issuer ID for token caching
            document_id: Maventa document/invoice ID (UUID)

        Returns:
            True if confirmed successfully
        """
        try:
            await self._request(
                method="PATCH",
                path=f"/v1/documents/{document_id}",
                issuer_id=issuer_id,
                json={"status": "CONFIRMED_DELIVERY"},
            )
            logger.info(
                f"Confirmed delivery for Maventa document {document_id}",
                extra={"issuer_id": issuer_id, "document_id": document_id}
            )
            return True
        except Exception as e:
            # Non-fatal: log warning but don't fail the whole import
            logger.warning(
                f"Failed to confirm delivery for Maventa document {document_id}: {e}",
                extra={"issuer_id": issuer_id, "document_id": document_id}
            )
            return False

    async def list_received_invoices(
        self,
        issuer_id: str,
        received_at_start: Optional[datetime] = None,
        received_at_end: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """
        Poll Maventa for received invoices (fallback when webhooks are missed).

        Args:
            issuer_id: Issuer ID for token caching
            received_at_start: Only return invoices received after this time
            received_at_end: Only return invoices received before this time

        Returns:
            List of invoice dicts from Maventa
        """
        params: Dict[str, Any] = {"direction": "RECEIVED"}
        if received_at_start:
            params["received_at_start"] = received_at_start.isoformat()
        if received_at_end:
            params["received_at_end"] = received_at_end.isoformat()

        response = await self._request(
            method="GET",
            path="/v1/invoices",
            issuer_id=issuer_id,
            params=params,
        )
        data = response.json()
        # Maventa returns either a list or {"invoices": [...]}
        if isinstance(data, list):
            return data
        return data.get("invoices", [])
    
    async def register_peppol_receiver_profile(
        self,
        issuer_id: str
    ) -> Dict[str, Any]:
        """
        Register Peppol receiving profile for company.
        
        Args:
            issuer_id: Issuer ID for token caching
            
        Returns:
            Profile registration response
        """
        data = {
            "network": "PEPPOL",
            "profiles": ["INVOICE_AND_CREDIT_NOTE"]
        }
        
        response = await self._request(
            method="POST",
            path="/v1/company/profiles",
            issuer_id=issuer_id,
            json=data
        )
        
        return response.json()
    
    async def register_webhook(
        self,
        issuer_id: str,
        destination_url: str,
        events: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Register webhook for company notifications.
        
        Args:
            issuer_id: Issuer ID for token caching
            destination_url: Webhook URL
            events: List of event types (e.g., ["DOCUMENTS.INVOICE.RECEIVED", "DOCUMENTS.INVOICE.STATUS_CHANGED"])
            
        Returns:
            Webhook registration response
        """
        if events is None:
            events = ["DOCUMENTS.INVOICE.RECEIVED", "DOCUMENTS.INVOICE.STATUS_CHANGED"]
        
        data = {
            "destination": destination_url,
            "destination_type": "WEBHOOK",  # Required by Maventa API (must be uppercase: EMAIL, WEBHOOK, or VENDOR_WEBHOOK)
            "events": events
        }
        
        response = await self._request(
            method="POST",
            path="/v1/company/notifications",
            issuer_id=issuer_id,
            json=data
        )
        
        return response.json()

    async def delete_notification(
        self,
        issuer_id: str,
        notification_id: str,
    ) -> bool:
        """Delete a webhook notification registration by ID."""
        try:
            await self._request(
                method="DELETE",
                path=f"/v1/company/notifications/{notification_id}",
                issuer_id=issuer_id,
            )
            logger.info(f"Deleted Maventa notification {notification_id}")
            return True
        except Exception as e:
            logger.warning(f"Failed to delete Maventa notification {notification_id}: {e}")
            return False

    def get_client_for_issuer(self, issuer: Issuer) -> "MaventaClient":
        """
        Get Maventa client configured for specific issuer.
        
        Uses issuer-specific credentials if available, otherwise falls back to global.
        
        CREDENTIAL MAPPING (VERY IMPORTANT - CHECK THIS!):
        ==================================================
        OAuth2 Request (POST /oauth2/token):
        - client_id = issuer.maventa_company_uuid (Company UUID from Maventa dashboard)
        - client_secret = issuer.maventa_api_key_encrypted (User API Key from Maventa dashboard)
        - vendor_api_key = settings.maventa_vendor_api_key (Vendor API Key from .env) - IN REQUEST BODY
        - scope = "eui" (required as per Maventa documentation)
        
        COMMON MISTAKES:
        - ❌ Putting Vendor API Key in maventa_api_key_encrypted → Should be User API Key!
        - ❌ Putting User API Key in .env MAVENTA_VENDOR_API_KEY → Should be Vendor API Key!
        - ❌ Company UUID with spaces or wrong format
        
        To verify:
        - Company UUID: Should be in format "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" (36 chars)
        - User API Key: Should be in format "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" (36 chars)
        - Vendor API Key: Should be in format "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" (36 chars)
        """
        # Decrypt issuer-stored credentials. Fernet ciphertexts begin with
        # "gAAAAA"; legacy plaintext rows are passed through unchanged so we
        # don't break existing per-issuer setups.
        from app.services.encryption_service import encryption_service

        def _maybe_decrypt(value):
            if not value:
                return value
            stripped = value.strip()
            if stripped.startswith("gAAAAA"):
                decrypted = encryption_service.decrypt(stripped)
                if decrypted:
                    return decrypted.strip()
                logger.warning(
                    "Failed to decrypt Maventa credential for issuer; "
                    "passing the stored value through.",
                    extra={"issuer_id": issuer.id},
                )
            return stripped

        company_uuid = _maybe_decrypt(issuer.maventa_company_uuid)  # → OAuth2 client_id
        client_secret = _maybe_decrypt(issuer.maventa_api_key_encrypted)  # → OAuth2 client_secret
        
        # Validate format (basic check)
        if company_uuid and len(company_uuid) != 36:
            logger.warning(
                f"Company UUID length is {len(company_uuid)}, expected 36. "
                f"Value: {company_uuid[:8]}...{company_uuid[-8:] if len(company_uuid) > 16 else company_uuid}",
                extra={"issuer_id": issuer.id, "company_uuid_length": len(company_uuid)}
            )
        
        if client_secret and len(client_secret) != 36:
            logger.warning(
                f"Client secret (User API Key) length is {len(client_secret)}, expected 36. "
                f"This might be incorrect - should be User API Key, not Vendor API Key!",
                extra={"issuer_id": issuer.id, "client_secret_length": len(client_secret)}
            )
        
        # Check if client_secret might be Vendor API Key (common mistake)
        if client_secret and self.vendor_api_key and client_secret == self.vendor_api_key:
            logger.error(
                f"CRITICAL: client_secret matches vendor_api_key! "
                f"This is wrong - client_secret should be User API Key, not Vendor API Key!",
                extra={
                    "issuer_id": issuer.id,
                    "issuer_name": issuer.legal_name,
                    "error": "client_secret_equals_vendor_key"
                }
            )
            raise MaventaAuthenticationError(
                "Configuration error: maventa_api_key_encrypted contains Vendor API Key, "
                "but it should contain User API Key! Please check issuer settings."
            )
        
        # Fallback to global if issuer-specific not available
        if not company_uuid:
            company_uuid = None  # Will use global from env if available
        if not client_secret:
            client_secret = settings.maventa_api_key  # Legacy fallback
        
        logger.info(
            "Creating Maventa client for issuer",
            extra={
                "issuer_id": issuer.id,
                "issuer_name": issuer.legal_name,
                "has_company_uuid": bool(company_uuid),
                "company_uuid_length": len(company_uuid) if company_uuid else 0,
                "has_client_secret": bool(client_secret),
                "client_secret_length": len(client_secret) if client_secret else 0,
                "has_vendor_api_key": bool(self.vendor_api_key),
                "vendor_api_key_length": len(self.vendor_api_key) if self.vendor_api_key else 0,
                "base_url": self.base_url,
            }
        )
        
        return MaventaClient(
            base_url=self.base_url,
            vendor_api_key=self.vendor_api_key,
            company_uuid=company_uuid,
            client_secret=client_secret,
            http_client=self.http_client
        )
    
    async def close(self):
        """Close HTTP client."""
        await self.http_client.aclose()


# Global client instance
maventa_client = MaventaClient()
