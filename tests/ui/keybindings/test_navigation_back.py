"""Ctrl+O in results returns to the results shown before an `o`/`O` FK jump."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from sqlit.domains.shell.app.main import SSMSTUI

from ..mocks import MockConnectionStore, MockSettingsStore, build_test_services, create_test_connection


@pytest.fixture
def fk_db(tmp_path: Path) -> Path:
    path = tmp_path / "fk.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE posts (id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), title TEXT);
        INSERT INTO users VALUES (1, 'ann'), (2, 'bob'), (3, 'cy');
        INSERT INTO posts VALUES (10, 1, 'a'), (11, 3, 'b'), (12, 2, 'c');
        """
    )
    conn.commit()
    conn.close()
    return path


async def _wait(pilot, predicate, tries: int = 60) -> bool:
    for _ in range(tries):
        if predicate():
            return True
        await pilot.pause(0.05)
    return predicate()


@pytest.mark.asyncio
async def test_back_restores_previous_query_and_cursor(fk_db: Path) -> None:
    config = create_test_connection("fk", "sqlite", file_path=str(fk_db))
    services = build_test_services(
        connection_store=MockConnectionStore([config]),
        settings_store=MockSettingsStore({"theme": "tokyo-night"}),
    )
    app = SSMSTUI(services=services)

    async with app.run_test(size=(140, 40)) as pilot:
        app.connect_to_server(config)
        assert await _wait(pilot, lambda: app._session is not None)

        posts_query = "SELECT * FROM posts"
        app._last_query_table = {"database": None, "schema": "", "name": "posts", "columns": []}
        app._pending_result_table_info = app._last_query_table
        app.query_input.text = posts_query
        app.action_execute_query()
        assert await _wait(pilot, lambda: app.results_table.row_count == 3)
        info = app.results_table.result_table_info
        assert await _wait(pilot, lambda: bool(info.get("foreign_keys")))

        app.results_table.move_cursor(row=1, column=1)  # posts row 2, user_id = 3
        app.results_table.focus()
        await pilot.pause()
        assert app._navigation_history == []

        app.action_navigate_fk()
        assert await _wait(pilot, lambda: "users" in app.query_input.text and app.results_table.row_count == 1)
        assert len(app._navigation_history) == 1
        assert app.results_table.has_focus, "jumping must keep focus in the results pane"

        app.action_navigate_back()
        assert await _wait(pilot, lambda: app.query_input.text == posts_query and app.results_table.row_count == 3)
        assert await _wait(pilot, lambda: tuple(app.results_table.cursor_coordinate) == (1, 1))
        assert app._navigation_history == []
        assert app.results_table.has_focus

        app.action_navigate_back()  # empty stack: no-op
        await pilot.pause()
        assert app.query_input.text == posts_query


def test_ctrl_o_is_bound_to_navigate_back_in_results() -> None:
    from sqlit.core.keymap import get_keymap

    assert get_keymap().action("navigate_back") == "ctrl+o"


def test_navigate_back_only_allowed_with_history() -> None:
    from sqlit.domains.shell.state.machine import UIStateMachine

    from .test_state_machine import make_context

    machine = UIStateMachine()
    assert not machine.check_action(make_context(focus="results", has_results=True), "navigate_back")
    assert machine.check_action(
        make_context(focus="results", has_results=True, has_navigation_history=True), "navigate_back"
    )
