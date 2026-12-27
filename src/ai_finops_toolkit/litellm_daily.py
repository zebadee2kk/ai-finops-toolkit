"""Retrieve explicitly selected, aggregate LiteLLM daily usage; no raw log export."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
import json
import os
import re
import sys
from urllib.parse import urlencode

from ._adapter_http import get_json, origin
from .cli import _SafeParser

KEY_ENV = "AI_FINOPS_LITELLM_KEY"
PATH = "/user/daily/activity/aggregated"


def _date(value):
    if not isinstance(value, str):
        raise ValueError("invalid date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("invalid date") from None
    if parsed.isoformat() != value:
        raise ValueError("invalid date")
    return parsed


def _window(start, end, currency):
    first, last = _date(start), _date(end)
    if not 0 <= (last - first).days < 31:
        raise ValueError("select one to 31 calendar days")
    if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("explicit three-letter currency required")
    return first, last


def _count(value):
    if value is None:
        return None
    if type(value) is not int or not 0 <= value <= 10**12:
        raise ValueError("invalid usage counter")
    return value


def _spend(value):
    if value is None:
        return None
    if type(value) not in (int, Decimal):
        raise ValueError("invalid spend")
    amount = Decimal(value)
    if not amount.is_finite() or not -12 <= amount.as_tuple().exponent <= 12 or abs(amount) > Decimal("100000000"):
        raise ValueError("invalid spend")
    return format(amount, "f")


def normalize_daily(payload, *, start, end, currency):
    """Allowlist daily metrics; omitted counters remain unknown, not zero."""
    first, last = _window(start, end, currency)
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("invalid daily aggregate response")
    metadata = payload.get("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("invalid metadata")
    if "has_more" in metadata and metadata["has_more"] is not False:
        raise ValueError("incomplete or unsupported pagination")
    if "total_pages" in metadata and (type(metadata["total_pages"]) is not int or not 0 <= metadata["total_pages"] <= 1):
        raise ValueError("incomplete or unsupported pagination")
    results = payload["results"]
    if len(results) > 31:
        raise ValueError("unexpected daily result count")
    seen = set()
    days = []
    for row in results:
        if not isinstance(row, dict) or not isinstance(row.get("metrics"), dict):
            raise ValueError("invalid daily row")
        day = _date(row.get("date"))
        if day in seen or not first <= day <= last:
            raise ValueError("duplicate or out-of-range date")
        seen.add(day)
        metrics = row["metrics"]
        days.append({"date": day.isoformat(), "spend": _spend(metrics.get("spend")),
                     **{name: _count(metrics.get(name)) for name in (
                         "prompt_tokens", "completion_tokens", "total_tokens", "api_requests")}})
    return {"schema_version": 1, "source": "litellm-user-daily-activity",
            "currency": currency, "currency_source": "operator",
            "start_date": start, "end_date": end, "days_returned": len(days),
            "missing_days_count": (last-first).days + 1 - len(days),
            "completeness": "not_attested", "days": sorted(days, key=lambda row: row["date"])}


def fetch_daily(*, base_url, start, end, currency, key, allow_remote=False):
    _window(start, end, currency)
    url = origin(base_url, allow_remote) + PATH + "?" + urlencode({"start_date": start, "end_date": end})
    raw = get_json(url, key, 2*1024*1024, parse_float=Decimal)
    return normalize_daily(raw, start=start, end=end, currency=currency)


def main(argv=None):
    parser = _SafeParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--currency", required=True)
    parser.add_argument("--allow-remote", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = fetch_daily(base_url=args.base_url, start=args.start_date, end=args.end_date,
                             currency=args.currency, key=os.environ.get(KEY_ENV),
                             allow_remote=args.allow_remote)
    except (ValueError, OSError):
        print("Daily usage retrieval failed; no response or credential logged.", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
