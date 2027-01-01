"""Which queries are run as ones that return rows."""

from __future__ import annotations

import sqlite3

import pytest

from sqlit.domains.connections.providers.sqlite.adapter import SQLiteAdapter
from sqlit.domains.query.app.query_service import (
    DialectQueryAnalyzer,
    KeywordQueryAnalyzer,
    QueryKind,
    QueryResult,
    QueryService,
)

# The app uses the first one, the command line the second one
ANALYZERS = [KeywordQueryAnalyzer(), DialectQueryAnalyzer(SQLiteAdapter())]


@pytest.mark.parametrize("analyzer", ANALYZERS, ids=["keyword", "dialect"])
@pytest.mark.parametrize(
    "query",
    [
        "SELECT * FROM jobs",
        "SELECT*FROM jobs",
        "SELECT(1)",
        'SELECT"id"FROM jobs',
        "SELECT/* all */id FROM jobs",
        "/* report */ SELECT 1",
        "/*\n * report\n */\nSELECT 1",
        "-- report\n/* of today */\nselect 1",
        "(SELECT 1) UNION (SELECT 2)",
        "( /* first */ (SELECT 1))",
        "VALUES (1), (2)",
        "values(1)",
        "TABLE jobs",
        "DESC jobs",
        "FROM jobs",
        "SUMMARIZE jobs",
    ],
)
def test_query_returns_rows(analyzer, query):
    assert analyzer.classify(query) == QueryKind.RETURNS_ROWS


@pytest.mark.parametrize("analyzer", ANALYZERS, ids=["keyword", "dialect"])
@pytest.mark.parametrize(
    "query",
    [
        "",
        "/* SELECT 1 */",
        "-- SELECT 1",
        "INSERT INTO jobs VALUES (1)",
        "/* SELECT */ DELETE FROM jobs",
        "CREATE TABLE jobs (id int)",
        "SELECTED",
    ],
)
def test_query_returns_no_rows(analyzer, query):
    assert analyzer.classify(query) == QueryKind.NON_QUERY


def test_comment_after_the_last_statement_is_skipped():
    assert KeywordQueryAnalyzer().classify("SELECT 1; /* done */") == QueryKind.RETURNS_ROWS


@pytest.mark.parametrize("query", ["/* report */ SELECT*FROM jobs", "VALUES (1)"])
def test_rows_are_returned(query):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE jobs AS SELECT 1 AS id")
    result = QueryService().execute(conn, SQLiteAdapter(), query)
    conn.close()
    assert isinstance(result, QueryResult)
    assert result.rows == [(1,)]
