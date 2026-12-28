"""Read-only smoke test against an explicitly configured Vertica server.

Set SQLIT_VERTICA_TEST_HOST, SQLIT_VERTICA_TEST_DATABASE,
SQLIT_VERTICA_TEST_USER and SQLIT_VERTICA_TEST_PASSWORD to enable it.
Optional: SQLIT_VERTICA_TEST_PORT, SQLIT_VERTICA_TEST_TLS_MODE.
"""

import os

import pytest

from sqlit.domains.connections.domain.config import ConnectionConfig, TcpEndpoint
from sqlit.domains.connections.providers.vertica.adapter import VerticaAdapter


def test_live_vertica():
    required = ("HOST", "DATABASE", "USER", "PASSWORD")
    prefix = "SQLIT_VERTICA_TEST_"
    if any(prefix + key not in os.environ for key in required):
        pytest.skip("Vertica test connection not configured")
    pytest.importorskip("vertica_python")
    config = ConnectionConfig(
        name="vertica-smoke-test",
        db_type="vertica",
        endpoint=TcpEndpoint(
            host=os.environ[prefix + "HOST"],
            port=os.environ.get(prefix + "PORT", "5433"),
            database=os.environ[prefix + "DATABASE"],
            username=os.environ[prefix + "USER"],
            password=os.environ[prefix + "PASSWORD"],
        ),
        options={"tls_mode": os.environ.get(prefix + "TLS_MODE", "default")},
    )
    adapter = VerticaAdapter()
    conn = adapter.connect(config)
    try:
        adapter.execute_test_query(conn)
        _, rows, truncated = adapter.execute_query(conn, "SELECT 1")
        assert rows == [(1,)]
        assert not truncated
        for objects in (adapter.get_tables(conn), adapter.get_views(conn)):
            if objects:
                schema, table = objects[0]
                assert adapter.get_columns(conn, table, schema=schema)
    finally:
        adapter.disconnect(conn)
