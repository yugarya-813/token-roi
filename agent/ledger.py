"""Count of LLM requests per Pacific day, kept in a shared append-only file (logs/llm_calls.jsonl).

The daily cap must hold even when two programs run at once, so a request is written down before it is sent:

    reserve(cap)  under a file lock: read what is new, stop if the cap is reached, else add one row
    finish(...)   after the request: add a "result" row with its tokens; it is not counted again

- Only new bytes are read. The count for each day is kept in memory and the reader remembers where it stopped.
- Days come from each row's own timestamp, so the count changes over at Pacific midnight without a reset.
- A new process starts from an empty count and reads the whole file once.
- When in doubt it counts too many, never too few: a line that can't be read counts against every day, a
  half-written last line counts as one request, and today's count never goes down while the process runs, even if
  the file is replaced or shortened.
- A request that was reserved but never sent (the program was killed in between) still counts.

Rows written before this format (one row per request, added after it) count the same way.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time
import uuid
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")
TAIL = 256          # bytes before the read position that must be unchanged, or the file is read again
LOCK_WAIT_S = 30.0  # give up (and send nothing) if another process holds the lock this long


class DailyCapReached(RuntimeError):
    pass


class LedgerBusy(RuntimeError):
    """The lock could not be taken, so the cap can't be checked and no request may be sent."""


def pacific_day(ts: dt.datetime) -> str:
    return ts.astimezone(PACIFIC).strftime("%Y-%m-%d")


if os.name == "nt":
    import msvcrt

    def _try_lock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _try_lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class CallLedger:
    def __init__(self, path: Path, now: Callable[[], dt.datetime], lock_wait_s: float = LOCK_WAIT_S):
        self.path = Path(path)
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self.lock_wait_s = lock_wait_s
        self._now = now
        self._mutex = threading.RLock()
        self._least: dict[str, int] = {}  # day -> highest count seen by this process
        self._restart()

    # ------------------------------------------------------------ reading
    def _restart(self) -> None:
        self._pos = 0                       # everything before this has been counted (whole lines only)
        self._tail = b""
        self._file_id: tuple | None = None
        self._days: Counter[str] = Counter()
        self._unreadable = 0

    @staticmethod
    def _day_of(line: bytes) -> str | None:
        """Pacific day this row counts toward; None for a result row. Raises if the row can't be read."""
        row = json.loads(line)
        if row.get("kind") == "result":
            return None
        return pacific_day(dt.datetime.fromisoformat(row["at"]))

    def _read(self, f, start: int) -> bytes:
        f.seek(start)
        return f.read()

    def _refresh(self, today: str) -> tuple[int, bytes]:
        """Read what was added since the last call. Returns today's count and any unfinished last line."""
        rest = b""
        try:
            with open(self.path, "rb") as f:
                st = os.fstat(f.fileno())
                file_id = (st.st_dev, st.st_ino)
                if self._pos:
                    f.seek(self._pos - len(self._tail))
                    if file_id != self._file_id or st.st_size < self._pos or f.read(len(self._tail)) != self._tail:
                        self._restart()  # replaced or shortened: count it again from the top
                self._file_id = file_id
                new = self._read(f, self._pos)
        except FileNotFoundError:
            self._restart()
            new = b""
        end = new.rfind(b"\n") + 1
        lines, rest = new[:end], new[end:]
        for line in lines.splitlines():
            if not line.strip():
                continue
            try:
                day = self._day_of(line)
            except (ValueError, KeyError, TypeError, AttributeError):
                self._unreadable += 1
                continue
            if day:
                self._days[day] += 1
        if end:
            self._pos += end
            self._tail = (self._tail + lines)[-TAIL:]
        n = self._days[today] + self._unreadable
        if rest.strip():
            try:
                n += self._day_of(rest) == today
            except (ValueError, KeyError, TypeError, AttributeError):
                n += 1
        n = max(n, self._least.get(today, 0))
        self._least[today] = n
        return n, rest

    def count(self) -> int:
        """Requests in the current Pacific day, by every process that uses this file."""
        with self._mutex:
            return self._refresh(pacific_day(self._now()))[0]

    # ------------------------------------------------------------ writing
    @contextmanager
    def _locked(self):
        """One writer at a time, across threads and processes. The system frees the lock if a process dies."""
        with self._mutex:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o644)
            try:
                deadline = time.monotonic() + self.lock_wait_s
                while True:
                    try:
                        _try_lock(fd)
                        break
                    except OSError as e:
                        if time.monotonic() >= deadline:
                            raise LedgerBusy(f"{self.lock_path} stayed locked for {self.lock_wait_s:.0f}s; "
                                             "no request was sent") from e
                        time.sleep(0.01)
                try:
                    yield
                finally:
                    _unlock(fd)
            finally:
                os.close(fd)

    def _append(self, row: dict, rest: bytes) -> None:
        # a line cut off by a crash gets its own line end, so it can't swallow this row
        data = (b"\n" if rest else b"") + json.dumps(row).encode() + b"\n"
        with open(self.path, "ab") as f:
            f.write(data)

    def reserve(self, cap: int, **info) -> str:
        """Count one request before it is sent, or raise DailyCapReached. Returns the id for finish()."""
        with self._locked():
            now = self._now()
            day = pacific_day(now)
            n, rest = self._refresh(day)
            if n >= cap:
                raise DailyCapReached(f"{cap} LLM requests already made today (llm_daily_call_cap)")
            rid = uuid.uuid4().hex[:12]
            self._append({"day": day, "at": now.isoformat(), "id": rid, **info}, rest)
            self._least[day] = max(self._least.get(day, 0), n + 1)
            return rid

    def finish(self, rid: str, **info) -> None:
        """Add the outcome of a reserved request. For the record only: it is not counted."""
        with self._locked():
            now = self._now()
            _, rest = self._refresh(pacific_day(now))
            self._append({"day": pacific_day(now), "at": now.isoformat(), "id": rid, "kind": "result", **info}, rest)
