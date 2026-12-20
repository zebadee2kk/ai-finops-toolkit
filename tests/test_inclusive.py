import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ai_finops_toolkit.cli import main
from ai_finops_toolkit.core import aggregate, Price, PriceCatalogue
from ai_finops_toolkit.inclusive import from_inclusive_mapping, read_inclusive_snapshot


def row(**kw):
    return dict(schema_version=1, source="fixture", event_id="event-1",
                timestamp="2026-01-01T00:00:00Z", provider="sample", model="sample",
                prompt_tokens=100, completion_tokens=50) | kw


class InclusiveUsageTests(unittest.TestCase):
    def test_disjoint_cache_counts(self):
        item = from_inclusive_mapping(row(cached_prompt_tokens=25, cache_write_tokens=0))
        self.assertEqual((item.input_tokens,item.cache_read_tokens,item.output_tokens,item.cache_write_tokens),(75,25,50,0))

    def test_unknown_cache_not_zero_and_no_estimate(self):
        item = from_inclusive_mapping(row())
        self.assertIsNone(item.input_tokens)
        self.assertIsNone(item.cache_read_tokens)
        self.assertIsNone(item.cache_write_tokens)
        self.assertEqual(item.output_tokens, 50)
        prices=PriceCatalogue([Price("sample","sample","2025-01-01T00:00:00Z","USD","fixture","1","2","0","0")])
        self.assertIsNone(prices.estimate(item))

    def test_reject_overlapping_or_ambiguous_cache_creation(self):
        for kwargs in ({"cached_prompt_tokens":101},{"cached_prompt_tokens":True},
                       {"cache_write_tokens":1},{"prompt_tokens":None,"cached_prompt_tokens":0},
                       {"completion_tokens":-1},{"messages":["fixture"]},{"schema_version":True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                from_inclusive_mapping(row(**kwargs))

    def test_dedup_and_conflicting_duplicate(self):
        x=from_inclusive_mapping(row(cached_prompt_tokens=0,cache_write_tokens=0))
        duplicate=aggregate([x,x])
        self.assertEqual(duplicate["duplicate_records_skipped"],1)
        duplicate["duplicate_records_skipped"]=0
        self.assertEqual(duplicate,aggregate([x]))
        y=from_inclusive_mapping(row(cached_prompt_tokens=1,cache_write_tokens=0))
        with self.assertRaises(ValueError):
            aggregate([x,y])

    def test_cli_report_and_safe_output(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"usage.jsonl"
            p.write_text(json.dumps(row(cached_prompt_tokens=25,cache_write_tokens=0))+"\n")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(["report-inclusive","--input",str(p)]),0)
                self.assertNotIn("event-1",out.getvalue())
                self.assertNotIn('"sample"',out.getvalue())
            p.write_text('{"schema_version":1,"schema_version":1,"secret":"fixture-marker"}')
            with self.assertRaises(ValueError):
                read_inclusive_snapshot(p)
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(["report-inclusive","--input",str(p)]),2)
                self.assertNotIn("fixture-marker",err.getvalue())
