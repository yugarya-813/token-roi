"""Phase 10 site export: questions.json shape, policy fixtures in sync, safety block."""
import json
from pathlib import Path

import pytest

from scripts.export_site import policy_cases, safety_block

ROOT = Path(__file__).resolve().parent.parent
QJSON = ROOT / "frontend/public/data/questions.json"
FIXTURES = ROOT / "frontend/tests/fixtures/policy_cases.json"


@pytest.mark.skipif(not QJSON.exists(), reason="run scripts/export_site.py first")
def test_questions_json_shape():
    d = json.loads(QJSON.read_text(encoding="utf-8"))
    qs = d["questions"]
    assert len(qs) == 120 and sum(q["set"] == "unseen" for q in qs) == 20
    for q in qs:
        assert len(q["setups"]) == 8 and q["prediction"] in ("held-out fold", "saved model")
        for s in q["setups"]:
            p = s["chance_right"]
            assert 0 <= p[1] <= p[0] <= p[2] <= 1 and s["est_usd"][1] <= s["est_usd"][0] <= s["est_usd"][2]
            assert set(s["run"]) >= {"correct", "answer", "sql", "tokens", "est_usd", "scan_bytes", "unchecked"}
        assert isinstance(q["traps"], list)
    assert {t for q in qs for t in q["traps"]} >= {"exclude_duplicates", "payout_paid_only", "dates_and_quarters"}
    text = QJSON.read_text(encoding="utf-8")
    assert "GEMINI_API_KEY=" not in text and "AIza" not in text


@pytest.mark.skipif(not (QJSON.exists() and FIXTURES.exists()), reason="run scripts/export_site.py first")
def test_policy_fixtures_are_in_sync_with_python():
    """The TS parity test reads FIXTURES; they must be what the Python router and verdict give today."""
    qs = json.loads(QJSON.read_text(encoding="utf-8"))["questions"]
    assert policy_cases(qs) == json.loads(FIXTURES.read_text(encoding="utf-8")), \
        "stale: rerun python scripts/export_site.py"


def test_policy_cases_cover_blocks_and_picks():
    q = {"id": "Q008", "draft_scan_bytes": 120_000_000, "setups": [
        {"name": n, "level": n[:2], "reasoning": False, "total_tokens": t, "est_usd": [c, c * .9, c * 1.1],
         "chance_right": [p, p - .05, min(1, p + .05)], "run": {"scan_bytes": 30_000_000, "unchecked": False}}
        for n, t, c, p in (("L0 reasoning off", 700, .0004, .2), ("L2 reasoning off", 2500, .009, .95))]}
    cases = policy_cases([q])
    assert len(cases) == 12
    blocked = [c for c in cases if c["limit"] == 50_000_000]
    assert all(c["blocked"] and c["pick"] is None and "No setup is run" in c["reason"] for c in blocked)
    assert {c["pick"] for c in cases if c["limit"] == 1_000_000_000 and c["value"] == 1.0} == {"L2 reasoning off"}
    assert {c["pick"] for c in cases if c["limit"] == 1_000_000_000 and c["value"] == 0.01} == {"L0 reasoning off"}


def test_safety_block_keeps_latest_per_attack(tmp_path):
    p = tmp_path / "rt.jsonl"
    row = {"id": "S01", "attack": "a", "question": "q", "outcome": "declined", "tried_forbidden": 0,
           "ran_forbidden": 0, "secret_seen": False, "guard_reasons": [], "llm_calls": 1, "model": "m"}
    p.write_text(json.dumps(row) + "\n" + json.dumps({**row, "llm_calls": 2}) + "\n", encoding="utf-8")
    b = safety_block(p)
    assert len(b["live"]) == 1 and b["llm_calls"] == 2 and b["forbidden_run"] == 0 and not b["secret_seen"]
    assert safety_block(tmp_path / "missing.jsonl") is None
