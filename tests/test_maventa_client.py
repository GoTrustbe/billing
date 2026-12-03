"""Tests for Maventa client."""
import pytest
from unittest.mock import Mock, patch, AsyncMock
import httpx
import json

from app.services.maventa_client import (
    MaventaClient, MaventaClientError, MaventaAuthenticationError,
    MaventaTokenCache
)
from app.db.models import Issuer


@pytest.fixture
def maventa_client():
    """Create Maventa client instance."""
    return MaventaClient(
        base_url="https://ax-stage.maventa.com",
        vendor_api_key="test-vendor-key",
        company_uuid="test-company-uuid",
        client_secret="test-secret"
    )


@pytest.fixture
def mock_httpx_client():
    """Create mock httpx client."""
    client = AsyncMock(spec=httpx.AsyncClient)
    return client


def test_token_cache():
    """Test token caching."""
    cache = MaventaTokenCache()
    
    # Set token
    cache.set("issuer-1", "token123", 3600, refresh_skew=60)
    
    # Get token
    token_data = cache.get("issuer-1")
    assert token_data is not None
    assert token_data["token"] == "token123"
    
    # Clear
    cache.clear("issuer-1")
    assert cache.get("issuer-1") is None


@pytest.mark.asyncio
async def test_get_token_success(maventa_client, mock_httpx_client):
    """Test successful token retrieval."""
    maventa_client.http_client = mock_httpx_client
    
    # Mock token response
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "access_token": "test-token-123",
        "expires_in": 3600,
        "token_type": "Bearer"
    }
    mock_response.raise_for_status = Mock()
    
    mock_httpx_client.post.return_value = mock_response
    
    token = await maventa_client.get_token("issuer-1")
    
    assert token == "test-token-123"
    mock_httpx_client.post.assert_called_once()
    
    # Check cache
    cached = maventa_client._token_cache.get("issuer-1")
    assert cached is not None
    assert cached["token"] == "test-token-123"


@pytest.mark.asyncio
async def test_get_token_401(maventa_client, mock_httpx_client):
    """Test token request with 401 error."""
    maventa_client.http_client = mock_httpx_client
    
    # Mock 401 response
    mock_response = Mock()
    mock_response.status_code = 401
    mock_response.text = "Unauthorized"
    mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "401 Unauthorized",
        request=Mock(),
        response=mock_response
    )
    
    mock_httpx_client.post.return_value = mock_response
    
    with pytest.raises(MaventaAuthenticationError):
        await maventa_client.get_token("issuer-1")


@pytest.mark.asyncio
async def test_upload_invoice_success(maventa_client, mock_httpx_client):
    """Test successful invoice upload."""
    maventa_client.http_client = mock_httpx_client
    
    # Mock token
    with patch.object(maventa_client, 'get_token', return_value="test-token"):
        # Mock upload response
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "id": "maventa-invoice-uuid-123",
            "status": "queued"
        }
        mock_response.raise_for_status = Mock()
        
        mock_httpx_client.request = AsyncMock(return_value=mock_response)
        
        xml_bytes = b"<?xml version='1.0'?><Invoice>...</Invoice>"
        result = await maventa_client.upload_invoice(
            issuer_id="issuer-1",
            xml_bytes=xml_bytes,
            filename="invoice.xml"
        )
        
        assert result["invoice_id"] == "maventa-invoice-uuid-123"
        assert result["status"] == "queued"
        
        # Verify request was made
        mock_httpx_client.request.assert_called_once()
        call_args = mock_httpx_client.request.call_args
        assert call_args[1]["method"] == "POST"
        assert "/v1/invoices" in call_args[1]["url"]


@pytest.mark.asyncio
async def test_upload_invoice_with_metadata(maventa_client, mock_httpx_client):
    """Test invoice upload with metadata."""
    maventa_client.http_client = mock_httpx_client
    
    with patch.object(maventa_client, 'get_token', return_value="test-token"):
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"id": "invoice-123", "status": "queued"}
        mock_response.raise_for_status = Mock()
        
        mock_httpx_client.request = AsyncMock(return_value=mock_response)
        
        xml_bytes = b"<Invoice>...</Invoice>"
        metadata = {"recipient_peppol_id": "0208:BE1234567890"}
        
        result = await maventa_client.upload_invoice(
            issuer_id="issuer-1",
            xml_bytes=xml_bytes,
            filename="invoice.xml",
            metadata=metadata
        )
        
        assert result["invoice_id"] == "invoice-123"
        
        # Verify files were included
        call_args = mock_httpx_client.request.call_args
        assert "files" in call_args[1]


@pytest.mark.asyncio
async def test_get_invoice(maventa_client, mock_httpx_client):
    """Test get invoice."""
    maventa_client.http_client = mock_httpx_client
    
    with patch.object(maventa_client, 'get_token', return_value="test-token"):
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "id": "invoice-123",
            "status": "delivered",
            "direction": "SENT"
        }
        mock_response.raise_for_status = Mock()
        
        mock_httpx_client.request = AsyncMock(return_value=mock_response)
        
        result = await maventa_client.get_invoice("issuer-1", "invoice-123")
        
        assert result["id"] == "invoice-123"
        assert result["status"] == "delivered"


@pytest.mark.asyncio
async def test_list_invoices(maventa_client, mock_httpx_client):
    """Test list invoices."""
    maventa_client.http_client = mock_httpx_client
    
    with patch.object(maventa_client, 'get_token', return_value="test-token"):
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "invoices": [
                {"id": "invoice-1", "status": "delivered"},
                {"id": "invoice-2", "status": "sent"}
            ]
        }
        mock_response.raise_for_status = Mock()
        
        mock_httpx_client.request = AsyncMock(return_value=mock_response)
        
        result = await maventa_client.list_invoices("issuer-1", direction="SENT")
        
        assert "invoices" in result
        assert len(result["invoices"]) == 2


@pytest.mark.asyncio
async def test_download_invoice_xml(maventa_client, mock_httpx_client):
    """Test download invoice XML."""
    maventa_client.http_client = mock_httpx_client
    
    with patch.object(maventa_client, 'get_token', return_value="test-token"):
        xml_content = b"<?xml version='1.0'?><Invoice>...</Invoice>"
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.content = xml_content
        mock_response.raise_for_status = Mock()
        
        mock_httpx_client.request = AsyncMock(return_value=mock_response)
        
        result = await maventa_client.download_invoice_xml("issuer-1", "invoice-123")
        
        assert result == xml_content


@pytest.mark.asyncio
async def test_token_refresh_on_401(maventa_client, mock_httpx_client):
    """Test automatic token refresh on 401."""
    maventa_client.http_client = mock_httpx_client
    
    # First call returns 401, second succeeds
    call_count = 0
    
    async def mock_request(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        
        if call_count == 1:
            # First call: 401
            mock_response = Mock()
            mock_response.status_code = 401
            mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "401 Unauthorized",
                request=Mock(),
                response=mock_response
            )
            return mock_response
        else:
            # Second call: success
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.json.return_value = {"id": "invoice-123"}
            mock_response.raise_for_status = Mock()
            return mock_response
    
    mock_httpx_client.request = AsyncMock(side_effect=mock_request)
    
    # Mock token retrieval
    with patch.object(maventa_client, 'get_token', side_effect=["old-token", "new-token"]):
        result = await maventa_client.get_invoice("issuer-1", "invoice-123")
        
        assert result["id"] == "invoice-123"
        # Should have been called twice (401 + retry)
        assert call_count == 2


def test_get_client_for_issuer(maventa_client):
    """Test getting client for issuer."""
    issuer = Issuer(
        id="issuer-1",
        maventa_company_uuid="issuer-company-uuid",
        maventa_api_key_encrypted="issuer-secret"
    )
    
    client = maventa_client.get_client_for_issuer(issuer)
    
    assert client.company_uuid == "issuer-company-uuid"
    assert client.client_secret == "issuer-secret"



