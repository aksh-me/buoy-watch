import os

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from buoywatch import store

DEFAULT_URL = "postgresql://postgres:postgres@127.0.0.1:5432/buoywatch_test"


@pytest.fixture(scope="session")
def database_url():
    """A database used only for tests. Created if it's missing."""
    url = os.environ.get("TEST_DATABASE_URL", DEFAULT_URL)
    name = conninfo_to_dict(url).get("dbname", "")
    if not name.endswith("_test"):  # the tests empty every table
        pytest.exit("TEST_DATABASE_URL must name a database that ends in _test", returncode=1)

    with psycopg.connect(make_conninfo(url, dbname="postgres"), autocommit=True) as admin:
        found = admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name]).fetchone()
        if not found:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    return url


@pytest.fixture
def conn(database_url):
    with store.connect(database_url) as connection:
        store.ensure_schema(connection)
        connection.execute("TRUNCATE readings, collector_runs")
        yield connection
