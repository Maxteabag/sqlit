"""Regression tests for process-worker statement validation."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from sqlit.domains.process_worker.app.process_worker import _WorkerState


def test_single_statement_with_trailing_comment_reaches_provider_lookup() -> None:
    """A trailing comment must not turn one query into two statements."""
    connection = MagicMock()
    state = _WorkerState(conn=connection)

    with patch.object(state, "_get_provider", return_value=None) as get_provider:
        state._start_query(
            {
                "id": 254,
                "query": "SELECT 1;\n-- trailing comment",
                "db_type": "sqlite",
                "config": {
                    "name": "issue-254",
                    "db_type": "sqlite",
                    "file_path": ":memory:",
                },
            }
        )

    rejection = next(
        (
            call.args[0]
            for call in connection.send.call_args_list
            if call.args[0].get("message")
            == "Multi-statement queries are not supported in the process worker."
        ),
        None,
    )
    assert rejection is None, rejection["message"] if rejection else ""
    get_provider.assert_called_once_with("sqlite")


def test_schema_worker_resolves_password_command_before_connecting() -> None:
    connection = MagicMock()
    state = _WorkerState(conn=connection)
    provider = MagicMock()
    provider.capabilities.supports_cross_database_queries = False
    provider.schema_inspector.get_tables.return_value = [("public", "demo")]
    payload = {
        "name": "dynamic-mysql",
        "db_type": "mysql",
        "endpoint": {
            "kind": "tcp", "host": "localhost", "port": "5433",
            "database": "demo", "username": "reader", "password_command": "get-password",
        },
    }
    with (
        patch.object(state, "_get_provider", return_value=provider),
        patch.object(state, "_ensure_tunnel", return_value=None),
        patch("sqlit.domains.connections.domain.password_command.run_password_command", return_value="resolved") as command,
    ):
        state._start_schema_folder_items({"id": 1, "folder_type": "tables", "config": payload})
        assert state.current_thread is not None
        state.current_thread.join(timeout=5)
        assert not state.current_thread.is_alive()

    command.assert_called_once_with("get-password")
    assert provider.connection_factory.connect.call_args.args[0].tcp_endpoint.password == "resolved"
    assert "password" not in payload["endpoint"]
    connection.send.assert_called_with({"type": "schema", "op": "folder_items", "id": 1, "items": [("table", "public", "demo")]})


def test_multiple_executable_statements_are_rejected() -> None:
    """The comment fix must not allow genuine multi-statement queries."""
    connection = MagicMock()
    state = _WorkerState(conn=connection)

    with patch.object(state, "_get_provider") as get_provider:
        state._start_query(
            {
                "id": 255,
                "query": "SELECT 1; SELECT 2",
                "db_type": "sqlite",
                "config": {
                    "name": "multi-statement",
                    "db_type": "sqlite",
                    "file_path": ":memory:",
                },
            }
        )

    get_provider.assert_not_called()
    connection.send.assert_called_once_with(
        {
            "type": "error",
            "id": 255,
            "message": "Multi-statement queries are not supported in the process worker.",
        }
    )
