"""Query editor search through real key dispatch."""

from __future__ import annotations

import pytest
from textual.widgets import Input

from sqlit.domains.shell.app.main import SSMSTUI

from .mocks import MockConnectionStore, MockSettingsStore, build_test_services


@pytest.mark.asyncio
async def test_find_in_query() -> None:
    app = SSMSTUI(
        services=build_test_services(
            connection_store=MockConnectionStore(),
            settings_store=MockSettingsStore({"theme": "tokyo-night"}),
        )
    )
    async with app.run_test(size=(100, 35)) as pilot:
        app.action_focus_query()
        sql = "SELECT id FROM users;\nSELECT id FROM orders;"
        app.query_input.text = sql
        await pilot.press("slash")
        assert isinstance(app.focused, Input)
        await pilot.press("i", "d", "enter")
        assert app.query_input.selected_text == "id"
        assert app.query_input.selection.start == (0, 7)

        await pilot.press("slash", "enter")
        assert app.query_input.selection.start == (1, 7)
        await pilot.press("slash", "enter")
        assert app.query_input.selection.start == (0, 7)

        await pilot.press("i", "ctrl+f")
        assert isinstance(app.focused, Input)
        await pilot.press("escape")
        assert app.query_input.has_focus
        assert app.query_input.text == sql
