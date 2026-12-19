"""Read-only immutable snapshot collector; no account or billing access."""
from dataclasses import dataclass
import hashlib
import json
import os
import stat
from pathlib import Path
import time
from typing import Protocol, Callable

from .core import Usage


@dataclass(frozen=True)
class Checkpoint:
    snapshot_sha256: str
    line_index: int


@dataclass(frozen=True)
class Batch:
    records: tuple[Usage,...]
    checkpoint: Checkpoint
    complete: bool


class Collector(Protocol):
    def read(self, checkpoint:Checkpoint|None=None, *, limit:int=1000) -> Batch: ...


class JSONLCollector:
    """Reads only explicitly provided immutable JSONL snapshots, with bounded bytes."""

    def __init__(self,path:Path|str,*,max_bytes:int=16_000_000):
        if type(max_bytes) is not int or not 1<=max_bytes<=64_000_000:
            raise ValueError("invalid byte bound")
        self.path=Path(path);self.max_bytes=max_bytes

    def read(self,checkpoint=None,*,limit=1000):
        if type(limit) is not int or not 1<=limit<=10000:
            raise ValueError("invalid batch size")
        raw=read_regular_file(self.path,self.max_bytes)
        digest=hashlib.sha256(raw).hexdigest()
        lines=raw.splitlines()
        position=0
        if checkpoint is not None:
            if not isinstance(checkpoint,Checkpoint) or checkpoint.snapshot_sha256!=digest or type(checkpoint.line_index) is not int or not 0<=checkpoint.line_index<=len(lines):
                raise ValueError("checkpoint does not match snapshot")
            position=checkpoint.line_index
        out=[]
        while position<len(lines) and len(out)<limit:
            line=lines[position];position+=1
            if not line.strip():
                continue
            if len(line)>32768:
                raise ValueError("oversized usage record")
            try:
                out.append(Usage.from_mapping(json.loads(line.decode("utf-8"),object_pairs_hook=_unique)))
            except (UnicodeError,ValueError,RecursionError):
                raise ValueError("invalid usage record") from None
        while position<len(lines) and not lines[position].strip():
            position+=1
        return Batch(tuple(out),Checkpoint(digest,position),position==len(lines))


def read_regular_file(path, max_bytes):
    path=Path(path)
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("input must be a regular file")
    flags=os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0)|getattr(os,"O_BINARY",0)
    fd=os.open(path,flags)
    with os.fdopen(fd,"rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("input must be a regular file")
        raw=stream.read(max_bytes+1)
    if len(raw)>max_bytes:
        raise ValueError("input too large")
    return raw


def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key]=value
    return result


class TransientReadError(RuntimeError):
    """A collector explicitly signals safe read-only retry."""


def read_with_retry(collector:Collector,checkpoint:Checkpoint|None=None,*,limit:int=1000,
                    attempts:int=3,sleep:Callable[[float],None]=time.sleep):
    if type(attempts) is not int or not 1<=attempts<=5:
        raise ValueError("invalid retry limit")
    for n in range(attempts):
        try:
            return collector.read(checkpoint,limit=limit)
        except TransientReadError:
            if n+1==attempts:
                raise TransientReadError("read retry limit exceeded") from None
            sleep(min(2**n,8))
    raise AssertionError("unreachable")
