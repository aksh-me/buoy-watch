import os
from copy import deepcopy
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from buoywatch import store
from buoywatch.api import AllBuoys, History
from tests.helpers import ALL_BUOYS, NOW, empty, history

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


class Site:
    """The page in a real browser, with made-up API answers and no internet."""

    ADDRESS = "http://buoywatch.test"
    WEB = Path(__file__).parent.parent / "web"

    def __init__(self, page):
        self.page = page
        self.all_buoys = deepcopy(ALL_BUOYS)
        self.api_works = True
        # How to change each buoy's made-up history. See history() in helpers.py.
        self.changes = {"red-island-shoal": lambda point, number: empty(point)}
        self.broken = set()  # buoys whose history fails to load
        self.held = {}  # buoys whose history waits until release()
        self.map_library = None  # the script to send instead of MapLibre, if any
        self.problems = []
        page.on("pageerror", lambda error: self.problems.append(str(error)))
        page.route("**/*", self._answer)
        page.clock.install(time=NOW)

    def buoy(self, buoy_id):
        return next(b for b in self.all_buoys["buoys"] if b["id"] == buoy_id)

    def open(self):
        self.page.goto(self.ADDRESS)
        return self.page

    def _answer(self, route):
        url = urlsplit(route.request.url)
        if self.map_library and url.path.endswith("/maplibre-gl.js"):
            headers = {"Access-Control-Allow-Origin": "*"}
            route.fulfill(body=self.map_library, content_type="text/javascript", headers=headers)
        elif not route.request.url.startswith(self.ADDRESS):
            route.abort()
        elif not url.path.startswith("/api/"):
            route.fulfill(path=self.WEB / (url.path.strip("/") or "index.html"))
        elif not self.api_works:
            route.fulfill(status=503, json={"detail": "Readings are unavailable right now."})
        elif url.path.endswith("/readings"):
            self._answer_history(route, url)
        else:
            AllBuoys.model_validate(self.all_buoys)  # the made-up answer must match the real API
            route.fulfill(json=self.all_buoys)

    def _answer_history(self, route, url):
        buoy_id = url.path.split("/")[3]
        if buoy_id in self.broken:
            route.fulfill(status=503, json={"detail": "Readings are unavailable right now."})
            return
        range_name = parse_qs(url.query)["range"][0]
        answer = history(buoy_id, range_name, self.changes.get(buoy_id))
        History.model_validate(answer)
        if buoy_id in self.held:
            self.held[buoy_id] = lambda: route.fulfill(json=answer)
        else:
            route.fulfill(json=answer)


@pytest.fixture
def site(page):
    site = Site(page)
    yield site
    assert site.problems == []
