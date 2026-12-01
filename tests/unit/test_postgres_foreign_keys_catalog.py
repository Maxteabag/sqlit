"""PostgreSQL FK introspection must not depend on information_schema.

information_schema.table_constraints / referential_constraints hide
constraints on tables where the current role only has SELECT, so read-only
users saw no foreign keys and FK navigation (o / O) silently did nothing.
"""

from __future__ import annotations

from typing import Any

from sqlit.domains.connections.providers.postgresql.adapter import PostgreSQLAdapter


class _Cursor:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self.rows = rows
        self.sql = ""
        self.params: tuple[Any, ...] = ()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        self.sql = sql
        self.params = params

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self.rows


class _Conn:
    def __init__(self, cursor: _Cursor) -> None:
        self._cursor = cursor

    def cursor(self) -> _Cursor:
        return self._cursor


def test_referencing_foreign_keys_use_pg_catalog() -> None:
    cursor = _Cursor(
        [("prices_instrument_id_fkey", 1, "currency", "prices", "instrument_id", "currency", "instruments", "id")]
    )
    fks = PostgreSQLAdapter().get_referencing_foreign_keys(_Conn(cursor), "instruments", None, "currency")

    assert "pg_catalog.pg_constraint" in cursor.sql
    assert "information_schema" not in cursor.sql
    assert cursor.params == ("currency", "instruments")
    assert len(fks) == 1
    fk = fks[0]
    assert (fk.owner_schema, fk.owner_table, fk.column) == ("currency", "prices", "instrument_id")
    assert (fk.referenced_schema, fk.referenced_table, fk.referenced_column) == ("currency", "instruments", "id")


def test_outgoing_foreign_keys_use_pg_catalog_and_default_schema() -> None:
    cursor = _Cursor(
        [("orders_user_id_fkey", 1, "public", "orders", "user_id", "public", "users", "id")]
    )
    fks = PostgreSQLAdapter().get_foreign_keys(_Conn(cursor), "orders")

    assert "pg_catalog.pg_constraint" in cursor.sql
    assert "information_schema" not in cursor.sql
    assert cursor.params == ("public", "orders")
    assert [(fk.column, fk.referenced_table, fk.referenced_column) for fk in fks] == [("user_id", "users", "id")]
