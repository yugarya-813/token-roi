from collections import Counter

import duckdb
import pytest

from common.config import load_config, resolve
from questions.check_gold import extract, read_bank
from questions.grade import ANSWER_TYPES, grade, parse_gold
from warehouse.bq import assert_read_only

BANK = read_bank()
CFG = load_config()
FULL_DB = resolve(CFG["warehouse"]["duckdb_path"])
COLUMNS = ["id", "question", "difficulty", "answer_type", "expected_level", "traps",
           "gold_sql", "naive_sql", "gold_answer"]
ANSWERABLE = [q for q in BANK if q["answer_type"] != "cannot_answer"]


def test_columns_and_ids():
    assert list(BANK[0]) == COLUMNS
    ids = [q["id"] for q in BANK]
    assert len(ids) == len(set(ids)) == 100


def test_mix():
    assert Counter(q["difficulty"] for q in BANK) == {"easy": 30, "medium": 40, "hard": 20, "vague": 10}
    assert all(q["answer_type"] in ANSWER_TYPES for q in BANK)
    assert all(q["expected_level"] in ("L0", "L1", "L2", "L3") for q in BANK)
    cannot = [q for q in BANK if q["answer_type"] == "cannot_answer"]
    assert len(cannot) == 10 and all(q["difficulty"] == "vague" and not q["gold_sql"] for q in cannot)


def test_expected_level_follows_traps():
    # traps an L1 column description already explains; the rest need L2 definitions
    l1_ok = {"active_policy", "csat_optional", "member_vs_risk_state"}
    for q in BANK:
        traps = {t for t in q["traps"].split(";") if t}
        if traps - l1_ok:
            assert q["expected_level"] in ("L2", "L3"), q["id"]
        if not traps:
            assert q["expected_level"] in ("L0", "L1"), q["id"]


def test_gold_sql_read_only():
    for q in ANSWERABLE:
        assert_read_only(q["gold_sql"])
        if q["naive_sql"]:
            assert_read_only(q["naive_sql"])


def test_gold_sql_runs_on_small_data(con):
    for q in ANSWERABLE:
        extract(con.execute(q["gold_sql"]).fetchall(), q["answer_type"]) if q["answer_type"] == "list" \
            else con.execute(q["gold_sql"]).fetchall()


def test_half_are_count_or_sum_where_a_trap_changes_the_answer():
    """Uses the stored gold answers and runs naive SQL on the full warehouse when present."""
    if not FULL_DB.exists():
        pytest.skip("full local warehouse not built")
    changed = 0
    with duckdb.connect(str(FULL_DB), read_only=True) as c:
        for q in ANSWERABLE:
            if q["answer_type"] in ("count", "sum") and q["traps"] and q["naive_sql"]:
                gold = parse_gold(q["gold_answer"], q["answer_type"])
                naive = extract(c.execute(q["naive_sql"]).fetchall(), q["answer_type"])
                changed += not grade(naive, gold, q["answer_type"], CFG["grading"]["rel_tol"])
    assert changed >= len(BANK) // 2


def test_no_near_duplicate_questions():
    from test_schema_docs import _norm_sql, _words
    for i, a in enumerate(BANK):
        for b in BANK[i + 1:]:
            wa, wb = _words(a["question"]), _words(b["question"])
            assert len(wa & wb) / len(wa | wb) < 0.8, (a["id"], b["id"])
            if a["gold_sql"]:
                assert _norm_sql(a["gold_sql"]) != _norm_sql(b["gold_sql"]), (a["id"], b["id"])


def test_traps_change_the_answer_where_tagged():
    """A trap tag on an answerable question means ignoring the traps gives a wrong answer."""
    if not FULL_DB.exists():
        pytest.skip("full local warehouse not built")
    with duckdb.connect(str(FULL_DB), read_only=True) as c:
        for q in ANSWERABLE:
            if q["traps"]:
                assert q["naive_sql"], q["id"]
                gold = parse_gold(q["gold_answer"], q["answer_type"])
                naive = extract(c.execute(q["naive_sql"]).fetchall(), q["answer_type"])
                assert not grade(naive, gold, q["answer_type"], CFG["grading"]["rel_tol"]), q["id"]


@pytest.mark.skipif(not FULL_DB.exists(), reason="full local warehouse not built")
def test_stored_gold_answers_match_full_warehouse():
    with duckdb.connect(str(FULL_DB), read_only=True) as c:
        for q in ANSWERABLE:
            got = extract(c.execute(q["gold_sql"]).fetchall(), q["answer_type"])
            gold = parse_gold(q["gold_answer"], q["answer_type"])
            assert grade(got, gold, q["answer_type"], CFG["grading"]["rel_tol"]), q["id"]
