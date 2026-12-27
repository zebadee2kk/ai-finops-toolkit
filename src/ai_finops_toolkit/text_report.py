"""Plain-text view of an aggregate report. It adds no data that the report lacks."""
from __future__ import annotations

_UNIT_NAMES = (
    ("input_tokens", "Input (uncached)"),
    ("output_tokens", "Output"),
    ("cache_read_tokens", "Cache read"),
    ("cache_write_tokens", "Cache write"),
)


def _records(count: int) -> str:
    return f"{count:,} record" + ("" if count == 1 else "s")


def _section(rollup: dict) -> list[str]:
    total = rollup["records"]
    lines = [f"  Records: {total:,}"]
    if not total:
        return lines
    lines.append("  Tokens:")
    for key, name in _UNIT_NAMES:
        usage = rollup["usage"][key]
        unknown = usage["records_unknown"]
        if not usage["records_known"]:
            lines.append(f"    {name:<17}unknown for every record")
            continue
        note = f"  (at least; unknown for {unknown:,} of {_records(total)})" if unknown else ""
        lines.append(f"    {name:<17}{usage['sum']:,}{note}")
    lines.append("  Cost:")
    for currency, cost in rollup["cost_by_currency"].items():
        if cost["actual_records"]:
            lines.append(f"    {currency} actual     {cost['actual_total']}  ({_records(cost['actual_records'])})")
        if cost["estimated_records"]:
            lines.append(f"    {currency} estimated  {cost['estimated_total']}  ({_records(cost['estimated_records'])})")
    unknown = rollup["unknown_cost_records"]
    if unknown:
        lines.append(f"    Cost unknown for {unknown:,} of {_records(total)}")
    return lines


def render_text(report: dict) -> str:
    """Render the result of `aggregate`. Gaps are stated, never shown as zero."""
    lines = ["AI usage report"]
    window = report.get("explicit_window")
    if window:
        lines.append(f"Period: from {window['start_inclusive'] or 'the first record'}"
                     f" up to, not including, {window['end_exclusive'] or 'no end set'}")
    skipped = report["duplicate_records_skipped"]
    if skipped:
        lines.append(f"Duplicates left out: {skipped:,}")
    lines += ["", "Total", *_section(report)]
    for label, rollup in report.get("by_workload", {}).items():
        title = "Unattributed (no workload, or one not approved for display)" if label == "unattributed" else f"Workload: {label}"
        lines += ["", title, *_section(rollup)]
    if any(cost["estimated_records"] for cost in report["cost_by_currency"].values()):
        lines += ["", "Estimates use the supplied price list. They are not an invoice."]
    return "\n".join(lines)
