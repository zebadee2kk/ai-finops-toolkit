"""Normalize explicitly selected inclusive prompt counters, not raw provider logs."""
import json

from .collect import _unique, read_regular_file
from .core import Usage

_REQUIRED = {"schema_version", "source", "event_id", "timestamp", "provider", "model",
             "prompt_tokens", "completion_tokens"}
_OPTIONAL = {"cached_prompt_tokens", "cache_write_tokens", "workload", "actual_cost", "actual_currency"}


def _count(value):
    if value is not None and (type(value) is not int or not 0 <= value <= 10**10):
        raise ValueError("invalid inclusive usage count")
    return value


def from_inclusive_mapping(row):
    """Schema v1: prompt total includes cache reads; output total is not subdivided.

    Cache creation is not supported by this adapter; only explicit zero or
    unknown is accepted. Unknown cache read count makes uncached input unknown.
    The caller must verify counter semantics for each upstream export.
    """
    if (not isinstance(row, dict) or not _REQUIRED <= row.keys() <= _REQUIRED | _OPTIONAL
            or type(row["schema_version"]) is not int or row["schema_version"] != 1):
        raise ValueError("invalid inclusive usage fields")
    prompt = _count(row["prompt_tokens"])
    cached = _count(row.get("cached_prompt_tokens"))
    output = _count(row["completion_tokens"])
    write = _count(row.get("cache_write_tokens"))
    if write not in (0, None):
        raise ValueError("cache creation requires disjoint input schema")
    if cached is not None and (prompt is None or cached > prompt):
        raise ValueError("invalid cached prompt subset")
    # Never assume an absent cache count is zero, or overlap billing categories.
    uncached = prompt - cached if prompt is not None and cached is not None else None
    fields = {k: row[k] for k in ("schema_version", "source", "event_id", "timestamp", "provider", "model")}
    fields.update({k: row[k] for k in ("workload", "actual_cost", "actual_currency") if k in row})
    return Usage(**fields, input_tokens=uncached, output_tokens=output,
                 cache_read_tokens=cached, cache_write_tokens=write)


def read_inclusive_snapshot(path):
    """Read explicitly selected metadata JSONL. No network, scan or raw traces."""
    raw = read_regular_file(path, 16_000_000)
    records = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        if len(records) >= 10_000 or len(line) > 32768:
            raise ValueError("inclusive input limit exceeded")
        try:
            records.append(from_inclusive_mapping(json.loads(line, object_pairs_hook=_unique)))
        except (ValueError, RecursionError):
            raise ValueError("invalid inclusive usage record") from None
    return tuple(records)
