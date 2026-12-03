"""ECB reference exchange rate lookup for foreign-currency invoices.

Belgian VAT law (KB 4) accepts the ECB reference rate published on the
invoice date as the conversion rate for foreign-currency invoices. If
the invoice date falls on a weekend or ECB holiday, the most recently
published rate is used.

We source the ECB rates via the public Frankfurter API
(https://api.frankfurter.dev), which mirrors the official ECB feed and
automatically returns the latest available rate when the requested date
is not a publishing day.

The service caches results in memory keyed on (date, currency) so a
batch import or report run hits the network once per (date, currency).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from threading import Lock
from typing import Dict, Optional, Tuple

import httpx

from app.core.logging import logger


_FRANKFURTER_BASE = "https://api.frankfurter.dev/v1"
_CACHE: Dict[Tuple[str, str], Tuple[Decimal, str]] = {}
_CACHE_LOCK = Lock()
_HTTP_TIMEOUT = 10.0


class ExchangeRateError(Exception):
    """Raised when an ECB rate cannot be resolved for a given date/currency."""


def _cache_key(rate_date: date, from_currency: str) -> Tuple[str, str]:
    return (rate_date.isoformat(), from_currency.upper())


def get_eur_rate(
    from_currency: str,
    rate_date: date,
    *,
    http_client: Optional[httpx.Client] = None,
) -> Tuple[Decimal, str]:
    """Return the ECB rate to convert `from_currency` to EUR on `rate_date`.

    Returns (rate, source_label). For EUR returns (1.0, "EUR (no conversion)").
    Falls back to the most recently published ECB rate when the requested
    date is a weekend or holiday.

    Raises:
        ExchangeRateError: when the network call fails *and* no rate is
        cached. Callers should treat this as a hard failure for new
        invoices, but legacy data can be backfilled later.
    """
    currency = (from_currency or "EUR").upper().strip()
    if currency == "EUR":
        return Decimal("1.0"), "EUR (no conversion)"

    key = _cache_key(rate_date, currency)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
    if cached:
        return cached

    url = f"{_FRANKFURTER_BASE}/{rate_date.isoformat()}"
    params = {"base": currency, "symbols": "EUR"}

    client = http_client or httpx.Client(timeout=_HTTP_TIMEOUT)
    try:
        try:
            response = client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
        finally:
            if http_client is None:
                client.close()
    except (httpx.HTTPError, ValueError) as e:
        raise ExchangeRateError(
            f"Could not fetch ECB {currency}->EUR rate for {rate_date}: {e}"
        ) from e

    rate_value = data.get("rates", {}).get("EUR")
    actual_date = data.get("date")  # The ECB publishing date used

    if rate_value is None or actual_date is None:
        raise ExchangeRateError(
            f"ECB feed returned no EUR rate for {currency} on {rate_date}: {data}"
        )

    rate = Decimal(str(rate_value))
    source = f"ECB:{actual_date}"

    with _CACHE_LOCK:
        _CACHE[key] = (rate, source)

    if actual_date != rate_date.isoformat():
        logger.info(
            "Used most recent prior ECB rate for non-publishing date",
            extra={
                "requested_date": rate_date.isoformat(),
                "ecb_date": actual_date,
                "currency": currency,
            },
        )

    return rate, source


def convert_to_eur(
    amount: Decimal,
    from_currency: str,
    rate_date: date,
) -> Tuple[Decimal, Decimal, str]:
    """Convert an amount to EUR using the ECB reference rate of `rate_date`.

    Returns (eur_amount, rate, source). EUR amount rounded to 2 decimals.
    """
    rate, source = get_eur_rate(from_currency, rate_date)
    eur_amount = (amount * rate).quantize(Decimal("0.01"))
    return eur_amount, rate, source


def clear_cache() -> None:
    """Drop the in-memory rate cache (mainly for tests)."""
    with _CACHE_LOCK:
        _CACHE.clear()
