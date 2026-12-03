"""Tests for invoice sequence numbering."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from datetime import datetime

from app.db.models import Base, Issuer, InvoiceSequence, InvoiceSequenceScope
from app.services.sequence_service import sequence_service


@pytest.fixture
def db_session():
    """Create test database session."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def test_issuer(db_session):
    """Create test issuer."""
    issuer = Issuer(
        id="test-issuer-1",
        legal_name="Test Issuer BV",
        address_street="Test Street 1",
        address_city="Brussels",
        address_postal_code="1000",
        address_country_code="BE",
        invoice_prefix="TEST",
        invoice_sequence_scope=InvoiceSequenceScope.YEARLY
    )
    db_session.add(issuer)
    db_session.commit()
    return issuer


def test_yearly_sequence_increment(db_session, test_issuer):
    """Test that sequence increments correctly for yearly scope."""
    year = datetime.now().year
    
    # First sequence
    seq1 = sequence_service.get_next_sequence(db_session, test_issuer.id, year)
    assert seq1 == 1
    
    # Second sequence
    seq2 = sequence_service.get_next_sequence(db_session, test_issuer.id, year)
    assert seq2 == 2
    
    # Verify database state
    sequence_record = db_session.query(InvoiceSequence).filter(
        InvoiceSequence.issuer_id == test_issuer.id,
        InvoiceSequence.year == year
    ).first()
    assert sequence_record.current_value == 2


def test_invoice_number_formatting(test_issuer):
    """Test invoice number formatting."""
    year = datetime.now().year
    number = sequence_service.format_invoice_number(test_issuer, 123, year)
    assert number == f"TEST-{year}-000123"


def test_global_sequence(db_session):
    """Test global sequence (not yearly)."""
    issuer = Issuer(
        id="test-issuer-2",
        legal_name="Test Issuer 2",
        address_street="Test Street 2",
        address_city="Brussels",
        address_postal_code="1000",
        address_country_code="BE",
        invoice_prefix="GLOBAL",
        invoice_sequence_scope=InvoiceSequenceScope.GLOBAL
    )
    db_session.add(issuer)
    db_session.commit()
    
    seq1 = sequence_service.get_next_sequence(db_session, issuer.id)
    assert seq1 == 1
    
    seq2 = sequence_service.get_next_sequence(db_session, issuer.id)
    assert seq2 == 2
    
    # Verify year is NULL for global
    sequence_record = db_session.query(InvoiceSequence).filter(
        InvoiceSequence.issuer_id == issuer.id
    ).first()
    assert sequence_record.year is None



