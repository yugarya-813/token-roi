import datetime as dt
import re

import duckdb
import pytest
import yaml

from common.config import load_config, resolve
from questions.check_gold import read_bank
from warehouse.schema import TABLES

DOCS = yaml.safe_load(resolve("warehouse/schema_docs.yaml").read_text(encoding="utf-8"))
FULL_DB = resolve(load_config()["warehouse"]["duckdb_path"])
STOP = {"a", "an", "the", "of", "in", "on", "for", "by", "to", "and", "or", "what", "was", "were",
        "is", "are", "how", "many", "much", "did", "do", "which", "who", "with", "per"}


def test_every_column_documented_and_nothing_extra():
    assert set(DOCS["tables"]) == set(TABLES)
    for t, cols in TABLES.items():
        doc = DOCS["tables"][t]
        assert doc["description"].strip()
        assert list(doc["columns"]) == [n for n, *_ in cols], t
        for n, *_ in cols:
            c = doc["columns"][n]
            assert c["description"].strip(), (t, n)
            assert 2 <= len(c["samples"]) <= 3, (t, n)


def _check_type(kind, nullable, v):
    if v is None:
        return nullable
    return {
        "int": lambda: isinstance(v, int) and not isinstance(v, bool),
        "money": lambda: isinstance(v, (int, float)) and not isinstance(v, bool),
        "float": lambda: isinstance(v, (int, float)) and not isinstance(v, bool),
        "bool": lambda: isinstance(v, bool),
        "str": lambda: isinstance(v, str),
        "date": lambda: isinstance(v, str) and bool(dt.date.fromisoformat(v)),
        "ts": lambda: isinstance(v, str) and bool(dt.datetime.fromisoformat(v)),
    }[kind]()


def test_sample_types_match_schema():
    for t, cols in TABLES.items():
        for n, kind, nullable in cols:
            for v in DOCS["tables"][t]["columns"][n]["samples"]:
                assert _check_type(kind, nullable, v), (t, n, v)


@pytest.mark.skipif(not FULL_DB.exists(), reason="full local warehouse not built")
def test_samples_exist_in_real_data():
    with duckdb.connect(str(FULL_DB), read_only=True) as c:
        for t, cols in TABLES.items():
            for n, kind, _ in cols:
                for v in DOCS["tables"][t]["columns"][n]["samples"]:
                    if v is None:
                        hit = c.execute(f"SELECT COUNT(*) FROM {t} WHERE {n} IS NULL").fetchone()[0]
                    else:
                        cast = {"date": "DATE", "ts": "TIMESTAMP"}.get(kind)
                        expr = f"CAST(? AS {cast})" if cast else "?"
                        hit = c.execute(f"SELECT COUNT(*) FROM {t} WHERE {n} = {expr}", [v]).fetchone()[0]
                    assert hit > 0, (t, n, v)


def test_definitions_have_rules_and_cover_bank_traps():
    defs = DOCS["definitions"]
    for k, d in defs.items():
        assert d["rule"].strip(), k
    used = {t for q in read_bank() for t in q["traps"].split(";") if t}
    assert used <= set(defs), used - set(defs)
    for must in ("payout_paid_only", "exclude_test_accounts", "exclude_duplicates", "reversed_payments",
                 "member_vs_risk_state", "expense_vs_indemnity", "open_vs_reopened", "data_range"):
        assert must in defs


def test_exactly_three_examples_that_run(con):
    ex = DOCS["examples"]
    assert len(ex) == 3
    for e in ex:
        rows = con.execute(e["sql"]).fetchall()
        assert len(rows) == 1 and rows[0][0] is not None, e["question"]


def _words(s):
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP}


def _norm_sql(s):
    return " ".join(s.lower().split())


def test_examples_do_not_overlap_bank():
    bank = read_bank()
    for e in DOCS["examples"]:
        ew = _words(e["question"])
        for q in bank:
            qw = _words(q["question"])
            jaccard = len(ew & qw) / len(ew | qw)
            assert jaccard < 0.5, (e["question"], q["id"], round(jaccard, 2))
            assert _norm_sql(e["sql"]) != _norm_sql(q["gold_sql"]), q["id"]
