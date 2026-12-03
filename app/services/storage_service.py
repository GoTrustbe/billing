"""File storage service abstraction."""
import os
import hashlib
from pathlib import Path
from typing import BinaryIO, Optional
from datetime import datetime

from app.core.config import settings
from app.core.logging import logger


class StorageService:
    """Storage service for documents (local filesystem, extensible to S3)."""
    
    def __init__(self, storage_root: Optional[str] = None):
        self.storage_root = Path(storage_root or settings.storage_root)
        try:
            self.storage_root.mkdir(parents=True, exist_ok=True)
        except PermissionError as e:
            logger.error(
                f"Permission denied creating storage root {self.storage_root}. "
                f"Please ensure the directory exists and has write permissions.",
                extra={"storage_root": str(self.storage_root)}
            )
            raise PermissionError(
                f"Cannot create storage root {self.storage_root}: Permission denied. "
                f"Please check storage directory permissions."
            ) from e
    
    def get_issuer_path(self, issuer_id: str) -> Path:
        """Get storage path for an issuer."""
        return self.storage_root / issuer_id
    
    def get_year_path(self, issuer_id: str, year: int) -> Path:
        """Get storage path for an issuer and year."""
        return self.get_issuer_path(issuer_id) / str(year)
    
    def save_document(
        self,
        issuer_id: str,
        content: bytes,
        filename: str,
        year: Optional[int] = None
    ) -> str:
        """
        Save document and return storage path.
        
        Args:
            issuer_id: Issuer ID
            content: File content as bytes
            filename: Original filename
            year: Optional year for organization
            
        Returns:
            Storage path relative to storage_root
        """
        if year:
            target_dir = self.get_year_path(issuer_id, year)
        else:
            target_dir = self.get_issuer_path(issuer_id)
        
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
        except PermissionError as e:
            logger.error(
                f"Permission denied creating directory {target_dir}. "
                f"Please ensure the storage directory exists and has write permissions.",
                extra={"target_dir": str(target_dir), "storage_root": str(self.storage_root)}
            )
            raise PermissionError(
                f"Cannot create directory {target_dir}: Permission denied. "
                f"Please check storage directory permissions at {self.storage_root}"
            ) from e
        except OSError as e:
            logger.error(
                f"Failed to create directory {target_dir}: {e}",
                extra={"target_dir": str(target_dir), "storage_root": str(self.storage_root)}
            )
            raise
        
        # Ensure unique filename
        base_name = Path(filename).stem
        extension = Path(filename).suffix
        counter = 0
        while True:
            if counter == 0:
                unique_filename = filename
            else:
                unique_filename = f"{base_name}_{counter}{extension}"
            
            target_path = target_dir / unique_filename
            if not target_path.exists():
                break
            counter += 1
        
        # Write file
        target_path.write_bytes(content)
        
        # Return relative path
        relative_path = target_path.relative_to(self.storage_root)
        logger.info(f"Saved document: {relative_path}")
        return str(relative_path)
    
    def read_document(self, storage_path: str) -> bytes:
        """Read document from storage."""
        full_path = self.storage_root / storage_path
        if not full_path.exists():
            raise FileNotFoundError(f"Document not found: {storage_path}")
        return full_path.read_bytes()
    
    def delete_document(self, storage_path: str) -> bool:
        """Delete document from storage."""
        full_path = self.storage_root / storage_path
        if full_path.exists():
            full_path.unlink()
            return True
        return False
    
    def calculate_checksum(self, content: bytes) -> str:
        """Calculate SHA256 checksum of content."""
        return hashlib.sha256(content).hexdigest()


storage_service = StorageService()


