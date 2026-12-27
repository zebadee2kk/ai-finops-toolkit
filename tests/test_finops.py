from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from ai_finops_toolkit.core import Usage,Price,PriceCatalogue,aggregate,reconcile_actual
from ai_finops_toolkit.collect import JSONLCollector,TransientReadError,read_with_retry,Checkpoint

BASE=dict(schema_version=1,source="fixture-source",event_id="1",timestamp="2026-01-01T12:00:00Z",provider="fixture-provider",model="fixture-model",workload="fixture-workload",input_tokens=100,output_tokens=50,cache_read_tokens=0,cache_write_tokens=0)
def event(**over):
    return Usage(**(BASE|over))
def price(**over):
    base=dict(provider="fixture-provider",model="fixture-model",effective_at="2025-01-01T00:00:00Z",source_ref="fictional-price-table",currency="USD",input_tokens="1",output_tokens="2",cache_read_tokens="0",cache_write_tokens="0")
    return Price(**(base|over))


class UsageTests(unittest.TestCase):
    def test_dedup_counts_and_totals(self):
        r=aggregate([event(),event(),event(event_id="2",input_tokens=20)],PriceCatalogue([price()]))
        self.assertEqual(r["records"],2)
        self.assertEqual(r["duplicate_records_skipped"],1)
        self.assertEqual(r["usage"]["input_tokens"]["sum"],120)
        self.assertEqual(r["cost_by_currency"]["USD"]["estimated_total"],"0.00032")

    def test_conflicting_duplicate_is_error(self):
        with self.assertRaises(ValueError):
            aggregate([event(),event(input_tokens=1)])

    def test_missing_not_zero(self):
        out=aggregate([event(input_tokens=None)],PriceCatalogue([price()]))
        self.assertEqual(out["usage"]["input_tokens"]["records_unknown"],1)
        self.assertEqual(out["unknown_cost_records"],1)
        self.assertEqual(out["cost_by_currency"],{})
        zero=aggregate([event(input_tokens=0)],PriceCatalogue([price()]))
        self.assertEqual(zero["usage"]["input_tokens"]["records_known"],1)

    def test_effective_pricing(self):
        catalogue=PriceCatalogue([price(),price(effective_at="2026-01-01T00:00:00Z",input_tokens="3")])
        out=aggregate([event()],catalogue)
        self.assertEqual(out["cost_by_currency"]["USD"]["estimated_total"],"0.0004")
        earlier=aggregate([event(timestamp="2025-12-31T12:00:00Z")],catalogue)
        self.assertEqual(earlier["cost_by_currency"]["USD"]["estimated_total"],"0.0002")

    def test_price_applies_from_its_exact_start_time(self):
        catalogue=PriceCatalogue([price(),price(effective_at="2026-01-01T12:00:00Z",input_tokens="3")])
        self.assertEqual(aggregate([event()],catalogue)["cost_by_currency"]["USD"]["estimated_total"],"0.0004")

    def test_missing_price(self):
        out=aggregate([event(cache_read_tokens=3)],PriceCatalogue([price(cache_read_tokens=None)]))
        self.assertEqual(out["unknown_cost_records"],1)

    def test_actual_not_estimate_and_currencies_separate(self):
        out=aggregate([event(actual_cost="0.50",actual_currency="USD"),event(event_id="2",actual_cost="0.25",actual_currency="GBP"),event(event_id="3")],PriceCatalogue([price()]))
        self.assertEqual(out["cost_by_currency"]["USD"]["actual_records"],1)
        self.assertEqual(out["cost_by_currency"]["USD"]["estimated_records"],1)
        self.assertEqual(out["cost_by_currency"]["GBP"]["actual_records"],1)
        self.assertEqual(reconcile_actual(out,{"USD":"0.5","GBP":"0.25"})["status"],"incomplete_actual_coverage")

    def test_reconciliation(self):
        out=aggregate([event(actual_cost="0.50",actual_currency="USD")])
        self.assertEqual(reconcile_actual(out,{"USD":"0.4"})["differences"]["USD"],"0.1")
        self.assertEqual(reconcile_actual(out,{"GBP":"0.4"})["status"],"currency_coverage_mismatch")

    def test_labels_not_echoed(self):
        out=aggregate([event(provider="SYNTHETIC_PROVIDER_MARKER",workload="SYNTHETIC_WORKLOAD_MARKER",source="SYNTHETIC_SOURCE",event_id="SYNTHETIC_ID")])
        self.assertNotIn("SYNTHETIC",json.dumps(out))
        grouped=aggregate([event(),event(event_id="2",workload="unapproved")],approved_workloads=("fixture-workload",))
        self.assertEqual(grouped["by_workload"]["fixture-workload"]["records"],1)
        self.assertEqual(grouped["by_workload"]["unattributed"]["records"],1)
        self.assertNotIn("unapproved",json.dumps(grouped))

    def test_invalid_schema(self):
        for value in (BASE|{"schema_version":True},BASE|{"input_tokens":True},BASE|{"input_tokens":-1},BASE|{"actual_cost":"NaN","actual_currency":"USD"},BASE|{"unexpected":"SYNTHETIC"},BASE|{"timestamp":"2026-01-01"}):
            with self.subTest(value=value),self.assertRaises(ValueError):
                Usage.from_mapping(value)

    def test_window_half_open(self):
        out=aggregate([event(),event(event_id="2",timestamp="2026-01-02T00:00:00Z")],start="2026-01-01T00:00:00Z",end="2026-01-02T00:00:00Z")
        self.assertEqual(out["records"],1)

    def test_window_includes_its_exact_start(self):
        out=aggregate([event(timestamp="2026-01-01T00:00:00Z")],start="2026-01-01T00:00:00Z",end="2026-01-02T00:00:00Z")
        self.assertEqual(out["records"],1)

    def test_price_duplicate(self):
        with self.assertRaises(ValueError):
            PriceCatalogue([price(),price()])

    def test_snapshot_checkpoint(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"fixture.jsonl"
            path.write_text("\n".join(json.dumps(asdict(e)) for e in [event(),event(event_id="2")])+"\n")
            collector=JSONLCollector(path)
            first=collector.read(limit=1)
            self.assertFalse(first.complete)
            second=collector.read(first.checkpoint,limit=1)
            self.assertTrue(second.complete)
            self.assertEqual(second.records[0].event_id,"2")
            path.write_text(path.read_text()+"\n")
            with self.assertRaises(ValueError):
                collector.read(second.checkpoint)

    def test_duplicate_json_keys_invalid_and_size_bound(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"fixture.jsonl";path.write_text('{"schema_version":1,"schema_version":1}\n')
            with self.assertRaises(ValueError):
                JSONLCollector(path).read()
            with self.assertRaises(ValueError):
                JSONLCollector(path,max_bytes=2).read()

    def test_bounded_read_retry(self):
        class Flaky:
            n=0
            def read(self,*args,**kw):
                self.n+=1
                if self.n<3:raise TransientReadError()
                return "ok"
        delays=[]
        self.assertEqual(read_with_retry(Flaky(),attempts=3,sleep=delays.append),"ok")
        self.assertEqual(delays,[1,2])
        with self.assertRaises(TransientReadError):
            read_with_retry(Flaky(),attempts=2,sleep=lambda _:None)

    def test_partial_outage_resumes_without_loss_or_double_count(self):
        events=[event(event_id=str(n)) for n in range(5)]
        class Unreliable:
            """Fails before some reads, as a source with a partial outage would."""
            def __init__(self,inner,failures):
                self.inner=inner;self.failures=list(failures)
            def read(self,checkpoint=None,*,limit=1000):
                if self.failures and self.failures.pop(0):raise TransientReadError()
                return self.inner.read(checkpoint,limit=limit)
        with TemporaryDirectory() as d:
            path=Path(d)/"fixture.jsonl"
            path.write_text("\n".join(json.dumps(asdict(e)) for e in events)+"\n")
            # First batch succeeds, then the source is down for longer than one call will retry.
            source=Unreliable(JSONLCollector(path),[False,True,True,True])
            delays=[]
            first=read_with_retry(source,limit=2,attempts=2,sleep=delays.append)
            with self.assertRaises(TransientReadError):
                read_with_retry(source,first.checkpoint,limit=2,attempts=2,sleep=delays.append)
            records=list(first.records);checkpoint=first.checkpoint;complete=first.complete
            while not complete:
                batch=read_with_retry(source,checkpoint,limit=2,attempts=2,sleep=delays.append)
                records+=batch.records;checkpoint=batch.checkpoint;complete=batch.complete
            self.assertEqual([r.event_id for r in records],["0","1","2","3","4"])
            self.assertEqual(delays,[1,1])
            # Reading a batch again after a lost checkpoint must not add to the totals.
            once=aggregate(records);again=aggregate(records+list(first.records))
            self.assertEqual((once.pop("duplicate_records_skipped"),again.pop("duplicate_records_skipped")),(0,2))
            self.assertEqual(again,once)

    def test_permanent_error_is_not_retried(self):
        class Broken:
            calls=0
            def read(self,*args,**kw):
                self.calls+=1;raise ValueError("invalid usage record")
        source=Broken()
        with self.assertRaises(ValueError):
            read_with_retry(source,attempts=5,sleep=lambda _:self.fail("slept"))
        self.assertEqual(source.calls,1)

    def test_explicit_price_provenance_and_no_default_echo(self):
        cat=PriceCatalogue([price(source_ref="SYNTHETIC_SOURCE_REF")])
        detail=cat.estimate_detail(event())
        self.assertEqual(detail.source_ref,"SYNTHETIC_SOURCE_REF")
        self.assertEqual(detail.effective_at,"2025-01-01T00:00:00+00:00")
        self.assertNotIn("SYNTHETIC_SOURCE_REF",json.dumps(aggregate([event()],cat)))

    def test_empty_reconciliation_and_invalid_group_allowlist(self):
        self.assertEqual(reconcile_actual(aggregate([]),{})["status"],"no_records")
        with self.assertRaises(ValueError):
            aggregate([event()],approved_workloads=([],))
        with self.assertRaises(ValueError):
            event(actual_cost="0e999999",actual_currency="USD")

    def test_extreme_timestamp_bounds_and_regular_file(self):
        with self.assertRaises(ValueError):
            event(timestamp="0001-01-01T00:00:00+23:00")
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                JSONLCollector(Path(d)).read()
            if hasattr(Path,"symlink_to"):
                target=Path(d)/"fixture.jsonl";target.write_text(json.dumps(asdict(event()))+"\n")
                link=Path(d)/"link.jsonl"
                try:
                    link.symlink_to(target)
                except OSError:
                    return  # platform may not allow symlinks for ordinary users
                with self.assertRaises(ValueError):
                    JSONLCollector(link).read()


    def test_precision_and_large_aggregate_reference(self):
        from decimal import localcontext, Inexact
        with localcontext() as ctx:
            ctx.prec=4;ctx.traps[Inexact]=True
            r=aggregate([event(actual_cost="0.123456789123",actual_currency="USD")])
            self.assertEqual(r["cost_by_currency"]["USD"]["actual_total"],"0.123456789123")
            self.assertEqual(reconcile_actual(r,{"USD":"0.123456789123"})["differences"]["USD"],"0.000000000000")
            r=aggregate([event(actual_cost="100000000",actual_currency="USD"),event(event_id="2",actual_cost="100000000",actual_currency="USD")])
            self.assertEqual(reconcile_actual(r,{"USD":"200000000"})["differences"]["USD"],"0")

    def test_cross_window_conflicts_and_explicit_invalid_time(self):
        with self.assertRaises(ValueError):
            aggregate([event(),event(timestamp="2025-01-01T00:00:00Z")],start="2026-01-01T00:00:00Z")
        with self.assertRaises(ValueError):aggregate([event()],start="")
        with self.assertRaises(ValueError):event(timestamp="2026-01-01T00:00:00.0000001Z")

    def test_limit_with_trailing_blank_lines(self):
        with TemporaryDirectory() as temp:
            p=Path(temp)/"sample.jsonl"
            p.write_text(json.dumps(asdict(event()))+"\n\n")
            self.assertTrue(JSONLCollector(p).read(limit=1).complete)

    def test_regular_price_file_only(self):
        from ai_finops_toolkit.collect import read_regular_file
        with TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):read_regular_file(temp,100)
