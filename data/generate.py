"""Generate the fake insurance warehouse as parquet files.

All data is synthetic. Same seed + scale -> identical files.

    python data/generate.py                 # scale from config.yaml (1.0 = about 1 GB)
    python data/generate.py --scale 0.01    # small, fast

Writes data/out/<table>.parquet and data/out/manifest.json.

Built-in traps (so richer context levels can matter):
- members.is_test_account: test accounts that real reports should exclude
- claims.is_duplicate: duplicate data-entry rows of real claims
- claims.paid_amount is 0 unless status = 'paid' ("payout" = paid claims only)
- payments.is_reversed: reversed payments, each replaced by a later re-issue
- policies.state / claims.state is the risk state; ~5% differ from members.state
Duplicates and test accounts mostly move counts and sums, barely averages.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.config import load_config, resolve  # noqa: E402
from warehouse.schema import TABLES, arrow_schema  # noqa: E402

ROW_GROUP = 1_000_000

STATES = ["AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA",
          "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
          "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT",
          "VA", "WA", "WV", "WI", "WY"]
BIG_STATES = {"TX": 0.12, "CA": 0.12, "FL": 0.09, "NY": 0.06, "PA": 0.04, "IL": 0.04,
              "OH": 0.035, "GA": 0.035, "NC": 0.03, "MI": 0.03}

FIRST = ["James", "Mary", "Robert", "Patricia", "John", "Jennifer", "Michael", "Linda", "David",
         "Elizabeth", "William", "Barbara", "Richard", "Susan", "Joseph", "Jessica", "Thomas", "Sarah",
         "Carlos", "Maria", "Daniel", "Karen", "Matthew", "Lisa", "Anthony", "Nancy", "Mark", "Sandra",
         "Wei", "Priya", "Luis", "Aisha", "Kevin", "Emily", "Jose", "Ashley", "Brian", "Kimberly",
         "Ahmed", "Mei"]
LAST = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis", "Rodriguez",
        "Martinez", "Hernandez", "Lopez", "Gonzalez", "Wilson", "Anderson", "Thomas", "Taylor",
        "Moore", "Jackson", "Martin", "Lee", "Perez", "Thompson", "White", "Harris", "Sanchez",
        "Clark", "Ramirez", "Lewis", "Robinson", "Walker", "Young", "Allen", "King", "Wright",
        "Scott", "Nguyen", "Patel", "Kim", "Chen"]

PRODUCTS = ["auto", "home", "renters", "life"]
PRODUCT_P = [0.45, 0.25, 0.15, 0.15]
CLAIM_RATE = np.array([1.5, 1.0, 0.5, 0.05])          # relative claim frequency per exposure-day
BASE_PREMIUM = np.array([1400.0, 1800.0, 220.0, 600.0])
CLAIM_LOGNORM = [(8.0, 0.9), (9.0, 1.0), (7.5, 0.8), (11.5, 0.3)]  # (mu, sigma) of claimed_amount
SEASON = np.array([
    [1.0, .95, .8, .7, .7, .75, .8, .8, .75, .8, .9, 1.0],   # auto: winter peak
    [.6, .6, .7, .85, 1.0, 1.0, .95, .9, .8, .7, .6, .6],    # home: spring/summer storms
    [.9] * 12,                                               # renters: flat
    [1.0] * 12,                                              # life: flat
])
CAUSES = ["collision", "glass", "theft", "hail", "liability", "water", "wind", "fire", "death"]
CAUSE_P = {  # per product, over CAUSES
    0: {"collision": .5, "glass": .15, "theft": .1, "hail": .1, "liability": .15},
    1: {"water": .35, "wind": .2, "hail": .15, "fire": .1, "theft": .2},
    2: {"theft": .5, "water": .3, "fire": .2},
    3: {"death": 1.0},
}
CLAIM_STATUS = ["paid", "denied", "closed_no_pay", "open", "reopened"]
STATUS_P_OLD = [.64, .15, .10, .05, .06]
STATUS_P_YOUNG = [.30, .08, .05, .55, .02]   # claims < 60 days old are mostly still open


def day(s: str) -> int:
    return int(np.datetime64(s, "D").astype(np.int64))


def month_of(days: np.ndarray) -> np.ndarray:
    return days.astype("datetime64[D]").astype("datetime64[M]").astype(np.int64) % 12


def yyyymm_of(days: np.ndarray) -> np.ndarray:
    m = days.astype("datetime64[D]").astype("datetime64[M]").astype(np.int64)  # months since 1970-01
    return (1970 + m // 12) * 100 + m % 12 + 1


def dict_col(codes: np.ndarray, vocab: list[str]) -> pa.Array:
    return pa.DictionaryArray.from_arrays(pa.array(codes.astype(np.int32)), pa.array(vocab))


def date_col(days: np.ndarray, mask: np.ndarray | None = None) -> pa.Array:
    return pa.array(days.astype(np.int32), type=pa.date32(), mask=mask)


def money(x: np.ndarray) -> np.ndarray:
    return np.round(x, 2)


def state_weights() -> np.ndarray:
    rest = (1.0 - sum(BIG_STATES.values())) / (len(STATES) - len(BIG_STATES))
    return np.array([BIG_STATES.get(s, rest) for s in STATES])


# ---------------------------------------------------------------- tables

def gen_members(rng, n, d0, d1):
    age = rng.integers(18, 91, n)
    birth = d1 - age * 365 - rng.integers(0, 365, n)
    state = rng.choice(len(STATES), n, p=state_weights())
    zip_prefix = 100 + state * 18 + rng.integers(0, 18, n)
    zips = np.char.zfill((zip_prefix * 100 + rng.integers(0, 100, n)).astype(str), 5)
    join = rng.integers(day("2010-01-01"), d1 - 30, n)
    segment = np.where(age >= 65, 2, np.where(rng.random(n) < 0.25, 1, 0))
    cols = {
        "member_id": np.arange(1, n + 1),
        "first_name": dict_col(rng.integers(0, len(FIRST), n), FIRST),
        "last_name": dict_col(rng.integers(0, len(LAST), n), LAST),
        "birth_date": date_col(birth),
        "gender": dict_col(rng.choice(3, n, p=[.51, .48, .01]), ["F", "M", "X"]),
        "state": dict_col(state, STATES),
        "zip": pa.array(zips),
        "join_date": date_col(join),
        "segment": dict_col(segment, ["standard", "preferred", "senior"]),
        "is_test_account": rng.random(n) < 0.005,
    }
    return cols, {"state": state, "join": join}


def gen_policies(rng, n, members, d0, d1):
    n_m = len(members["state"])
    m_idx = rng.integers(0, n_m, n)
    product = rng.choice(len(PRODUCTS), n, p=PRODUCT_P)
    state = members["state"][m_idx].copy()
    moved = rng.random(n) < 0.05
    state[moved] = rng.integers(0, len(STATES), moved.sum())
    start = np.maximum(members["join"][m_idx], rng.integers(day("2022-01-01"), d1 - 30, n))
    r = rng.random(n)
    cancelled, lapsed = r < 0.08, (r >= 0.08) & (r < 0.12)
    early_end = start + 30 + np.floor(rng.random(n) * (d1 - start - 30)).astype(np.int64)
    sched_end = start + 365 * rng.integers(1, 6, n)
    status = np.where(cancelled, 1, np.where(lapsed, 2, np.where(sched_end > d1, 0, 3)))
    end = np.where(cancelled | lapsed, early_end, sched_end)
    end_null = status == 0
    big = np.isin(state, [STATES.index(s) for s in ("FL", "TX", "CA")])
    premium = money(BASE_PREMIUM[product] * rng.lognormal(0, 0.3, n) * np.where(big, 1.2, 1.0))
    cols = {
        "policy_id": np.arange(1, n + 1),
        "member_id": m_idx + 1,
        "product": dict_col(product, PRODUCTS),
        "state": dict_col(state, STATES),
        "start_date": date_col(start),
        "end_date": date_col(end, mask=end_null),
        "status": dict_col(status, ["active", "cancelled", "lapsed", "expired"]),
        "annual_premium": premium,
    }
    eff_end = np.where(end_null, d1, np.minimum(end, d1))
    return cols, {"member_idx": m_idx, "product": product, "state": state,
                  "lo": np.maximum(start, d0), "hi": eff_end}


def gen_claims(rng, n_target, pol, d0, d1):
    n_dup = int(round(n_target * 0.01))
    n = n_target - n_dup
    lo, hi = pol["lo"], pol["hi"]
    exposure = np.clip(hi - lo + 1, 0, None)
    w = CLAIM_RATE[pol["product"]] * exposure
    p_idx = rng.choice(len(w), n, p=w / w.sum())
    product = pol["product"][p_idx]

    # claim date: uniform over the policy window, with seasonal rejection sampling
    span = hi[p_idx] - lo[p_idx] + 1
    cdate = lo[p_idx] + np.floor(rng.random(n) * span).astype(np.int64)
    pending = np.arange(n)
    for _ in range(20):  # only still-rejected dates are re-drawn and re-tested
        rej = rng.random(len(pending)) > SEASON[product[pending], month_of(cdate[pending])]
        pending = pending[rej]
        if len(pending) == 0:
            break
        cdate[pending] = lo[p_idx[pending]] + np.floor(rng.random(len(pending)) * span[pending]).astype(np.int64)

    cause = np.empty(n, dtype=np.int64)
    for pi, probs in CAUSE_P.items():
        m = product == pi
        names, p = list(probs), list(probs.values())
        cause[m] = np.array([CAUSES.index(c) for c in names])[rng.choice(len(names), m.sum(), p=p)]

    report = np.minimum(cdate + np.minimum(rng.geometric(0.15, n) - 1, 90), d1)
    mu = np.array([c[0] for c in CLAIM_LOGNORM])[product]
    sg = np.array([c[1] for c in CLAIM_LOGNORM])[product]
    claimed = money(np.maximum(rng.lognormal(mu, sg), 50.0))
    young = (d1 - cdate) < 60
    status = np.where(young, rng.choice(5, n, p=STATUS_P_YOUNG), rng.choice(5, n, p=STATUS_P_OLD))
    frac = np.where(product == 3, 1.0, rng.beta(8, 2, n))
    paid = np.where(status == 0, money(claimed * frac), 0.0)
    adjuster = rng.integers(1, 401, n)

    # duplicates: exact copies of real claims (new claim_id), flagged
    src = rng.choice(n, n_dup, replace=False)
    allx = np.concatenate([np.arange(n), src])
    is_dup = np.concatenate([np.zeros(n, bool), np.ones(n_dup, bool)])
    order = np.argsort(cdate[allx], kind="stable")
    allx, is_dup = allx[order], is_dup[order]

    pid = p_idx[allx]
    cols = {
        "claim_id": np.arange(1, n_target + 1),
        "policy_id": pid + 1,
        "member_id": pol["member_idx"][pid] + 1,
        "product": dict_col(product[allx], PRODUCTS),
        "state": dict_col(pol["state"][pid], STATES),
        "claim_date": date_col(cdate[allx]),
        "claim_month": yyyymm_of(cdate[allx]),
        "report_date": date_col(report[allx]),
        "cause": dict_col(cause[allx], CAUSES),
        "status": dict_col(status[allx], CLAIM_STATUS),
        "claimed_amount": claimed[allx],
        "paid_amount": paid[allx],
        "adjuster_id": adjuster[allx],
        "is_duplicate": is_dup,
    }
    orig = ~is_dup
    return cols, {"claim_id": cols["claim_id"][orig], "member_id": cols["member_id"][orig],
                  "paid": paid[allx][orig],
                  "claimed": claimed[allx][orig], "report": report[allx][orig]}


def gen_payments(rng, claims, d1):
    has = claims["paid"] > 0
    cid, paid, mid = claims["claim_id"][has], claims["paid"][has], claims["member_id"][has]
    claimed, report = claims["claimed"][has], claims["report"][has]
    n_c = len(cid)

    # indemnity: 1-3 installments summing exactly to paid_amount
    k = rng.choice([1, 2, 3], n_c, p=[.70, .25, .05])
    grp = np.repeat(np.arange(n_c), k)
    first = np.cumsum(k) - k
    seq = np.arange(len(grp)) - first[grp]
    r = rng.random(len(grp)) + 0.2
    amt = money(paid[grp] * r / np.bincount(grp, r)[grp])
    last = np.cumsum(k) - 1
    amt[last] = money(amt[last] + paid - np.bincount(grp, amt, minlength=n_c))
    ind_date = np.minimum(report[grp] + rng.integers(5, 60, len(grp)) + 15 * seq, d1)

    # expenses: 25% of paid claims, not part of paid_amount
    e = rng.random(n_c) < 0.25
    exp_amt = money(claimed[e] * rng.uniform(.02, .08, e.sum()) + 50)
    exp_date = np.minimum(report[e] + rng.integers(10, 90, e.sum()), d1)

    p_claim = np.concatenate([cid[grp], cid[e]])
    p_member = np.concatenate([mid[grp], mid[e]])
    p_date = np.concatenate([ind_date, exp_date])
    p_amt = np.concatenate([amt, exp_amt])
    p_type = np.concatenate([np.zeros(len(grp), np.int64), np.ones(e.sum(), np.int64)])

    # reversals: 2% of payments reversed, each re-issued a few days later
    rev = rng.random(len(p_claim)) < 0.02
    p_claim = np.concatenate([p_claim, p_claim[rev]])
    p_member = np.concatenate([p_member, p_member[rev]])
    p_amt = np.concatenate([p_amt, p_amt[rev]])
    p_type = np.concatenate([p_type, p_type[rev]])
    p_date = np.concatenate([p_date, np.minimum(p_date[rev] + rng.integers(1, 15, rev.sum()), d1)])
    is_rev = np.concatenate([rev, np.zeros(rev.sum(), bool)])

    order = np.lexsort((p_claim, p_date))
    return {
        "payment_id": np.arange(1, len(order) + 1),
        "claim_id": p_claim[order],
        "member_id": p_member[order],
        "payment_date": date_col(p_date[order]),
        "payment_month": yyyymm_of(p_date[order]),
        "amount": p_amt[order],
        "payment_type": dict_col(p_type[order], ["indemnity", "expense"]),
        "is_reversed": is_rev[order],
    }


def gen_service_calls(rng, n, n_members, d0, d1):
    days = rng.integers(d0, d1 + 1, n)
    secs = rng.integers(8 * 3600, 20 * 3600, n)
    ts_us = (days * 86400 + secs) * 1_000_000
    order = np.argsort(ts_us, kind="stable")
    resolved = rng.random(n) < 0.85
    csat = rng.choice([1, 2, 3, 4, 5], n, p=[.08, .10, .17, .30, .35])
    csat = np.where(resolved, csat, np.maximum(csat - 2, 1))
    no_csat = rng.random(n) >= 0.40
    return {
        "call_id": np.arange(1, n + 1),
        "member_id": rng.integers(1, n_members + 1, n)[order],
        "call_ts": pa.array(ts_us[order], type=pa.timestamp("us")),
        "channel": dict_col(rng.choice(3, n, p=[.6, .3, .1])[order], ["phone", "chat", "email"]),
        "reason": dict_col(rng.choice(6, n, p=[.25, .30, .15, .10, .08, .12])[order],
                           ["billing", "claim_status", "policy_change", "new_quote", "complaint", "other"]),
        "duration_sec": np.maximum(rng.lognormal(5.5, 0.6, n), 15).astype(np.int64)[order],
        "resolved": resolved[order],
        "csat": pa.array(csat[order], type=pa.int64(), mask=no_csat[order]),
    }


# ---------------------------------------------------------------- output

def write_table(name: str, cols: dict, out_dir: Path) -> dict:
    schema = arrow_schema(name)
    assert list(cols) == schema.names, f"{name}: columns {list(cols)} != schema {schema.names}"
    n = len(cols[schema.names[0]])
    path = out_dir / f"{name}.parquet"
    with pq.ParquetWriter(path, schema, compression="snappy") as w:
        for s in range(0, n, ROW_GROUP):
            arrays = []
            for f in schema:
                c = cols[f.name]
                c = c.slice(s, ROW_GROUP) if isinstance(c, pa.Array) else pa.array(c[s:s + ROW_GROUP])
                arrays.append(c.cast(f.type))
            w.write_table(pa.Table.from_arrays(arrays, schema=schema))
    return {"rows": n, "bytes": path.stat().st_size}


def generate(scale: float, seed: int, out_dir: Path, cfg: dict | None = None) -> dict:
    cfg = cfg or load_config()
    dc = cfg["data"]
    d0, d1 = day(dc["start_date"]), day(dc["end_date"])
    rows = {k: max(int(round(v * scale)), 10) for k, v in dc["base_rows"].items()}
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    manifest = {"seed": seed, "scale": scale, "start_date": dc["start_date"],
                "end_date": dc["end_date"], "tables": {}}

    def emit(name, cols):
        t = time.perf_counter()
        info = write_table(name, cols, out_dir)
        info["seconds"] = round(time.perf_counter() - t, 1)
        manifest["tables"][name] = info
        print(f"  {name:<14} {info['rows']:>10,} rows  {info['bytes'] / 1e6:8.1f} MB parquet", flush=True)

    m_cols, members = gen_members(rng, rows["members"], d0, d1)
    emit("members", m_cols)
    p_cols, pol = gen_policies(rng, rows["policies"], members, d0, d1)
    emit("policies", p_cols)
    c_cols, claims = gen_claims(rng, rows["claims"], pol, d0, d1)
    del pol
    emit("claims", c_cols)
    del c_cols
    emit("payments", gen_payments(rng, claims, d1))
    del claims
    emit("service_calls", gen_service_calls(rng, rows["service_calls"], rows["members"], d0, d1))

    assert set(manifest["tables"]) == set(TABLES)
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def main() -> None:
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scale", type=float, default=cfg["data"]["scale"])
    ap.add_argument("--seed", type=int, default=cfg["data"]["seed"])
    ap.add_argument("--out", default=cfg["data"]["out_dir"])
    a = ap.parse_args()
    out = resolve(a.out)
    print(f"Generating fake data: scale={a.scale} seed={a.seed} -> {out}")
    t = time.perf_counter()
    m = generate(a.scale, a.seed, out, cfg)
    total = sum(v["bytes"] for v in m["tables"].values())
    print(f"Done in {time.perf_counter() - t:.0f}s. Parquet total {total / 1e6:.1f} MB "
          f"(BigQuery stores uncompressed, so it will be larger).")


if __name__ == "__main__":
    main()
