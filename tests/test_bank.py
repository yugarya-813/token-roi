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
    assert len(ids) == len(set(ids)) == 20


def test_mix():
    assert Counter(q["difficulty"] for q in BANK) == {"easy": 6, "medium": 8, "hard": 4, "vague": 2}
    assert all(q["answer_type"] in ANSWER_TYPES for q in BANK)
    assert all(q["expected_level"] in ("L0", "L1", "L2", "L3") for q in BANK)
    cannot = [q for q in BANK if q["answer_type"] == "cannot_answer"]
    assert len(cannot) == 2 and all(q["difficulty"] == "vague" and not q["gold_sql"] for q in cannot)


def test_expected_level_follows_traps():
    l2_only = {"active_policy", "csat_optional"}  # knowable from L1 column descriptions
    for q in BANK:
        traps = {t for t in q["traps"].split(";") if t}
        if traps - l2_only:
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


@pytest.mark.skipif(not FULL_DB.exists(), reason="full local warehouse not built")
def test_stored_gold_answers_match_full_warehouse():
    with duckdb.connect(str(FULL_DB), read_only=True) as c:
        for q in ANSWERABLE:
            got = extract(c.execute(q["gold_sql"]).fetchall(), q["answer_type"])
            gold = parse_gold(q["gold_answer"], q["answer_type"])
            assert grade(got, gold, q["answer_type"], CFG["grading"]["rel_tol"]), q["id"]
