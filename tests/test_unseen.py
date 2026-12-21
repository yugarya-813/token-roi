"""questions/unseen.csv: 20 new questions for the pre-flight new-question test. Same rules as the bank,
no overlap with it or with the L3 example questions."""
from collections import Counter

import duckdb
import pytest
import yaml

from common.config import load_config, resolve
from questions.check_gold import extract, read_bank
from questions.grade import ANSWER_TYPES, grade, parse_gold
from warehouse.bq import assert_read_only

UNSEEN = read_bank(resolve("questions/unseen.csv"))
BANK = read_bank()
CFG = load_config()
FULL_DB = resolve(CFG["warehouse"]["duckdb_path"])
ANSWERABLE = [q for q in UNSEEN if q["answer_type"] != "cannot_answer"]


def test_columns_ids_and_mix():
    assert list(UNSEEN[0]) == list(BANK[0])
    ids = [q["id"] for q in UNSEEN]
    assert len(ids) == len(set(ids)) == 20 and all(i.startswith("U") for i in ids)
    assert set(Counter(q["difficulty"] for q in UNSEEN)) == {"easy", "medium", "hard", "vague"}
    assert all(q["answer_type"] in ANSWER_TYPES for q in UNSEEN)
    counts_sums = sum(q["answer_type"] in ("count", "sum") for q in UNSEEN)
    assert counts_sums >= len(UNSEEN) // 2
    for q in UNSEEN:
        assert (q["answer_type"] == "cannot_answer") == (q["difficulty"] == "vague")
        assert bool(q["gold_answer"]) == (q["answer_type"] != "cannot_answer"), q["id"]


def test_expected_level_follows_traps():
    l1_ok = {"active_policy", "csat_optional", "member_vs_risk_state"}
    for q in UNSEEN:
        traps = {t for t in q["traps"].split(";") if t}
        if traps - l1_ok:
            assert q["expected_level"] in ("L2", "L3"), q["id"]
        if not traps:
            assert q["expected_level"] in ("L0", "L1"), q["id"]


def test_no_overlap_with_bank_or_examples():
    from test_schema_docs import _norm_sql, _words
    assert not {q["id"] for q in UNSEEN} & {q["id"] for q in BANK}
    docs = yaml.safe_load(resolve("warehouse/schema_docs.yaml").read_text(encoding="utf-8"))
    others = [(q["question"], q["gold_sql"]) for q in BANK] + [(e["question"], e.get("sql", "")) for e in docs["examples"]]
    for i, a in enumerate(UNSEEN):
        wa = _words(a["question"])
        for text, sql in others + [(b["question"], b["gold_sql"]) for b in UNSEEN[i + 1:]]:
            wb = _words(text)
            assert len(wa & wb) / len(wa | wb) < 0.8, (a["id"], text)
            if a["gold_sql"] and sql:
                assert _norm_sql(a["gold_sql"]) != _norm_sql(sql), (a["id"], text)


def test_gold_sql_read_only_and_runs_on_small_data(con):
    for q in ANSWERABLE:
        assert_read_only(q["gold_sql"])
        if q["naive_sql"]:
            assert_read_only(q["naive_sql"])
        con.execute(q["gold_sql"]).fetchall()


@pytest.mark.skipif(not FULL_DB.exists(), reason="full local warehouse not built")
def test_stored_gold_matches_and_traps_change_the_answer():
    with duckdb.connect(str(FULL_DB), read_only=True) as c:
        for q in ANSWERABLE:
            gold = parse_gold(q["gold_answer"], q["answer_type"])
            got = extract(c.execute(q["gold_sql"]).fetchall(), q["answer_type"])
            assert grade(got, gold, q["answer_type"], CFG["grading"]["rel_tol"]), q["id"]
            if q["traps"]:
                assert q["naive_sql"], q["id"]
                naive = extract(c.execute(q["naive_sql"]).fetchall(), q["answer_type"])
                assert not grade(naive, gold, q["answer_type"], CFG["grading"]["rel_tol"]), q["id"]
