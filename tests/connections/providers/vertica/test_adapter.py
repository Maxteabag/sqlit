"""Vertica provider tests without a database or installed optional driver."""

from __future__ import annotations

import ssl
from unittest.mock import MagicMock, patch

import pytest

from sqlit.domains.connections.domain.config import ConnectionConfig, DatabaseType, FileEndpoint, TcpEndpoint
from sqlit.domains.connections.providers.adapters.base import ColumnInfo
from sqlit.domains.connections.providers.catalog import get_db_type_for_scheme, get_provider_schema
from sqlit.domains.connections.providers.registry import get_adapter, get_default_port
from sqlit.domains.connections.providers.vertica.adapter import VerticaAdapter


@pytest.fixture
def adapter() -> VerticaAdapter:
    return VerticaAdapter()


@pytest.fixture
def conn() -> MagicMock:
    return MagicMock()


def config(**kwargs) -> ConnectionConfig:
    return ConnectionConfig(
        name="test",
        db_type="vertica",
        endpoint=TcpEndpoint(host="db.example.com", database="analytics", username="dbadmin", password="test"),
        **kwargs,
    )


def connect_kwargs(adapter: VerticaAdapter, cfg: ConnectionConfig) -> dict:
    driver = MagicMock()
    with patch.dict("sys.modules", {"vertica_python": driver}):
        adapter.connect(cfg)
    return driver.connect.call_args.kwargs


def test_registration():
    assert DatabaseType("vertica") == DatabaseType.VERTICA
    assert isinstance(get_adapter("vertica"), VerticaAdapter)
    assert get_default_port("vertica") == "5433"
    assert get_db_type_for_scheme("vertica") == "vertica"
    schema = get_provider_schema("vertica")
    assert {"server", "port", "database", "username", "password", "tls_mode"} <= {
        field.name for field in schema.fields
    }
    assert next(field for field in schema.fields if field.name == "database").required


def test_connection(adapter):
    assert connect_kwargs(adapter, config()) == {
        "host": "db.example.com",
        "port": 5433,
        "database": "analytics",
        "user": "dbadmin",
        "password": "test",
        "autocommit": True,
    }


def test_port_and_extra_options(adapter):
    cfg = config(extra_options={"connection_timeout": "10"})
    cfg.endpoint.port = "5434"
    kwargs = connect_kwargs(adapter, cfg)
    assert kwargs["port"] == 5434
    assert kwargs["connection_timeout"] == "10"


def test_file_endpoint_rejected(adapter):
    with pytest.raises(ValueError, match="TCP"):
        adapter.connect(ConnectionConfig(name="test", db_type="vertica", endpoint=FileEndpoint()))


@pytest.mark.parametrize(("mode", "expected"), [("disable", False), ("require", True)])
def test_tls_modes(adapter, mode, expected):
    assert connect_kwargs(adapter, config(options={"tls_mode": mode}))["ssl"] is expected


@pytest.mark.parametrize(("mode", "hostname"), [("verify-ca", False), ("verify-full", True)])
def test_verified_tls_modes(adapter, mode, hostname):
    context = connect_kwargs(adapter, config(options={"tls_mode": mode}))["ssl"]
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is hostname


@pytest.mark.parametrize(("method", "catalog"), [("get_tables", "tables"), ("get_views", "views")])
def test_list_objects(adapter, conn, method, catalog):
    cursor = conn.cursor.return_value
    cursor.fetchall.return_value = [("public", "events"), ("sales", "orders")]
    assert getattr(adapter, method)(conn) == [("public", "events"), ("sales", "orders")]
    assert f"FROM v_catalog.{catalog}" in cursor.execute.call_args.args[0]


def test_table_columns_and_primary_key(adapter, conn):
    cursor = conn.cursor.return_value
    cursor.fetchall.side_effect = [[("id", "int"), ("title", "varchar(100)")], [("id",)]]
    assert adapter.get_columns(conn, "orders", schema="sales") == [
        ColumnInfo("id", "int", True),
        ColumnInfo("title", "varchar(100)", False),
    ]
    assert "v_catalog.columns" in cursor.execute.call_args_list[0].args[0]
    assert "v_catalog.primary_keys" in cursor.execute.call_args_list[1].args[0]
    for call in cursor.execute.call_args_list:
        assert call.args[1] == ("sales", "orders")
        assert call.kwargs == {"use_prepared_statements": False}


def test_view_columns_and_parameter_binding(adapter, conn):
    cursor = conn.cursor.return_value
    cursor.fetchall.side_effect = [[], [("total", "numeric(18,2)")]]
    name = "view'quoted"
    assert adapter.get_columns(conn, name) == [ColumnInfo("total", "numeric(18,2)", False)]
    sql, params = cursor.execute.call_args.args
    assert "v_catalog.view_columns" in sql
    assert name not in sql
    assert params == ("public", name)


def test_query_limit_and_quoting(adapter, conn):
    assert adapter.build_select_query('odd"name', 10, "analytics", "public") == (
        'SELECT * FROM "public"."odd""name" LIMIT 10'
    )
    cursor = conn.cursor.return_value
    cursor.description = [("id",)]
    cursor.fetchmany.return_value = [(1,), (2,), (3,)]
    assert adapter.execute_query(conn, "SELECT id FROM t", max_rows=2) == (
        ["id"], [(1,), (2,)], True
    )
    cursor.fetchmany.assert_called_once_with(3)


def test_capabilities(adapter):
    assert not adapter.supports_multiple_databases
    assert not adapter.supports_cross_database_queries
    assert not adapter.supports_stored_procedures
    assert not adapter.supports_indexes
    assert not adapter.supports_triggers
    assert not adapter.supports_sequences
    assert adapter.get_databases(None) == []


def test_dml_returns_affected_rows(adapter, conn):
    cursor = conn.cursor.return_value
    cursor.fetchone.return_value = [42]
    cursor.rowcount = 1
    conn.autocommit = True
    assert adapter.execute_non_query(conn, "UPDATE orders SET shipped = TRUE") == 42
    conn.commit.assert_not_called()


def test_ddl_does_not_invent_affected_rows(adapter, conn):
    cursor = conn.cursor.return_value
    cursor.fetchone.return_value = None
    cursor.rowcount = -1
    conn.autocommit = False
    assert adapter.execute_non_query(conn, "CREATE TABLE t (id INT)") == -1
    conn.commit.assert_called_once()
