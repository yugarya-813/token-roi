import json

import pytest

from agent.llm import LLMResult
from agent.run import DuckDBEngine
from common.config import load_config
from meter.log import RunLog
from scripts.export_dashboard import export
from scripts.run_grid import run_grid
from warehouse.load import load_duckdb

CFG = load_config()
SQL = "SELECT COUNT(*) FROM claims WHERE claim_month = 202503"


class LevelLLM:
    """Right at L2/L3, wrong at L0/L1."""
    daily_cap = 450

    def __init__(self, gold):
        self.gold, self.left = gold, 10_000

    def resolve_model(self, m):
        return CFG["models"]["main"]

    def calls_left_today(self):
        return self.left

    def generate(self, prompt, model=None, reasoning=False, json_mode=False):
        self.left -= 1
        if not json_mode:  # the SQL prompt carries the context level; the answer prompt does not
            self.rich = "## Business definitions" in prompt
        rich = self.rich
        ans = self.gold if rich else self.gold + 1
        text = f'{{"answer": {ans}}}' if json_mode else f"```sql\n{SQL}\n```"
        return LLMResult(text, CFG["models"]["main"], 400 if not rich else 3000, 20, 0, 50)


@pytest.fixture(scope="module")
def engine(small_data, tmp_path_factory):
    out, _ = small_data
    db = tmp_path_factory.mktemp("w") / "w.duckdb"
    load_duckdb(out, db)
    return DuckDBEngine(db)


def test_lock_means_db_never_opened(tmp_path):
    lock = tmp_path / "grid.lock"
    lock.write_text("{}")
    msgs = []
    missing_db = tmp_path / "nope.duckdb"  # opening it would create it
    assert export(missing_db, tmp_path / "s.json", lock, log=msgs.append) is False
    assert not missing_db.exists() and not (tmp_path / "s.json").exists()
    assert "grid is running" in msgs[0]


def test_export_shape(engine, tmp_path):
    gold = engine.run(SQL)["rows"][0][0]
    bank = [{"id": "Q008", "question": "Sample?", "difficulty": "medium", "answer_type": "count",
             "gold_answer": str(gold)},
            {"id": "Q009", "question": "Other?", "difficulty": "medium", "answer_type": "count",
             "gold_answer": str(gold)}]
    log = RunLog(tmp_path / "runs.duckdb")
    run_grid(bank=bank, cfg=CFG, llm=LevelLLM(gold), engine=engine, log=log, out=lambda m: None)
    out = tmp_path / "data" / "summary.json"
    unseen = [{"id": "U01", "question": "New?", "difficulty": "easy", "answer_type": "count", "gold_answer": str(gold)}]
    run_grid(bank=unseen, cfg=CFG, llm=LevelLLM(gold), engine=engine, log=log, out=lambda m: None)
    assert export(tmp_path / "runs.duckdb", out, tmp_path / "grid.lock", bank=bank, unseen=unseen, cfg=CFG,
                  log=lambda m: None)
    s = json.loads(out.read_text())
    u = s["unseen"]  # unseen runs are reported on their own and never mixed into the bank numbers
    assert u["runs_logged"] == 8 and u["runs_total"] == 8 and u["questions_total"] == 1
    assert {(c["level"], c["right"]) for c in u["by_config"]} == {("L0", 0), ("L1", 0), ("L2", 1), ("L3", 1)}
    assert s["runs_logged"] == 16 and s["runs_total"] == 16 and "estimates" in s["estimate_note"]
    assert len(s["by_config"]) == 8 and {c["level"] for c in s["by_config"]} == {"L0", "L1", "L2", "L3"}
    cfgs = {(c["level"], c["reasoning"]): c for c in s["sample"]["configs"]}
    assert len(cfgs) == 8 and cfgs[("L0", False)]["verdict"] is None
    for c in cfgs.values():
        assert c["chance_n"] == 2 and 0 <= c["chance_right"] <= 1
    rich = [c for k, c in cfgs.items() if c["chance_right"] == 1.0]
    poor = [c for k, c in cfgs.items() if c["chance_right"] == 0.0 and c["verdict"]]
    assert rich and all(c["verdict"]["color"] == "green" for c in rich)
    assert all(c["verdict"]["color"] == "red" for c in poor)
