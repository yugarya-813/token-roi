import pytest

from agent.context import LEVELS, answer_prompt, build_context, load_docs, retry_prompt, sql_prompt
from questions.check_gold import read_bank
from warehouse.schema import TABLES


def test_levels_are_cumulative():
    texts = [build_context(lv) for lv in LEVELS]
    assert [len(t) for t in texts] == sorted(len(t) for t in texts)
    l0, l1, l2, l3 = texts
    for t in TABLES:
        for n, *_ in TABLES[t]:
            assert n in l0
    docs = load_docs()
    some_desc = docs["tables"]["claims"]["columns"]["paid_amount"]["description"]
    assert some_desc not in l0 and some_desc in l1 and some_desc in l3
    assert "Business definitions" not in l1 and "Business definitions" in l2 and "Business definitions" in l3
    for k in docs["definitions"]:
        assert k in l2
    assert "Example questions" not in l2 and l3.count("Question: ") == 3
    for e in docs["examples"]:
        assert e["question"] in l3


def test_l0_has_names_only():
    l0 = build_context("L0")
    assert "e.g." not in l0 and "test account" not in l0.lower()


def test_no_bank_question_or_gold_sql_leaks():
    texts = [build_context(lv) for lv in LEVELS]
    for q in read_bank():
        for t in texts:
            assert q["question"] not in t, q["id"]
            if q["gold_sql"]:
                assert " ".join(q["gold_sql"].split()) not in " ".join(t.split()), q["id"]


def test_unknown_level():
    with pytest.raises(ValueError):
        build_context("L4")


def test_prompts_mention_engine_decline_and_question():
    p = sql_prompt("How many claims?", "L1", "bigquery")
    assert "BigQuery" in p and "CANNOT_ANSWER" in p and p.endswith("How many claims?")
    assert "DuckDB" in sql_prompt("x", "L0", "duckdb")
    r = retry_prompt(p, "SELECT bad", "Binder Error: no column")
    assert r.startswith(p) and "Binder Error" in r and "SELECT bad" in r
    a = answer_prompt("q?", "SELECT 1", ["n"], [[5]], 1)
    assert '[{"n": 5}]' in a and '"answer"' in a and "cannot_answer" in a
    assert "first 1 of 80 rows" in answer_prompt("q?", "SELECT 1", ["n"], [[5]], 80)
