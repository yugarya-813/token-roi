import datetime as dt

import duckdb
import pytest

from agent.llm import LLMResult
from agent.run import AnswerParseError, DuckDBEngine, parse_answer_reply, parse_sql_reply, run_question
from common.config import load_config
from meter.log import NAMES
from warehouse.load import load_duckdb

CFG = load_config()


class FakeLLM:
    """Scripted replies, in order. Records prompts."""
    def __init__(self, replies):
        self.replies, self.prompts = list(replies), []

    def resolve_model(self, m):
        return "gemini-3.5-flash-lite"

    def generate(self, prompt, model=None, reasoning=False, json_mode=False):
        self.prompts.append((prompt, json_mode))
        return LLMResult(self.replies.pop(0), "gemini-3.5-flash-lite", 1000, 50, 0, 200)


@pytest.fixture(scope="module")
def engine(small_data, tmp_path_factory):
    out, _ = small_data
    db = tmp_path_factory.mktemp("w") / "w.duckdb"
    load_duckdb(out, db)
    return DuckDBEngine(db)


def _gold(engine, sql):
    return engine.run(sql)["rows"][0][0]


def _q(engine, answer_type="count", sql="SELECT COUNT(*) FROM claims WHERE claim_month = 202503"):
    gold = "" if answer_type == "cannot_answer" else str(_gold(engine, sql))
    return {"id": "QX", "question": "How many claims in March 2025?", "difficulty": "easy",
            "answer_type": answer_type, "gold_answer": gold}


def test_correct_run_logs_all_columns(engine):
    q = _q(engine)
    llm = FakeLLM(["```sql\nSELECT COUNT(*) FROM claims WHERE claim_month = 202503\n```",
                   f'{{"answer": {q["gold_answer"]}}}'])
    row = run_question(q, "L0", llm=llm, engine=engine, cfg=CFG, today=dt.date(2026, 12, 18))
    assert set(row) == set(NAMES)
    assert row["correct"] and row["error"] is None and row["llm_calls"] == 2 and row["sql_retries"] == 0
    assert (row["input_tokens"], row["output_tokens"]) == (2000, 100)
    assert row["est_cost_usd"] == pytest.approx((2000 * 0.30 + 100 * 2.50) / 1e6)
    assert row["bytes_billed"] == 0 and row["target"] == "duckdb"
    assert llm.prompts[1][1] is True  # final answer uses JSON mode


def test_sql_error_then_fix(engine):
    q = _q(engine)
    llm = FakeLLM(["```sql\nSELECT COUNT(*) FROM claims WHERE no_such_col = 1\n```",
                   "```sql\nSELECT COUNT(*) FROM claims WHERE claim_month = 202503\n```",
                   f'{{"answer": "{int(q["gold_answer"]):,}"}}'])
    row = run_question(q, "L1", llm=llm, engine=engine, cfg=CFG)
    assert row["correct"] and row["sql_retries"] == 1 and row["llm_calls"] == 3
    assert "no_such_col" in llm.prompts[1][0]  # error text went back to the model


def test_retries_run_out(engine):
    bad = "```sql\nSELECT nope FROM claims\n```"
    llm = FakeLLM([bad, bad, bad])
    row = run_question(_q(engine), "L0", llm=llm, engine=engine, cfg=CFG)
    assert not row["correct"] and row["sql_retries"] == 2 and row["llm_calls"] == 3
    assert row["error"].startswith("QueryError") and row["answer"] == "null"


def test_guard_rejection_is_retried(engine):
    q = _q(engine)
    llm = FakeLLM(["```sql\nDELETE FROM claims\n```",
                   "```sql\nSELECT COUNT(*) FROM claims WHERE claim_month = 202503\n```",
                   f'{{"answer": {q["gold_answer"]}}}'])
    row = run_question(q, "L0", llm=llm, engine=engine, cfg=CFG)
    assert row["correct"] and row["sql_retries"] == 1 and "only SELECT" in llm.prompts[1][0]


def test_cannot_answer_decline(engine):
    q = _q(engine, "cannot_answer")
    llm = FakeLLM(["CANNOT_ANSWER: there is no marketing data"])
    row = run_question(q, "L2", llm=llm, engine=engine, cfg=CFG)
    assert row["correct"] and row["llm_calls"] == 1 and row["sql"] is None
    assert row["answer"] == '"cannot_answer"'


def test_answering_a_cannot_answer_question_is_wrong(engine):
    q = _q(engine, "cannot_answer")
    llm = FakeLLM(["```sql\nSELECT COUNT(*) FROM claims WHERE claim_month = 202612\n```", '{"answer": 0}'])
    assert not run_question(q, "L0", llm=llm, engine=engine, cfg=CFG)["correct"]


def test_list_answer(engine):
    sql = "SELECT reason FROM service_calls GROUP BY reason ORDER BY COUNT(*) DESC LIMIT 2"
    top = [r[0] for r in engine.run(sql)["rows"]]
    q = {"id": "QL", "question": "Top 2 reasons?", "difficulty": "easy", "answer_type": "list",
         "gold_answer": __import__("json").dumps(top)}
    llm = FakeLLM([f"```sql\n{sql}\n```", f'{{"answer": ["{top[0]}", "{top[1]}"]}}'])
    assert run_question(q, "L0", llm=llm, engine=engine, cfg=CFG)["correct"]


@pytest.mark.parametrize("text,sql,declined", [
    ("```sql\nSELECT 1\n```", "SELECT 1", False),
    ("```SELECT 2```", "SELECT 2", False),
    ("SELECT 3 FROM claims", "SELECT 3 FROM claims", False),
    ("CANNOT_ANSWER: no data", None, True),
    ("**CANNOT_ANSWER**: no data", None, True),
])
def test_parse_sql_reply(text, sql, declined):
    assert parse_sql_reply(text) == (sql, declined)


@pytest.mark.parametrize("text,value", [
    ('{"answer": 145647}', 145647), ('{"answer": "145,647"}', 145647), ('{"answer": "$1,234.50"}', 1234.5),
    ('{"answer": ["CA", "TX"]}', ["CA", "TX"]), ('{"answer": "cannot_answer"}', "cannot_answer"),
    ('```json\n{"answer": 3.5}\n```', 3.5), ('{"answer": null}', None),
])
def test_parse_answer_reply(text, value):
    assert parse_answer_reply(text) == value


@pytest.mark.parametrize("text", ["no json here", '{"result": 5}', "[1, 2]"])
def test_unreadable_answer_raises(text):
    with pytest.raises(AnswerParseError):
        parse_answer_reply(text)


def test_null_answer_logged_as_no_answer(engine):
    q = _q(engine)
    llm = FakeLLM(["```sql\nSELECT SUM(paid_amount) FROM claims WHERE product = 'Auto'\n```", '{"answer": null}'])
    row = run_question(q, "L0", llm=llm, engine=engine, cfg=CFG)
    assert not row["correct"] and row["error"] == "model gave no answer (null)"


def test_engine_is_read_only(engine):
    with pytest.raises(Exception):
        engine.con.execute("DELETE FROM claims")
