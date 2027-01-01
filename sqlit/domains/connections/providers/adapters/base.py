"""Base class and common types for database adapters."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlit.domains.connections.domain.config import ConnectionConfig

# First keywords of the statements that return rows. FROM is a query without SELECT (DuckDB, BigQuery), SUMMARIZE is DuckDB's.
SELECT_KEYWORDS = frozenset(
    ["SELECT", "WITH", "VALUES", "TABLE", "FROM", "SHOW", "DESCRIBE", "DESC", "SUMMARIZE", "EXPLAIN", "PRAGMA"]
)


def _strip_leading_sql_comments(query: str) -> str:
    """Strip whitespace and consecutive SQL comments from a statement."""
    remaining = query.lstrip()
    while remaining:
        if remaining.startswith("--") or remaining.startswith("#"):
            newline = remaining.find("\n")
            if newline < 0:
                return ""
            remaining = remaining[newline + 1 :].lstrip()
            continue
        if remaining.startswith("/*"):
            end = remaining.find("*/", 2)
            if end < 0:
                return ""
            remaining = remaining[end + 2 :].lstrip()
            continue
        break
    return remaining


def _first_keyword(query: str) -> str:
    """Return the first SQL keyword, ignoring leading comments and parentheses.

    The keyword can be followed by something else than whitespace: ``SELECT*FROM t``.
    """
    remaining = _strip_leading_sql_comments(query)
    while remaining.startswith("("):
        remaining = _strip_leading_sql_comments(remaining[1:])
    match = re.match(r"\w+", remaining)
    return match.group().upper() if match else ""


def resolve_file_path(path_str: str) -> Path:
    """Resolve a file path for file-based databases (SQLite, DuckDB).

    Handles:
    - Expanding ~ to home directory
    - Adding leading slash if path looks like it's missing one
    - Resolving to absolute path
    """
    path_str = path_str.strip()

    # Expand ~ to home directory
    file_path = Path(path_str).expanduser()

    # If path doesn't exist and looks like a missing leading slash, try adding it
    if not file_path.exists() and not path_str.startswith(("/", "~")):
        absolute_path = Path("/" + path_str)
        if absolute_path.exists():
            file_path = absolute_path

    # Resolve to absolute path
    return file_path.resolve()


@dataclass
class ColumnInfo:
    """Information about a database column."""

    name: str
    data_type: str
    is_primary_key: bool = False


class RoutineInfo(str):
    """String-compatible routine metadata used by autocomplete."""

    schema: str
    database: str
    name: str
    routine_type: str
    return_type: str
    parameters: tuple[str, ...]

    def __new__(
        cls,
        name: str,
        *,
        schema: str = "",
        database: str = "",
        routine_type: str = "PROCEDURE",
        return_type: str = "",
        parameters: tuple[str, ...] = (),
    ) -> RoutineInfo:
        instance = super().__new__(cls, name)
        instance.name = name
        instance.schema = schema
        instance.database = database
        instance.routine_type = routine_type.upper()
        instance.return_type = return_type.upper()
        instance.parameters = parameters
        return instance

    @property
    def qualified_name(self) -> str:
        return f"{self.schema}.{self}" if self.schema else str(self)

    @property
    def is_table_valued(self) -> bool:
        return self.routine_type == "FUNCTION" and self.return_type == "TABLE"


@dataclass
class IndexInfo:
    """Information about a database index."""

    name: str
    table_name: str
    is_unique: bool = False


@dataclass
class TriggerInfo:
    """Information about a database trigger."""

    name: str
    table_name: str


@dataclass
class SequenceInfo:
    """Information about a database sequence."""

    name: str


@dataclass(frozen=True)
class ForeignKeyInfo:
    """A single foreign-key relationship between two columns.

    The FK is declared on the *owner* (child) side, which has `column`,
    and points to the *referenced* (parent) side, which has
    `referenced_column` on `referenced_table`.

    For outgoing FKs returned by `get_foreign_keys(T)`, every entry has
    `owner_table == T`. For incoming refs returned by
    `get_referencing_foreign_keys(T)`, every entry has
    `referenced_table == T` and `owner_table` is whatever table is
    pointing in.

    Composite FKs are represented as multiple entries sharing
    `constraint_name`, ordered by `ordinal`. The navigation UI only
    auto-jumps single-column FKs; composite ones surface but require
    user disambiguation.

    Schema/database fields are empty strings on engines that don't
    expose them (e.g. SQLite).
    """

    owner_table: str
    column: str
    referenced_table: str
    referenced_column: str
    owner_schema: str = ""
    owner_database: str = ""
    referenced_schema: str = ""
    referenced_database: str = ""
    constraint_name: str = ""
    ordinal: int = 1


# Type alias for table/view info: (schema, name)
TableInfo = tuple[str, str]


class DatabaseAdapter(ABC):
    """Abstract base class for database adapters.

    Adapters handle database connectivity and introspection.
    Connection schema/metadata is defined in provider schema modules.
    """

    @property
    def driver_import_names(self) -> tuple[str, ...]:
        """Import names used to verify required driver dependencies are installed."""
        return ()

    @property
    def install_extra(self) -> str | None:
        """Name of the [extra] for pip install."""
        return None

    @property
    def install_package(self) -> str | None:
        """Name of the package for pipx inject."""
        return None

    def set_driver_resolver(self, resolver: Any) -> None:
        self._driver_resolver = resolver

    def _get_driver_resolver(self) -> Any | None:
        return getattr(self, "_driver_resolver", None)

    def _import_driver_module(
        self,
        module_name: str,
        *,
        driver_name: str,
        extra_name: str | None,
        package_name: str | None,
    ) -> Any:
        from sqlit.domains.connections.providers.driver import import_driver_module

        return import_driver_module(
            module_name,
            driver_name=driver_name,
            extra_name=extra_name,
            package_name=package_name,
            resolver=self._get_driver_resolver(),
        )

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable name for this database type."""
        pass

    @property
    @abstractmethod
    def supports_multiple_databases(self) -> bool:
        """Whether this database type supports multiple databases."""
        pass

    @property
    def supports_cross_database_queries(self) -> bool:
        """Whether this database supports cross-database queries.

        When True, queries can reference tables in other databases using
        fully qualified names (e.g., [db].[schema].[table] in SQL Server).

        When False, each database is isolated and a specific database must
        be selected before querying. Connection creation will require a
        database to be specified.

        Defaults to True. Override in subclasses for databases like PostgreSQL
        where each database is isolated.
        """
        return True

    @property
    @abstractmethod
    def supports_stored_procedures(self) -> bool:
        """Whether this database type supports stored procedures."""
        pass

    @property
    def system_databases(self) -> frozenset[str]:
        """Set of system database names to exclude from user listings.

        Override in subclasses for database-specific system databases.
        Returns lowercase names for case-insensitive comparison.
        """
        return frozenset()

    @property
    def default_schema(self) -> str:
        """The default schema for this database type.

        Override in subclasses. Return empty string if schemas are not supported.
        """
        return ""

    @property
    def supports_indexes(self) -> bool:
        """Whether this database supports listing indexes.

        Override in subclasses if needed. Defaults to True since most databases support indexes.
        """
        return True

    @property
    def supports_triggers(self) -> bool:
        """Whether this database supports triggers.

        Override in subclasses if needed. Defaults to True since most databases support triggers.
        """
        return True

    @property
    def supports_sequences(self) -> bool:
        """Whether this database supports sequences.

        Override in subclasses. Defaults to False since many databases use auto-increment instead.
        """
        return False

    @property
    def supports_foreign_keys(self) -> bool:
        """Whether this database exposes foreign-key relationships via catalog queries.

        Override in subclasses that implement `get_foreign_keys` /
        `get_referencing_foreign_keys`. Defaults to False so the FK
        navigation UI is hidden for adapters without an implementation.
        """
        return False

    @property
    def supports_process_worker(self) -> bool:
        """Whether this adapter supports running queries in a separate process."""
        return True

    @property
    def test_query(self) -> str:
        """A simple query to test the connection.

        Override in subclasses for databases that need special syntax.
        """
        return "SELECT 1"

    def classify_query(self, query: str) -> bool:
        """Return True if the query is expected to return rows."""
        return _first_keyword(query) in SELECT_KEYWORDS

    def execute_test_query(self, conn: Any) -> None:
        """Execute a simple query to verify the connection works.

        Override in subclasses for databases with non-standard APIs.
        """
        cursor = conn.cursor()
        cursor.execute(self.test_query)
        cursor.fetchone()

    def disconnect(self, conn: Any) -> None:
        """Close a connection if the driver exposes a close method."""
        close_fn = getattr(conn, "close", None)
        if callable(close_fn):
            close_fn()

    def normalize_config(self, config: ConnectionConfig) -> ConnectionConfig:
        """Normalize provider-specific config defaults."""
        return config

    def validate_config(self, config: ConnectionConfig) -> None:
        """Validate provider-specific config values."""
        return None

    def detect_capabilities(self, conn: Any, config: ConnectionConfig) -> None:
        """Detect runtime capabilities after establishing a connection."""
        return None

    def get_auth_type(self, config: ConnectionConfig) -> Any | None:
        """Return the provider-specific auth type, if applicable."""
        return None

    def apply_database_override(self, config: ConnectionConfig, database: str) -> ConnectionConfig:
        """Apply a query-time database override if supported."""
        return config

    def get_post_connect_warnings(self, config: ConnectionConfig) -> list[str]:
        """Return warning messages after a successful connection."""
        return []

    def build_connection_string(self, config: ConnectionConfig) -> str:
        """Build a connection string for adapters that support it."""
        raise NotImplementedError(f"{self.name} does not support connection strings")

    def format_table_name(self, schema: str | None, table: str) -> str:
        """Format a table name for display, omitting default schema.

        Args:
            schema: The schema name.
            name: The table name.

        Returns:
            Display name - "name" if schema is default, otherwise "schema.name".
        """
        if not schema or schema == self.default_schema:
            return table
        return f"{schema}.{table}"

    @abstractmethod
    def connect(self, config: ConnectionConfig) -> Any:
        """Create a connection to the database."""
        pass

    @abstractmethod
    def get_databases(self, conn: Any) -> list[str]:
        """Get list of databases (if supported)."""
        pass

    @abstractmethod
    def get_tables(self, conn: Any, database: str | None = None) -> list[TableInfo]:
        """Get list of tables in the database.

        Returns:
            List of (schema, table_name) tuples.
        """
        pass

    @abstractmethod
    def get_views(self, conn: Any, database: str | None = None) -> list[TableInfo]:
        """Get list of views in the database.

        Returns:
            List of (schema, view_name) tuples.
        """
        pass

    @abstractmethod
    def get_columns(
        self, conn: Any, table: str, database: str | None = None, schema: str | None = None
    ) -> list[ColumnInfo]:
        """Get list of columns for a table.

        Args:
            conn: Database connection.
            table: Table name.
            database: Database name (if supported).
            schema: Schema name (if supported).
        """
        pass

    @abstractmethod
    def get_procedures(self, conn: Any, database: str | None = None) -> list[str]:
        """Get list of stored procedures (if supported)."""
        pass

    @abstractmethod
    def get_indexes(self, conn: Any, database: str | None = None) -> list[IndexInfo]:
        """Get list of indexes in the database.

        Returns:
            List of IndexInfo objects with name, table_name, and is_unique.
        """
        pass

    @abstractmethod
    def get_triggers(self, conn: Any, database: str | None = None) -> list[TriggerInfo]:
        """Get list of triggers in the database.

        Returns:
            List of TriggerInfo objects with name and table_name.
        """
        pass

    @abstractmethod
    def get_sequences(self, conn: Any, database: str | None = None) -> list[SequenceInfo]:
        """Get list of sequences in the database (if supported).

        Returns:
            List of SequenceInfo objects with name.
        """
        pass

    def get_foreign_keys(
        self,
        conn: Any,
        table: str,
        database: str | None = None,
        schema: str | None = None,
    ) -> list[ForeignKeyInfo]:
        """Get outgoing foreign keys defined on `table` (FKs whose owner is this table).

        Default returns []. Override in adapters that support FK introspection
        and also set `supports_foreign_keys = True`.
        """
        return []

    def get_referencing_foreign_keys(
        self,
        conn: Any,
        table: str,
        database: str | None = None,
        schema: str | None = None,
    ) -> list[ForeignKeyInfo]:
        """Get incoming foreign keys that reference `table`.

        Each entry's `column` is the FK column on the *referring* table;
        `referenced_table` and `referenced_column` point back to this table.

        Default returns []. Override in adapters that support FK introspection.
        """
        return []

    def get_index_definition(
        self, conn: Any, index_name: str, table_name: str, database: str | None = None
    ) -> dict[str, Any]:
        """Get detailed information about an index.

        Returns a dict with keys like:
        - name: Index name
        - table_name: Table the index is on
        - columns: List of column names in the index
        - is_unique: Whether the index is unique
        - definition: DDL statement (if available)

        Default implementation returns minimal info. Override in subclasses.
        """
        return {
            "name": index_name,
            "table_name": table_name,
            "columns": [],
            "is_unique": False,
            "definition": None,
        }

    def get_trigger_definition(
        self, conn: Any, trigger_name: str, table_name: str, database: str | None = None
    ) -> dict[str, Any]:
        """Get detailed information about a trigger.

        Returns a dict with keys like:
        - name: Trigger name
        - table_name: Table the trigger is on
        - event: Trigger event (INSERT, UPDATE, DELETE)
        - timing: Trigger timing (BEFORE, AFTER, INSTEAD OF)
        - definition: Trigger source code/DDL

        Default implementation returns minimal info. Override in subclasses.
        """
        return {
            "name": trigger_name,
            "table_name": table_name,
            "event": None,
            "timing": None,
            "definition": None,
        }

    def get_sequence_definition(
        self, conn: Any, sequence_name: str, database: str | None = None
    ) -> dict[str, Any]:
        """Get detailed information about a sequence.

        Returns a dict with keys like:
        - name: Sequence name
        - current_value: Current value (may not be available without advancing)
        - start_value: Starting value
        - increment: Increment amount
        - min_value: Minimum value
        - max_value: Maximum value
        - cycle: Whether the sequence cycles

        Default implementation returns minimal info. Override in subclasses.
        """
        return {
            "name": sequence_name,
            "start_value": None,
            "increment": None,
            "min_value": None,
            "max_value": None,
            "cycle": None,
        }

    @abstractmethod
    def quote_identifier(self, name: str) -> str:
        """Quote an identifier (table name, column name, etc.)."""
        pass

    def quote_literal(self, value: Any) -> str:
        """Render a Python value as a SQL literal.

        Used by the FK-navigation feature to build WHERE clauses against
        cell values. Default handles None, bool, int/float, str, and bytes
        with single-quote escaping (the SQL-standard form supported by
        SQLite, Postgres, MySQL with NO_BACKSLASH_ESCAPES, and MSSQL).
        Subclasses can override for engines with different conventions
        (e.g. mysql backslash escaping, mssql bytes as 0x...).
        """
        if value is None:
            return "NULL"
        if isinstance(value, bool):
            return "TRUE" if value else "FALSE"
        if isinstance(value, int | float):
            return repr(value) if isinstance(value, float) else str(value)
        if isinstance(value, bytes | bytearray | memoryview):
            return "X'" + bytes(value).hex() + "'"
        text = str(value)
        return "'" + text.replace("'", "''") + "'"

    def build_filtered_select_query(
        self,
        table: str,
        column: str,
        value: Any,
        limit: int,
        database: str | None = None,
        schema: str | None = None,
    ) -> str:
        """Build a limited SELECT filtered to one column value."""
        qualified = self.catalog_qualified_name(database, schema, table)
        return f"SELECT * FROM {qualified} WHERE {self.quote_identifier(column)} = {self.quote_literal(value)} LIMIT {limit}"

    def catalog_qualified_name(self, database: str | None, schema: str | None, name: str) -> str:
        """Quote an exact catalog identity without omitting the default schema."""
        parts: list[str] = []
        if database and self.supports_cross_database_queries:
            parts.append(self.quote_identifier(database))
        if schema:
            parts.append(self.quote_identifier(schema))
        parts.append(self.quote_identifier(name))
        return ".".join(parts)

    def format_autocomplete_identifier(self, name: str) -> str:
        """Format an identifier for insertion from autocomplete.

        Most dialects keep the raw name for backwards-compatible suggestions.
        Dialects with case-sensitive quoted identifiers can override this to
        return executable SQL for names that need quoting.
        """
        return name

    def qualified_name(self, database: str | None, schema: str | None, name: str) -> str:
        """Build a quoted qualified identifier, skipping empty segments.

        Default handles SQL Server-style `[db].[schema].[name]`, PostgreSQL-
        style `"schema"."name"`, and single-part `"name"` by omitting any
        empty/None component, removing database component if provider
        doesn't support cross-database queries and remove default schema name.
        Dialects that want different composition (e.g. MySQL, which has
        no schemas within databases) can override.
        """
        parts: list[str] = []
        if database and self.supports_cross_database_queries:
            parts.append(self.quote_identifier(database))
        if schema and (schema != self.default_schema or parts):
            parts.append(self.quote_identifier(schema))
        parts.append(self.quote_identifier(name))
        return ".".join(parts)

    @abstractmethod
    def build_select_query(self, table: str, limit: int, database: str | None = None, schema: str | None = None) -> str:
        """Build a SELECT query with limit.

        Args:
            table: Table name.
            limit: Maximum rows to return.
            database: Database name (if supported).
            schema: Schema name (if supported).
        """
        pass

    @abstractmethod
    def execute_query(self, conn: Any, query: str, max_rows: int | None = None) -> tuple[list[str], list[tuple], bool]:
        """Execute a query and return (columns, rows, truncated).

        Args:
            conn: Database connection.
            query: SQL query to execute.
            max_rows: Maximum rows to fetch. None means no limit.

        Returns:
            Tuple of (column_names, rows, was_truncated).
            was_truncated is True if there were more rows than max_rows.
        """
        pass

    @abstractmethod
    def execute_non_query(self, conn: Any, query: str) -> int:
        """Execute a non-query statement and return rows affected."""
        pass


def _sanitize_cell(value: Any) -> Any:
    """Convert non-picklable types to picklable equivalents.

    psycopg2 returns memoryview for bytea columns which cannot be pickled
    through multiprocessing.Pipe, causing the process worker to hang.
    """
    if isinstance(value, memoryview):
        return bytes(value)
    return value


def _sanitize_row(row: Any) -> tuple:
    """Sanitize a database row so it can be pickled safely."""
    return tuple(_sanitize_cell(v) for v in row)


class CursorBasedAdapter(DatabaseAdapter):
    """Base class for adapters using cursor-based execution (most SQL databases).

    Provides common implementations for execute_query and execute_non_query.
    """

    def execute_query(self, conn: Any, query: str, max_rows: int | None = None) -> tuple[list[str], list[tuple], bool]:
        """Execute a query using cursor-based approach with optional row limit."""
        cursor = conn.cursor()
        cursor.execute(query)
        if cursor.description:
            columns = [col[0] for col in cursor.description]
            if max_rows is not None:
                # Fetch one extra row to detect if there are more
                rows = cursor.fetchmany(max_rows + 1)
                truncated = len(rows) > max_rows
                if truncated:
                    rows = rows[:max_rows]
            else:
                rows = cursor.fetchall()
                truncated = False
            return columns, [_sanitize_row(row) for row in rows], truncated
        return [], [], False

    def execute_non_query(self, conn: Any, query: str) -> int:
        """Execute a non-query using cursor-based approach."""
        cursor = conn.cursor()
        cursor.execute(query)
        rowcount = int(cursor.rowcount)
        conn.commit()
        return rowcount


__all__ = [
    "ColumnInfo",
    "DatabaseAdapter",
    "IndexInfo",
    "SequenceInfo",
    "TableInfo",
    "TriggerInfo",
    "resolve_file_path",
]
