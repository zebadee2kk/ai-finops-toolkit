"""Read-only usage reporting using explicit input files and synthetic demo."""
import argparse
import json
from pathlib import Path
import sys

from . import __version__
from .core import Usage, Price, PriceCatalogue, aggregate
from .collect import JSONLCollector, _unique, read_regular_file
from .inclusive import read_inclusive_snapshot
from .text_report import render_text


class _SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Invalid command arguments; use --help.\n")


def main(argv=None):
    p=_SafeParser(description=__doc__)
    p.add_argument("--version",action="version",version=__version__)
    sub=p.add_subparsers(dest="mode",required=True)
    demo=sub.add_parser("demo")
    demo.add_argument("--format",choices=("json","text"),default="json")
    for mode in ("report", "report-inclusive"):
        r=sub.add_parser(mode)
        r.add_argument("--input",required=True)
        r.add_argument("--prices")
        r.add_argument("--workload",action="append",default=[])
        r.add_argument("--format",choices=("json","text"),default="json")
    args=p.parse_args(argv)
    try:
        if args.mode=="demo":
            common=dict(schema_version=1,source="fixture",timestamp="2026-01-01T00:00:00Z",provider="sample",model="sample",input_tokens=100,output_tokens=50,cache_read_tokens=0,cache_write_tokens=0)
            event=Usage(event_id="event-1",**common)
            price=Price("sample","sample","2025-01-01T00:00:00Z","USD","synthetic-catalogue","1","2","0","0")
            result=aggregate([event,event],PriceCatalogue([price]))
        else:
            prices=None
            if args.prices:
                raw=read_regular_file(args.prices,1_000_000)
                items=json.loads(raw,object_pairs_hook=_unique)
                if not isinstance(items,list):
                    raise ValueError("price list required")
                prices=PriceCatalogue(Price.from_mapping(item) for item in items)
            if args.mode == "report-inclusive":
                records = read_inclusive_snapshot(args.input)
            else:
                collector=JSONLCollector(args.input)
                # Reuse one immutable snapshot batch at the documented limit.
                batch=collector.read(limit=10000)
                if not batch.complete:
                    raise ValueError("CLI input exceeds 10000 records; use a bounded library workflow")
                records = batch.records
            result=aggregate(records,prices,approved_workloads=tuple(args.workload))
        print(render_text(result) if args.format=="text" else json.dumps(result,indent=2,sort_keys=True))
        return 0
    except (ValueError,OSError,RecursionError):
        print("Invalid input or incomplete snapshot; no raw record logged.",file=sys.stderr)
        return 2
