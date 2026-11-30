import pytest

from tests.agent.helpers import duckdb_connection


@pytest.fixture(scope="module")
def con():
    connection = duckdb_connection()
    yield connection
    connection.close()
