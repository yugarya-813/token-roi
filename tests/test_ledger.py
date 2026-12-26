"""The daily request count: Pacific midnight, restarts, other processes, and the cap itself. No real LLM calls."""
import datetime as dt
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from agent.ledger import CallLedger, DailyCapReached, LedgerBusy

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc
NOON = dt.datetime(2026, 12, 19, 20, 0, tzinfo=UTC)  # noon Pacific


class Clock:
    def __init__(self, at=NOON):
        self.at = at

    def __call__(self):
        return self.at


@pytest.fixture
def path(tmp_path):
    return tmp_path / "logs" / "calls.jsonl"


def spawn(code, *args):
    return subprocess.Popen([sys.executable, "-c", code, *map(str, args)], cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)


def done(p):
    out, err = p.communicate(timeout=90)
    assert p.returncode == 0, err
    return out.strip()


def old_row(at):
    return json.dumps({"day": "x", "at": at.isoformat(), "model": "m", "ok": True}) + "\n"


# ------------------------------------------------------------ the three cases asked for

def test_pacific_midnight_starts_a_new_count_in_the_same_process(path):
    clock = Clock(dt.datetime(2026, 12, 20, 7, 59, 59, tzinfo=UTC))  # 23:59:59 Pacific, Dec 19
    led = CallLedger(path, clock)
    led.reserve(2), led.reserve(2)
    with pytest.raises(DailyCapReached):
        led.reserve(2)
    clock.at += dt.timedelta(seconds=1)  # 00:00:00 Pacific, Dec 20
    assert led.count() == 0
    led.reserve(2)
    assert led.count() == 1


def test_utc_midnight_does_not_reset_the_count(path):
    clock = Clock(dt.datetime(2026, 12, 19, 23, 59, tzinfo=UTC))
    led = CallLedger(path, clock)
    led.reserve(5)
    clock.at += dt.timedelta(minutes=2)
    assert led.count() == 1


@pytest.mark.parametrize("midnight_utc", [dt.datetime(2026, 7, 2, 7, tzinfo=UTC), dt.datetime(2026, 12, 2, 8, tzinfo=UTC)])
def test_midnight_follows_daylight_saving(path, midnight_utc):
    clock = Clock(midnight_utc - dt.timedelta(seconds=1))
    led = CallLedger(path, clock)
    led.reserve(5)
    clock.at = midnight_utc
    assert led.count() == 0


def test_restart_keeps_the_count(path):
    led = CallLedger(path, Clock())
    for _ in range(3):
        led.finish(led.reserve(3), ok=True)
    again = CallLedger(path, Clock())  # what a new process builds
    assert again.count() == 3
    with pytest.raises(DailyCapReached):
        again.reserve(3)


def test_a_request_killed_before_its_result_still_counts(path):
    code = ("import sys,os,datetime as dt;from agent.ledger import CallLedger;"
            f"CallLedger(sys.argv[1], lambda: dt.datetime.fromisoformat('{NOON.isoformat()}')).reserve(9); os._exit(0)")
    done(spawn(code, path))
    assert CallLedger(path, Clock()).count() == 1


def test_rows_added_by_another_process_are_seen(path):
    led = CallLedger(path, Clock())
    led.reserve(9)
    assert led.count() == 1
    code = ("import sys,datetime as dt;from agent.ledger import CallLedger;"
            f"l=CallLedger(sys.argv[1], lambda: dt.datetime.fromisoformat('{NOON.isoformat()}'));"
            "[l.finish(l.reserve(9), ok=True) for _ in range(4)]; print(l.count())")
    assert done(spawn(code, path)) == "5"
    assert led.count() == 5


# ------------------------------------------------------------ the cap

RACE = """
import datetime as dt, sys, time
from pathlib import Path
from types import SimpleNamespace as NS
from agent.llm import LLM, DailyCapReached
folder, me, cap = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
sent = 0
def fake(**kw):
    global sent
    sent += 1
    return NS(text="hi", usage_metadata=NS(prompt_token_count=1, candidates_token_count=1, thoughts_token_count=0))
cfg = {"models": {"main": "m"}, "llm_daily_call_cap": cap, "llm_rate_limit_rpm": 0}
at = dt.datetime(2026, 12, 19, 20, 0, tzinfo=dt.timezone.utc)
llm = LLM(cfg, client=NS(models=NS(generate_content=fake)), cache_dir=folder / me, ledger_path=folder / "calls.jsonl", now=lambda: at)
llm._config("m", False, False)
(folder / f"ready-{me}").touch()
while not (folder / "go").exists():
    time.sleep(0.005)
for i in range(cap):
    try:
        llm.generate(f"{me}-{i}")
    except DailyCapReached:
        break
print(sent)
"""


def test_processes_racing_never_send_more_than_the_cap(tmp_path):
    cap, names = 40, "abcd"
    procs = [spawn(RACE, tmp_path, n, cap) for n in names]
    end = time.monotonic() + 60
    while not all((tmp_path / f"ready-{n}").exists() for n in names) and time.monotonic() < end:
        time.sleep(0.01)
    (tmp_path / "go").touch()
    sent = [int(done(p)) for p in procs]
    assert sum(sent) == cap  # the whole cap is usable, and not one request more
    assert CallLedger(tmp_path / "calls.jsonl", Clock()).count() == cap


def test_threads_sharing_one_ledger_never_pass_the_cap(path):
    led, got = CallLedger(path, Clock()), []

    def work():
        while True:
            try:
                got.append(led.reserve(30))
            except DailyCapReached:
                return
    ts = [threading.Thread(target=work) for _ in range(6)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert len(got) == len(set(got)) == 30


def test_no_lock_means_no_request(path):
    held, waiting = CallLedger(path, Clock()), CallLedger(path, Clock(), lock_wait_s=0.1)
    with held._locked():
        with pytest.raises(LedgerBusy):
            waiting.reserve(9)
    assert waiting.count() == 0
    waiting.reserve(9)  # free again
    assert waiting.count() == 1


def test_a_killed_process_does_not_keep_the_lock(path):
    code = ("import sys,time,datetime as dt;from agent.ledger import CallLedger;"
            "l=CallLedger(sys.argv[1], lambda: dt.datetime.now(dt.timezone.utc));c=l._locked();c.__enter__();print('held',flush=True);time.sleep(60)")
    p = spawn(code, path)
    assert p.stdout.readline().strip() == "held"
    with pytest.raises(LedgerBusy):
        CallLedger(path, Clock(), lock_wait_s=0.1).reserve(9)
    p.kill()
    p.communicate()
    CallLedger(path, Clock(), lock_wait_s=10).reserve(9)


# ------------------------------------------------------------ reading only what is new, and odd files

def test_only_new_bytes_are_read(path, monkeypatch):
    path.parent.mkdir()
    path.write_text(old_row(NOON) * 2000, encoding="utf-8")
    led, sizes = CallLedger(path, Clock()), []
    real = CallLedger._read
    monkeypatch.setattr(CallLedger, "_read", lambda self, f, start: sizes.append(len(b := real(self, f, start))) or b)
    assert led.count() == 2000 and sizes == [path.stat().st_size]
    led.count()
    led.finish(led.reserve(9999), ok=True)
    assert led.count() == 2001
    assert max(sizes[1:]) < 300


def test_old_and_new_rows_count_together(path):
    path.parent.mkdir()
    path.write_bytes((old_row(NOON) + old_row(NOON - dt.timedelta(days=1)) + "\n").replace("\n", "\r\n").encode())
    led = CallLedger(path, Clock())
    led.finish(led.reserve(9), ok=True)
    assert led.count() == 2


def test_half_written_and_unreadable_lines_count_and_do_not_swallow_the_next_row(path):
    path.parent.mkdir()
    path.write_text(old_row(NOON) + '{"at": "2026-12-', encoding="utf-8")
    led = CallLedger(path, Clock())
    assert led.count() == 2
    led.reserve(9)
    assert led.count() == 3 == CallLedger(path, Clock()).count()
    with open(path, "ab") as f:
        f.write(b"\xff\xfe not json\n")
    assert led.count() == 4


def test_a_line_finished_later_is_counted_once(path):
    path.parent.mkdir()
    row = old_row(NOON)
    path.write_text(row[:20], encoding="utf-8")
    led = CallLedger(path, Clock())
    assert led.count() == 1
    with open(path, "a", encoding="utf-8") as f:
        f.write(row[20:])
    assert led.count() == 1


def test_a_shortened_or_replaced_file_never_lowers_todays_count(path):
    led = CallLedger(path, Clock())
    for _ in range(3):
        led.reserve(9)
    path.write_text(old_row(NOON), encoding="utf-8")
    assert led.count() == 3
    path.write_text(old_row(NOON) * 7, encoding="utf-8")  # longer than before, other content
    assert led.count() == 7


def test_missing_key_is_not_counted(path, tmp_path, monkeypatch):
    from agent import llm as L
    monkeypatch.setattr(L, "load_env", lambda: None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    llm = L.LLM({"models": {"main": "m"}, "llm_daily_call_cap": 5}, cache_dir=tmp_path / "c", ledger_path=path)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        llm.generate("p")
    assert llm.calls_today() == 0
