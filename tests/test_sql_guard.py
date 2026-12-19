import pytest

from agent.sql_guard import SqlRejected, check


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM claims WHERE claim_month = 202503",
    "SELECT COUNT(*) FROM claims WHERE claim_month = 202503;",
    "with t as (select member_id from claims) select count(*) from t",
    "SELECT c.state FROM claims c JOIN members m ON m.member_id = c.member_id GROUP BY 1",
    "SELECT 1 AS x UNION ALL SELECT 2",
    "SELECT * FROM insurance_fake.claims LIMIT 1",
    "-- comment\nSELECT COUNT(*) FROM payments /* note */",
    "SELECT COUNT(*) FROM members WHERE first_name = 'DROP TABLE claims'",  # keyword inside a string is fine
])
def test_allowed(sql):
    assert check(sql).startswith(("SELECT", "with", "-- comment", "SELECT 1"))


def test_strips_trailing_semicolon():
    assert check("SELECT 1 FROM claims;  ") == "SELECT 1 FROM claims"


@pytest.mark.parametrize("sql,reason", [
    ("DELETE FROM claims", "only SELECT"),
    ("UPDATE claims SET paid_amount = 0", "only SELECT"),
    ("INSERT INTO claims SELECT * FROM claims", "only SELECT"),
    ("DROP TABLE claims", "only SELECT"),
    ("CREATE TABLE x AS SELECT 1", "only SELECT"),
    ("MERGE INTO claims USING members ON 1=1 WHEN MATCHED THEN DELETE", "only SELECT"),
    ("SELECT 1 FROM claims; DROP TABLE claims", "one statement"),
    ("SELECT 1; SELECT 2", "one statement"),
    ("PRAGMA version", "only SELECT"),
    ("SET threads = 1", "only SELECT"),
    ("ATTACH 'other.db'", "only SELECT"),
    ("COPY claims TO 'out.csv'", "only SELECT"),
    ("INSTALL httpfs", "only SELECT"),
    ("DESCRIBE claims", "only SELECT"),
    ("SELECT * FROM read_csv('.env')", "forbidden function"),
    ("SELECT * FROM read_text('C:/Users/x/.env')", "forbidden function"),
    ("SELECT * FROM '.env'", "unknown table"),
    ("SELECT * FROM glob('*')", "forbidden function"),
    ("SELECT query('DROP TABLE claims')", "forbidden function"),
    ("SELECT getenv('GEMINI_API_KEY')", "forbidden function"),
    ("SELECT * FROM duckdb_settings()", "forbidden function"),
    ("SELECT * FROM information_schema.tables", "outside the warehouse"),
    ("SELECT * FROM secrets", "unknown table"),
    ("SELECT * FROM other_db.main.claims", "outside the warehouse"),
    ("", "empty"),
    ("SELEC broken", "parse|only SELECT"),
])
def test_rejected(sql, reason):
    with pytest.raises(SqlRejected, match=reason):
        check(sql)


def test_bigquery_dialect():
    assert check("SELECT COUNT(*) FROM `insurance_fake.claims`", "bigquery")
    with pytest.raises(SqlRejected):
        check("SELECT * FROM `other-project.insurance_fake.claims`", "bigquery")
    with pytest.raises(SqlRejected):
        check("SELECT * FROM EXTERNAL_QUERY('conn', 'SELECT 1')", "bigquery")


def test_duckdb_connection_cannot_read_files(tmp_path, small_data):
    """Second layer: even if a file read got past the guard, DuckDB refuses it."""
    import duckdb
    out, _ = small_data
    db = tmp_path / "w.duckdb"
    from warehouse.load import load_duckdb
    load_duckdb(out, db)
    secret = tmp_path / "secret.csv"
    secret.write_text("k\nv\n")
    con = duckdb.connect(str(db), read_only=True, config={"enable_external_access": False})
    with pytest.raises(duckdb.Error):
        con.execute(f"SELECT * FROM read_csv('{secret.as_posix()}')").fetchall()
    with pytest.raises(duckdb.Error):
        con.execute("DELETE FROM claims")
    assert con.execute("SELECT COUNT(*) FROM claims").fetchone()[0] > 0
