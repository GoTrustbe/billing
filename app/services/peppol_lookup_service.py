"""Peppol participant ID lookup and derivation from VAT numbers."""
import re
import logging
import httpx
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

# Peppol Directory public search API
PEPPOL_DIRECTORY_URL = "https://directory.peppol.eu/search/1.0/json"

# Mapping: country code → (peppol_scheme, vat_strip_prefix)
# scheme is the ISO 6523 identifier scheme used per country
COUNTRY_SCHEME_MAP = {
    "BE": "0208",  # Belgian KBO/CBE enterprise number
    "NL": "0106",  # Dutch KvK (Chamber of Commerce)
    "DE": "9930",  # German VAT
    "FR": "9957",  # French VAT (SIRET-based)
    "LU": "9938",  # Luxembourg VAT
    "GB": "9932",  # UK company number
}


def _normalise_vat(vat_number: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Parse a VAT number into (country_code, local_number).

    Strips country prefix, spaces, dots, dashes and leading zeros where
    the scheme does not require them.

    Returns (None, None) if the number cannot be parsed.
    """
    vat = vat_number.strip().upper()
    vat = re.sub(r"[\s.\-]", "", vat)  # remove spaces, dots, dashes

    # Must start with 2 alphabetic chars (country code)
    if len(vat) < 4 or not vat[:2].isalpha():
        return None, None

    country = vat[:2]
    number = vat[2:]

    if not number:
        return None, None

    return country, number


def derive_peppol_id(vat_number: str) -> Optional[str]:
    """
    Derive the most likely Peppol participant ID from a VAT number.

    Returns a string like "0208:1026379764" or None if the country is
    not supported.
    """
    if not vat_number:
        return None

    country, number = _normalise_vat(vat_number)
    if not country or not number:
        return None

    scheme = COUNTRY_SCHEME_MAP.get(country)
    if not scheme:
        logger.debug("No Peppol scheme mapping for country %s", country)
        return None

    return f"{scheme}:{number}"


async def verify_peppol_participant(peppol_id: str) -> bool:
    """
    Check the public Peppol Directory to see if a participant is registered.

    Returns True if found, False if not found or if the directory is
    unreachable (we don't block customer creation on a timeout).
    """
    # Encode as iso6523-actorid-upis identifier
    scheme, value = peppol_id.split(":", 1) if ":" in peppol_id else (None, None)
    if not scheme or not value:
        return False

    participant_id = f"iso6523-actorid-upis::{scheme}:{value}"

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                PEPPOL_DIRECTORY_URL,
                params={"participantID": participant_id},
            )
            if resp.status_code == 200:
                data = resp.json()
                found = data.get("total", 0) > 0
                logger.info(
                    "Peppol Directory lookup: %s → %s",
                    peppol_id,
                    "found" if found else "not found",
                )
                return found
    except httpx.TimeoutException:
        logger.warning("Peppol Directory lookup timed out for %s", peppol_id)
    except Exception as exc:
        logger.warning("Peppol Directory lookup failed for %s: %s", peppol_id, exc)

    return False


async def resolve_peppol_id(vat_number: str) -> Tuple[Optional[str], str]:
    """
    Derive a Peppol participant ID from a VAT number and verify it against
    the Peppol Directory.

    Returns (peppol_id, status) where status is one of:
        "verified"  – found in the Peppol Directory
        "derived"   – derived from VAT but not (yet) in the directory
        "unsupported" – country not mapped to a Peppol scheme
    """
    peppol_id = derive_peppol_id(vat_number)
    if not peppol_id:
        return None, "unsupported"

    is_verified = await verify_peppol_participant(peppol_id)
    status = "verified" if is_verified else "derived"

    logger.info(
        "Peppol ID resolved: vat=%s → id=%s status=%s",
        vat_number,
        peppol_id,
        status,
    )
    return peppol_id, status
