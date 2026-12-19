import sys
from pathlib import Path

import duckdb
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data.generate import generate  # noqa: E402
from warehouse.schema import TABLES  # noqa: E402

SCALE = 0.01  # 3k members, 55k claims: fast, but big enough for rate checks


@pytest.fixture(scope="session")
def small_data(tmp_path_factory):
    out = tmp_path_factory.mktemp("data")
    manifest = generate(SCALE, 42, out)
    return out, manifest


@pytest.fixture(scope="session")
def con(small_data):
    out, _ = small_data
    c = duckdb.connect()
    for t in TABLES:
        c.execute(f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{(out / f'{t}.parquet').as_posix()}')")
    yield c
    c.close()


def one(con, sql):
    return con.execute(sql).fetchone()[0]
