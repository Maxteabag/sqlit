"""The UPDATE and DELETE made from a result row have to run for any column name."""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace
from typing import Any

import pytest

from sqlit.domains.connections.providers.adapters.base import ColumnInfo
from sqlit.domains.connections.providers.sqlite.adapter import SQLiteAdapter
from sqlit.domains.results.ui.mixins.results import ResultsMixin


class _Table:
    row_count = 1
    render_markup = False

    def __init__(self, row: tuple[Any, ...], column: int) -> None:
        self._row = row
        self.cursor_coordinate = (0, column)

    def get_row_at(self, _row: int) -> list[Any]:
        return list(self._row)


class _App(ResultsMixin):
    def __init__(self, columns: list[str], row: tuple[Any, ...], info: dict[str, Any] | None, column: int = 0) -> None:
        self._context = (_Table(row, column), columns, [row], False)
        self._info = info
        self.current_provider = SimpleNamespace(dialect=SQLiteAdapter())
        self.query_input = SimpleNamespace(text="", cursor_location=(0, 0), read_only=True, focus=lambda: None)

    def _get_active_results_context(self) -> Any:
        return self._context

    def _get_active_results_table_info(self, _table: Any, _stacked: bool) -> Any:
        return self._info

    def notify(self, *_args: Any, **_kwargs: Any) -> None:
        pass

    def action_focus_query(self) -> None:
        pass

    def _update_footer_bindings(self) -> None:
        pass

    def _update_vim_mode_visuals(self) -> None:
        pass


@pytest.fixture
def conn():
    connection = sqlite3.connect(":memory:")
    connection.execute('CREATE TABLE t ("key id" INTEGER PRIMARY KEY, "order" TEXT, "say ""hi""" TEXT)')
    connection.execute('CREATE TABLE no_key ("group" TEXT, "first name" TEXT)')
    connection.executemany("INSERT INTO t VALUES (?, ?, ?)", [(1, "a", "b"), (2, "c", "d")])
    connection.executemany("INSERT INTO no_key VALUES (?, ?)", [("a", None), ("b", "c")])
    yield connection
    connection.close()


def _app(conn: Any, table: str, column: int = 0) -> _App:
    cursor = conn.execute(f"SELECT * FROM {table}")
    columns = [c[0] for c in cursor.description]
    info = {"name": table, "columns": SQLiteAdapter().get_columns(conn, table)}
    return _App(columns, cursor.fetchone(), info, column)


@pytest.mark.parametrize("table", ["t", "no_key"])
def test_delete_removes_only_the_row(conn, table):
    _first, second = conn.execute(f"SELECT * FROM {table}").fetchall()
    app = _app(conn, table)
    app.action_delete_row()
    conn.execute(app.query_input.text)
    assert conn.execute(f"SELECT * FROM {table}").fetchall() == [second]


@pytest.mark.parametrize(("table", "column"), [("t", 1), ("t", 2), ("no_key", 0), ("no_key", 1)])
def test_update_changes_only_the_cell(conn, table, column):
    first, second = conn.execute(f"SELECT * FROM {table}").fetchall()
    app = _app(conn, table, column)
    app.action_edit_cell()
    query, position = app.query_input.text, app.query_input.cursor_location[1]
    # the cursor is between the quotes of the new value
    assert query[position - 1 : position + 1] == "''"
    conn.execute(query[:position] + "new" + query[position:])
    changed = list(first)
    changed[column] = "new"
    assert conn.execute(f"SELECT * FROM {table}").fetchall() == [tuple(changed), second]


def test_name_is_quoted_as_the_table_has_it():
    info = {"name": "t", "columns": [ColumnInfo("userId", "int", True), ColumnInfo("ID", "int"), ColumnInfo("id", "int")]}
    app = _App(["t.userid", "id", "ID"], (1, 2, 3), info)
    assert app._quote_table_columns(["t.userid", "id", "ID"], info) == ['"userId"', '"id"', '"ID"']


def test_other_columns_stay_as_they_are():
    app = _App(["total"], (1,), None)
    app.action_delete_row()
    assert app.query_input.text == "DELETE FROM <table> WHERE total = 1;"
