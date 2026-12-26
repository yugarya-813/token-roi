import json
from pathlib import Path

import pytest

from agent.llm import LLMResult
from agent.run import DuckDBEngine
from common.config import load_config
from meter.log import RunLog
from scripts.export_dashboard import export
from scripts.run_grid import run_grid
from warehouse.load import load_duckdb

CFG = load_config()
ROOT = Path(__file__).resolve().parent.parent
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
    # question wall: one character per setup, and the columns add up to by_config
    wall = s["wall"]
    assert wall["setups"][0] == "L0-off" and [q["right"] for q in wall["questions"]] == ["00001111"] * 2
    for i, c in enumerate(s["by_config"]):
        assert sum(q["right"][i] == "1" for q in wall["questions"]) == c["right"]
    # 2 questions can't show a real gain (McNemar), so the best value stays at the cheapest setup
    assert s["budget"]["best"] == "L0-off" and len(s["budget"]["setups"]) == 8


def test_committed_wall_and_budget_match_the_results():
    """The exported file the site serves: the headline claims in docs/results.md hold in the new blocks."""
    s = json.loads((ROOT / "frontend/public/data/summary.json").read_text(encoding="utf-8"))
    md = (ROOT / "docs/results.md").read_text(encoding="utf-8")
    wall, cols = s["wall"], s["wall"]["setups"]
    assert len(wall["questions"]) == 100
    for slug, c in zip(cols, s["by_config"]):
        assert slug == f"{c['level']}-{'on' if c['reasoning'] else 'off'}"
        assert sum(q["right"][cols.index(slug)] == "1" for q in wall["questions"]) == c["right"]
    a, b = cols.index("L1-off"), cols.index("L2-off")
    assert sum(q["right"][a] == "0" and q["right"][b] == "1" for q in wall["questions"]) == 61
    assert sum(q["right"][a] == "1" and q["right"][b] == "0" for q in wall["questions"]) == 0
    by = {x["setup"]: x for x in s["budget"]["setups"]}
    assert s["budget"]["best"] == "L2-off" and by["L1-off"]["best_fixes"] == 61 and by["L1-off"]["real"]
    assert not by["L3-on"]["real"]
    for slug, usd, right in (("L2-off", "$129.38", "~97,000 (91,548-98,975)"), ("L3-on", "$527.55", "~94,000 (87,523-97,221)")):
        x = by[slug]
        assert f"${x['est_usd'] * 100_000:.2f}" == usd and usd in md
        assert f"~{x['right'] * 1000:,} ({round(x['lo'] * 1e5):,}-{round(x['hi'] * 1e5):,})" == right and right in md
