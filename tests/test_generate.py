import hashlib

import pyarrow.parquet as pq
import pytest

from common.config import load_config
from conftest import SCALE, one
from data.generate import generate
from warehouse.schema import TABLES, arrow_schema, month_range


def test_row_counts_match_config_and_manifest(small_data, con):
    _, manifest = small_data
    base = load_config()["data"]["base_rows"]
    for t, n in base.items():
        assert manifest["tables"][t]["rows"] == round(n * SCALE)
    for t in TABLES:
        assert one(con, f"SELECT count(*) FROM {t}") == manifest["tables"][t]["rows"]


def test_parquet_schema_matches_schema_module(small_data):
    out, _ = small_data
    for t in TABLES:
        assert pq.read_schema(out / f"{t}.parquet").remove_metadata() == arrow_schema(t)


@pytest.mark.parametrize("table,key", [(t, cols[0][0]) for t, cols in TABLES.items()])
def test_primary_keys_unique(con, table, key):
    assert one(con, f"SELECT count(*) - count(DISTINCT {key}) FROM {table}") == 0


@pytest.mark.parametrize("child,fk,parent,pk", [
    ("policies", "member_id", "members", "member_id"),
    ("claims", "policy_id", "policies", "policy_id"),
    ("claims", "member_id", "members", "member_id"),
    ("payments", "claim_id", "claims", "claim_id"),
    ("service_calls", "member_id", "members", "member_id"),
])
def test_foreign_keys(con, child, fk, parent, pk):
    assert one(con, f"SELECT count(*) FROM {child} c ANTI JOIN {parent} p ON c.{fk} = p.{pk}") == 0


def test_claim_member_and_product_match_policy(con):
    assert one(con, """SELECT count(*) FROM claims c JOIN policies p USING (policy_id)
                       WHERE c.member_id <> p.member_id OR c.product <> p.product OR c.state <> p.state""") == 0


def test_dates_in_range(con):
    assert one(con, "SELECT count(*) FROM claims WHERE claim_date NOT BETWEEN '2024-01-01' AND '2026-11-30'") == 0
    assert one(con, "SELECT count(*) FROM claims WHERE report_date < claim_date OR report_date > '2026-11-30'") == 0
    assert one(con, "SELECT count(*) FROM payments WHERE payment_date > '2026-11-30'") == 0
    assert one(con, "SELECT count(*) FROM service_calls WHERE call_ts < '2024-01-01' OR call_ts >= '2026-12-01'") == 0


def test_claim_month_matches_claim_date_and_partition_range(con):
    assert one(con, """SELECT count(*) FROM claims
                       WHERE claim_month <> year(claim_date) * 100 + month(claim_date)""") == 0
    lo, hi = month_range("2024-01-01", "2026-11-30")
    # every value inside the BigQuery range, so no row lands in __UNPARTITIONED__
    assert one(con, f"SELECT count(*) FROM claims WHERE claim_month < {lo} OR claim_month >= {hi}") == 0
    assert one(con, "SELECT count(DISTINCT claim_month) FROM claims") == 35


def test_payments_member_and_month(con):
    assert one(con, """SELECT count(*) FROM payments p JOIN claims c USING (claim_id)
                       WHERE p.member_id <> c.member_id""") == 0
    assert one(con, """SELECT count(*) FROM payments
                       WHERE payment_month <> year(payment_date) * 100 + month(payment_date)""") == 0
    lo, hi = month_range("2024-01-01", "2026-11-30")
    assert one(con, f"SELECT count(*) FROM payments WHERE payment_month < {lo} OR payment_month >= {hi}") == 0


def test_claims_inside_policy_window(con):
    assert one(con, """SELECT count(*) FROM claims c JOIN policies p USING (policy_id)
                       WHERE c.claim_date < p.start_date OR c.claim_date > coalesce(p.end_date, DATE '2026-11-30')""") == 0


def test_active_policies_have_no_end_date(con):
    assert one(con, "SELECT count(*) FROM policies WHERE (status = 'active') <> (end_date IS NULL)") == 0


def test_paid_amount_only_for_paid_claims(con):
    assert one(con, "SELECT count(*) FROM claims WHERE status <> 'paid' AND paid_amount <> 0") == 0
    assert one(con, "SELECT count(*) FROM claims WHERE status = 'paid' AND NOT (paid_amount > 0)") == 0
    assert one(con, "SELECT count(*) FROM claims WHERE paid_amount > claimed_amount + 0.005") == 0


def test_indemnity_payments_sum_to_paid_amount(con):
    bad = one(con, """
        SELECT count(*) FROM (
          SELECT c.claim_id, c.paid_amount, coalesce(sum(p.amount), 0) AS s
          FROM claims c LEFT JOIN payments p
            ON p.claim_id = c.claim_id AND p.payment_type = 'indemnity' AND NOT p.is_reversed
          WHERE NOT c.is_duplicate GROUP BY 1, 2)
        WHERE abs(paid_amount - s) > 0.011""")
    assert bad == 0


def test_no_payments_on_duplicates(con):
    assert one(con, "SELECT count(*) FROM payments JOIN claims USING (claim_id) WHERE is_duplicate") == 0


def test_duplicates_copy_a_real_claim(con):
    orphan = one(con, """
        SELECT count(*) FROM claims d WHERE d.is_duplicate AND NOT EXISTS (
          SELECT 1 FROM claims o WHERE NOT o.is_duplicate AND o.policy_id = d.policy_id
            AND o.claim_date = d.claim_date AND o.claimed_amount = d.claimed_amount
            AND o.status = d.status AND o.paid_amount = d.paid_amount)""")
    assert orphan == 0


def test_trap_rates(con):
    claims = one(con, "SELECT count(*) FROM claims")
    assert one(con, "SELECT count(*) FROM claims WHERE is_duplicate") == round(claims * 0.01)
    assert 0.002 < one(con, "SELECT avg(is_test_account::INT) FROM members") < 0.01
    assert 0.01 < one(con, "SELECT avg(is_reversed::INT) FROM payments") < 0.03
    moved = one(con, "SELECT avg((p.state <> m.state)::INT) FROM policies p JOIN members m USING (member_id)")
    assert 0.02 < moved < 0.08


def test_realistic_shape(con):
    top = [r[0] for r in con.execute(
        "SELECT state FROM claims GROUP BY 1 ORDER BY count(*) DESC LIMIT 3").fetchall()]
    assert set(top) == {"TX", "CA", "FL"}
    jan = one(con, "SELECT count(*) FROM claims WHERE product = 'auto' AND month(claim_date) = 1")
    apr = one(con, "SELECT count(*) FROM claims WHERE product = 'auto' AND month(claim_date) = 4")
    assert 1.2 < jan / apr < 1.7  # winter peak, intended ratio 1.0 / 0.7
    assert one(con, "SELECT avg(paid_amount) FROM claims WHERE status = 'paid' AND product = 'home'") > \
        one(con, "SELECT avg(paid_amount) FROM claims WHERE status = 'paid' AND product = 'renters'")


def _hashes(d):
    return {t: hashlib.sha256((d / f"{t}.parquet").read_bytes()).hexdigest() for t in TABLES}


def test_same_seed_same_files(tmp_path):
    generate(0.001, 7, tmp_path / "a")
    generate(0.001, 7, tmp_path / "b")
    generate(0.001, 8, tmp_path / "c")
    assert _hashes(tmp_path / "a") == _hashes(tmp_path / "b")
    assert _hashes(tmp_path / "a")["claims"] != _hashes(tmp_path / "c")["claims"]
