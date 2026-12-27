import contextlib
import io
import json
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from ai_finops_toolkit.cli import main
from ai_finops_toolkit.core import Price, PriceCatalogue, Usage, aggregate
from ai_finops_toolkit.text_report import render_text

UNITS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
PRICES = PriceCatalogue([Price("MARK-provider", "MARK-model", "2025-01-01T00:00:00Z", "USD",
                               "MARK-price", "1", "2", "0", "0")])


def event(number, **over):
    base = dict(schema_version=1, source="MARK-source", event_id=f"MARK-{number}",
                timestamp="2026-01-01T12:00:00Z", provider="MARK-provider", model="MARK-model",
                workload="team-a", input_tokens=1000, output_tokens=500, cache_read_tokens=0,
                cache_write_tokens=0)
    return Usage(**(base | over))


def mixed():
    return [event(1), event(1), event(2, actual_cost="0.50", actual_currency="GBP"),
            event(3, workload="MARK-unapproved", input_tokens=None), event(4, workload=None)]


class TextReportTests(unittest.TestCase):
    def test_whole_report(self):
        text = render_text(aggregate(mixed(), PRICES, approved_workloads=("team-a",)))
        self.assertEqual(text, """\
AI usage report
Duplicates left out: 1

Total
  Records: 4
  Tokens:
    Input (uncached) 3,000  (at least; unknown for 1 of 4 records)
    Output           2,000
    Cache read       0
    Cache write      0
  Cost:
    GBP actual     0.5  (1 record)
    USD estimated  0.004  (2 records)
    Cost unknown for 1 of 4 records

Workload: team-a
  Records: 2
  Tokens:
    Input (uncached) 2,000
    Output           1,000
    Cache read       0
    Cache write      0
  Cost:
    GBP actual     0.5  (1 record)
    USD estimated  0.002  (1 record)

Unattributed (no workload, or one not approved for display)
  Records: 2
  Tokens:
    Input (uncached) 1,000  (at least; unknown for 1 of 2 records)
    Output           1,000
    Cache read       0
    Cache write      0
  Cost:
    USD estimated  0.002  (1 record)
    Cost unknown for 1 of 2 records

Estimates use the supplied price list. They are not an invoice.""")

    def test_no_label_is_shown_unless_approved(self):
        for approved in ((), ("team-a",)):
            self.assertNotIn("MARK", render_text(aggregate(mixed(), PRICES, approved_workloads=approved)))
        self.assertNotIn("team-a", render_text(aggregate(mixed(), PRICES)))

    def test_unknown_is_not_shown_as_zero(self):
        text = render_text(aggregate([event(1, cache_read_tokens=None)]))
        self.assertIn("Cache read       unknown for every record", text)
        self.assertIn("Cache write      0", text)
        self.assertNotIn("not an invoice", text)

    def test_empty_report_and_period(self):
        self.assertEqual(render_text(aggregate([])), "AI usage report\n\nTotal\n  Records: 0")
        text = render_text(aggregate([event(1)], start="2026-01-01T00:00:00Z", end="2026-01-02T00:00:00Z"))
        self.assertIn("Period: from 2026-01-01T00:00:00+00:00 up to, not including, 2026-01-02T00:00:00+00:00", text)

    def test_groups_add_up_to_the_totals(self):
        report = aggregate(mixed(), PRICES, approved_workloads=("team-a",))
        groups = list(report["by_workload"].values())
        for field in ("records", "unknown_cost_records"):
            self.assertEqual(sum(g[field] for g in groups), report[field])
        for unit in UNITS:
            for field in ("sum", "records_known", "records_unknown"):
                self.assertEqual(sum(g["usage"][unit][field] for g in groups), report["usage"][unit][field])
        for currency, total in report["cost_by_currency"].items():
            for field, value in total.items():
                parts = [Decimal(g["cost_by_currency"][currency][field]) for g in groups if currency in g["cost_by_currency"]]
                self.assertEqual(sum(parts), Decimal(value))

    def test_command_line_format(self):
        def run(*args):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(list(args)), 0)
            return out.getvalue()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "MARK-usage.jsonl"
            path.write_text(json.dumps(event(1).__dict__) + "\n")
            text = run("report", "--input", str(path), "--format", "text")
            self.assertTrue(text.startswith("AI usage report\n"))
            self.assertNotIn("MARK", text)
            self.assertEqual(json.loads(run("report", "--input", str(path)))["records"], 1)


if __name__ == "__main__":
    unittest.main()
