"""Find text in the current query."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Input

from sqlit.shared.ui.widgets import Dialog


class QuerySearchScreen(ModalScreen[str | None]):
    """Prompt for the next literal match in the editor."""

    BINDINGS = [("escape", "cancel", "Cancel")]
    CSS = """
    QuerySearchScreen { align: center middle; background: transparent; }
    #query-search-dialog { width: 64; max-width: 92%; height: auto; }
    """

    def __init__(self, term: str) -> None:
        super().__init__()
        self.term = term

    def compose(self) -> ComposeResult:
        with Dialog(id="query-search-dialog", title="Find in query", shortcuts=[("Find next", "enter"), ("Cancel", "esc")]):
            yield Input(value=self.term, placeholder="Search text")

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value)

    def action_cancel(self) -> None:
        self.dismiss(None)
