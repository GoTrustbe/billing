"""Reporting service."""
from datetime import datetime, date
from typing import Optional, List, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import func, and_

from app.db.models import Invoice, InvoiceLine, InvoiceStatus, InvoiceSourceType


class ReportService:
    """Service for generating reports."""
    
    def get_revenue_by_platform(
        self,
        db: Session,
        issuer_id: str,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
        platform_code: Optional[str] = None,
        source_type: Optional[InvoiceSourceType] = None
    ) -> List[Dict[str, Any]]:
        """
        Get revenue grouped by platform_code.
        
        Returns:
            List of dicts with platform_code, count, total_excl_vat, vat_total, total_incl_vat
        """
        query = db.query(
            Invoice.platform_code,
            func.count(Invoice.id).label("count"),
            func.sum(Invoice.subtotal_excl_vat).label("total_excl_vat"),
            func.sum(Invoice.vat_total).label("vat_total"),
            func.sum(Invoice.total_incl_vat).label("total_incl_vat")
        ).filter(
            Invoice.issuer_id == issuer_id,
            Invoice.status.in_([InvoiceStatus.ISSUED, InvoiceStatus.SENT, InvoiceStatus.PAID])
        )
        
        if date_from:
            query = query.filter(Invoice.issue_date >= date_from)
        if date_to:
            query = query.filter(Invoice.issue_date <= date_to)
        if platform_code:
            query = query.filter(Invoice.platform_code == platform_code)
        if source_type:
            query = query.filter(Invoice.source_type == source_type)
        
        results = query.group_by(Invoice.platform_code).all()
        
        return [
            {
                "platform_code": r.platform_code,
                "count": r.count,
                "total_excl_vat": float(r.total_excl_vat or 0),
                "vat_total": float(r.vat_total or 0),
                "total_incl_vat": float(r.total_incl_vat or 0)
            }
            for r in results
        ]
    
    def get_monthly_revenue(
        self,
        db: Session,
        issuer_id: str,
        year: int,
        platform_code: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Get monthly revenue breakdown."""
        query = db.query(
            func.extract("month", Invoice.issue_date).label("month"),
            func.count(Invoice.id).label("count"),
            func.sum(Invoice.subtotal_excl_vat).label("total_excl_vat"),
            func.sum(Invoice.vat_total).label("vat_total"),
            func.sum(Invoice.total_incl_vat).label("total_incl_vat")
        ).filter(
            Invoice.issuer_id == issuer_id,
            func.extract("year", Invoice.issue_date) == year,
            Invoice.status.in_([InvoiceStatus.ISSUED, InvoiceStatus.SENT, InvoiceStatus.PAID])
        )
        
        if platform_code:
            query = query.filter(Invoice.platform_code == platform_code)
        
        results = query.group_by(func.extract("month", Invoice.issue_date)).all()
        
        return [
            {
                "month": int(r.month),
                "count": r.count,
                "total_excl_vat": float(r.total_excl_vat or 0),
                "vat_total": float(r.vat_total or 0),
                "total_incl_vat": float(r.total_incl_vat or 0)
            }
            for r in results
        ]


report_service = ReportService()



