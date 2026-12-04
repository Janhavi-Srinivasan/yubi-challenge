"""Append-only, hash-chained JSONL audit log. Editing, deleting, or reordering any line breaks the chain."""
from __future__ import annotations

import hashlib
import json
from typing import Iterable, List, Optional, Tuple

GENESIS = "0" * 64


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def _digest(prev: str, body: dict) -> str:
    return hashlib.sha256((prev + _canon(body)).encode()).hexdigest()


class AuditLog:
    def __init__(self, path: Optional[str] = None):
        self.path, self.records, self._prev = path, [], GENESIS
        self._fh = open(path, "w") if path else None

    def append(self, body: dict) -> dict:
        rec = dict(body, seq=len(self.records), prev_hash=self._prev)
        rec["hash"] = _digest(self._prev, {k: v for k, v in rec.items() if k != "hash"})
        self._prev = rec["hash"]
        self.records.append(rec)
        if self._fh:
            self._fh.write(_canon(rec) + "\n")
        return rec

    def close(self) -> None:
        if self._fh:
            self._fh.close()
            self._fh = None


def read_log(path: str) -> List[dict]:
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def verify_chain(records: Iterable[dict]) -> Tuple[bool, str]:
    prev = GENESIS
    for i, rec in enumerate(records):
        if rec.get("seq") != i:
            return False, f"sequence break at line {i}"
        if rec.get("prev_hash") != prev:
            return False, f"prev_hash mismatch at seq {i}"
        body = {k: v for k, v in rec.items() if k != "hash"}
        if _digest(prev, body) != rec.get("hash"):
            return False, f"hash mismatch (record altered) at seq {i}"
        prev = rec["hash"]
    return True, "ok"
