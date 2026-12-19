"""Typed metadata-only usage accounting. Estimates are not invoices."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext, Context
import re
from typing import Iterable

_MONEY_CONTEXT = Context(prec=48)

_UNITS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")


def _label(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("invalid metadata label")
    return value


def _time(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("invalid timestamp")
    if re.search(r"[.,]\d{7,}", value):
        raise ValueError("timestamp precision exceeds microseconds")
    try:
        result = datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError:
        raise ValueError("invalid timestamp") from None
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("timezone-aware timestamp required")
    try:
        return result.astimezone(timezone.utc)
    except (OverflowError, ValueError):
        raise ValueError("timestamp outside supported UTC range") from None


def _currency(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Z]{3}", value):
        raise ValueError("currency must be a three-letter code")
    return value


def _amount(value, *, maximum=Decimal("100000000")):
    if value is None:
        return None
    if not isinstance(value,(str,Decimal)) or len(str(value)) > 80:
        raise ValueError("costs must be decimal strings")
    try:
        result=Decimal(value)
    except InvalidOperation:
        raise ValueError("invalid cost") from None
    if not result.is_finite() or result<0 or result>maximum or not -12 <= result.as_tuple().exponent <= 12:
        raise ValueError("invalid cost")
    return result


def _unit(value):
    if value is not None and (type(value) is not int or not 0<=value<=10**10):
        raise ValueError("invalid usage count")
    return value


@dataclass(frozen=True)
class Usage:
    schema_version: int
    source: str
    event_id: str
    timestamp: str
    provider: str
    model: str
    workload: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    actual_cost: str | None = None
    actual_currency: str | None = None

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version!=1:
            raise ValueError("unsupported usage schema")
        for label in (self.source,self.event_id,self.provider,self.model):
            _label(label)
        if self.workload is not None:
            _label(self.workload)
        object.__setattr__(self,"timestamp",_time(self.timestamp).isoformat())
        for unit in _UNITS:
            _unit(getattr(self,unit))
        if (self.actual_cost is None)!=(self.actual_currency is None):
            raise ValueError("cost and currency must be paired")
        if self.actual_cost is not None:
            with localcontext(_MONEY_CONTEXT):
                object.__setattr__(self,"actual_cost",str(_amount(self.actual_cost).normalize()))
            _currency(self.actual_currency)

    @classmethod
    def from_mapping(cls, value):
        if not isinstance(value,dict) or set(value)-set(cls.__dataclass_fields__):
            raise ValueError("unknown or invalid usage fields")
        try:
            return cls(**value)
        except TypeError:
            raise ValueError("missing or invalid usage fields") from None


@dataclass(frozen=True)
class Price:
    provider: str
    model: str
    effective_at: str
    currency: str
    source_ref: str
    input_tokens: str | None = None
    output_tokens: str | None = None
    cache_read_tokens: str | None = None
    cache_write_tokens: str | None = None

    def __post_init__(self):
        _label(self.provider);_label(self.model);_currency(self.currency);_label(self.source_ref)
        object.__setattr__(self,"effective_at",_time(self.effective_at).isoformat())
        for name in _UNITS:
            amount=_amount(getattr(self,name))
            object.__setattr__(self,name,str(amount) if amount is not None else None)

    @classmethod
    def from_mapping(cls,value):
        if not isinstance(value,dict) or set(value)-set(cls.__dataclass_fields__):
            raise ValueError("unknown or invalid price fields")
        try:
            return cls(**value)
        except TypeError:
            raise ValueError("missing price fields") from None


@dataclass(frozen=True)
class EstimateDetail:
    currency: str
    amount: Decimal
    effective_at: str
    source_ref: str


class PriceCatalogue:
    def __init__(self,prices:Iterable[Price]):
        self._prices={}
        keys=set()
        for item in prices:
            if not isinstance(item,Price):
                raise ValueError("invalid price entry")
            key=(item.provider,item.model,_time(item.effective_at))
            if key in keys:
                raise ValueError("duplicate effective price")
            keys.add(key)
            if len(keys)>10000:
                raise ValueError("price catalogue too large")
            self._prices.setdefault(key[:2],[]).append((key[2],item))
        self._index={}
        for key,items in self._prices.items():
            items.sort(key=lambda item:item[0])
            self._index[key]=([date for date,_ in items],[item for _,item in items])

    def estimate_detail(self,record:Usage) -> EstimateDetail | None:
        """Explicit local price provenance; aggregate reports omit source references."""
        point=_time(record.timestamp)
        dates,items=self._index.get((record.provider,record.model),([],[]))
        index=bisect_right(dates,point)-1
        if index<0:
            return None
        price=items[index]
        total=Decimal(0)
        with localcontext(_MONEY_CONTEXT):
            for unit in _UNITS:
                count=getattr(record,unit); rate=getattr(price,unit)
                if count is None or (count and rate is None):
                    return None
                if count:
                    total+=Decimal(count)*Decimal(rate)/Decimal(1_000_000)
        return EstimateDetail(price.currency,total,price.effective_at,price.source_ref)

    def estimate(self,record:Usage):
        detail=self.estimate_detail(record)
        return (detail.currency,detail.amount) if detail is not None else None


def _metric():
    return {key:{"sum":0,"records_known":0,"records_unknown":0} for key in _UNITS}


def _money_bucket():
    return {"actual_total":Decimal(0),"actual_records":0,"estimated_total":Decimal(0),"estimated_records":0}


class _Rollup:
    def __init__(self):
        self.records=0
        self.usage=_metric()
        self.money={}
        self.unknown_cost_records=0

    def add(self,record,estimate):
        self.records+=1
        for unit in _UNITS:
            count=getattr(record,unit)
            if count is None:
                self.usage[unit]["records_unknown"]+=1
            else:
                self.usage[unit]["records_known"]+=1
                self.usage[unit]["sum"]+=count
        if record.actual_cost is not None:
            bucket=self.money.setdefault(record.actual_currency,_money_bucket())
            bucket["actual_total"]+=Decimal(record.actual_cost)
            bucket["actual_records"]+=1
        elif estimate is not None:
            code,amount=estimate
            bucket=self.money.setdefault(code,_money_bucket())
            bucket["estimated_total"]+=amount
            bucket["estimated_records"]+=1
        else:
            self.unknown_cost_records+=1

    def output(self):
        return {"records":self.records,"usage":self.usage,"cost_by_currency":{
            code:{key:format(value,"f") if isinstance(value,Decimal) else value for key,value in entry.items()}
            for code,entry in sorted(self.money.items())},"unknown_cost_records":self.unknown_cost_records}


def aggregate(records:Iterable[Usage],catalogue:PriceCatalogue|None=None, *,
              approved_workloads:tuple[str,...]=(), start:str|None=None,end:str|None=None,
              max_records:int=100_000):
    """Default output never emits source/event/provider/model/workload labels.

    An explicitly approved workload list enables grouping; other labels become
    a fixed 'unattributed' bucket. Conflicting duplicates fail, never inflate totals.
    """
    if not isinstance(approved_workloads,tuple) or len(approved_workloads)>100:
        raise ValueError("invalid approved workload list")
    for label in approved_workloads:
        _label(label)
    if len(set(approved_workloads))!=len(approved_workloads) or "unattributed" in approved_workloads:
        raise ValueError("invalid approved workload list")
    if type(max_records) is not int or not 1<=max_records<=1_000_000:
        raise ValueError("invalid record bound")
    lower,upper=_time(start) if start is not None else None,_time(end) if end is not None else None
    if lower is not None and upper is not None and lower>=upper:
        raise ValueError("invalid window")
    seen={}
    rollup=_Rollup()
    grouped={}
    duplicates=0
    for i,record in enumerate(records):
        if i>=max_records:
            raise ValueError("record limit exceeded")
        if not isinstance(record,Usage):
            raise ValueError("invalid record")
        dt=_time(record.timestamp)
        in_window = not ((lower is not None and dt<lower) or (upper is not None and dt>=upper))
        key=(record.source,record.event_id)
        if key in seen:
            if seen[key]!=record:
                raise ValueError("conflicting duplicate usage event")
            if in_window:
                duplicates+=1
            continue
        seen[key]=record
        if not in_window:
            continue
        estimate=catalogue.estimate(record) if catalogue is not None and record.actual_cost is None else None
        with localcontext(_MONEY_CONTEXT):
            rollup.add(record,estimate)
            if approved_workloads:
                group=record.workload if record.workload in approved_workloads else "unattributed"
                grouped.setdefault(group,_Rollup()).add(record,estimate)
    result=rollup.output()
    result["schema_version"]=1
    result["duplicate_records_skipped"]=duplicates
    if lower is not None or upper is not None:
        result["explicit_window"]={"start_inclusive":lower.isoformat() if lower else None,"end_exclusive":upper.isoformat() if upper else None}
    if approved_workloads:
        result["by_workload"]={label:row.output() for label,row in sorted(grouped.items())}
    return result


def reconcile_actual(report:dict,reference:dict[str,str]):
    """Compare comparable reported actual totals only when all records have actual cost."""
    totals=report["cost_by_currency"]
    if not report["records"]:
        return {"status":"no_records","differences":{}}
    if report["unknown_cost_records"] or sum(b["actual_records"] for b in totals.values())!=report["records"]:
        return {"status":"incomplete_actual_coverage","differences":{}}
    if set(reference)!=set(totals):
        return {"status":"currency_coverage_mismatch","differences":{}}
    differences={}
    for code,expected in reference.items():
        _currency(code)
        amount=_amount(expected,maximum=Decimal("100000000000000"))
        if amount is None:
            raise ValueError("reference actual is required")
        with localcontext(_MONEY_CONTEXT):
            differences[code]=format(Decimal(totals[code]["actual_total"])-amount,"f")
    return {"status":"compared","differences":differences}
