"""Vertica adapter using the native vertica-python DB-API driver."""

from __future__ import annotations

import ssl
from typing import TYPE_CHECKING, Any

from sqlit.domains.connections.providers.adapters.base import (
    ColumnInfo,
    CursorBasedAdapter,
    IndexInfo,
    SequenceInfo,
    TableInfo,
    TriggerInfo,
    _first_keyword,
)
from sqlit.domains.connections.providers.tls import (
    TLS_MODE_DEFAULT,
    TLS_MODE_DISABLE,
    TLS_MODE_REQUIRE,
    get_tls_files,
    get_tls_mode,
    tls_mode_verifies_hostname,
)

if TYPE_CHECKING:
    from sqlit.domains.connections.domain.config import ConnectionConfig


class VerticaAdapter(CursorBasedAdapter):
    """Connect to one Vertica database and browse its schemas."""

    @property
    def name(self) -> str:
        return "Vertica"

    @property
    def install_extra(self) -> str:
        return "vertica"

    @property
    def install_package(self) -> str:
        return "vertica-python"

    @property
    def driver_import_names(self) -> tuple[str, ...]:
        return ("vertica_python",)

    @property
    def supports_multiple_databases(self) -> bool:
        return False

    @property
    def supports_cross_database_queries(self) -> bool:
        return False

    @property
    def supports_stored_procedures(self) -> bool:
        return False

    @property
    def supports_indexes(self) -> bool:
        # Vertica uses projections rather than traditional indexes.
        return False

    @property
    def supports_triggers(self) -> bool:
        return False

    @property
    def default_schema(self) -> str:
        return "public"

    def _tls_args(self, config: ConnectionConfig) -> dict[str, Any]:
        mode = get_tls_mode(config)
        if mode == TLS_MODE_DEFAULT:
            return {}
        if mode == TLS_MODE_DISABLE:
            return {"ssl": False}
        if mode == TLS_MODE_REQUIRE:
            return {"ssl": True}

        # A context supports OS trust roots and password-protected client keys.
        ca, cert, key, password = get_tls_files(config)
        context = ssl.create_default_context(cafile=ca or None)
        context.check_hostname = tls_mode_verifies_hostname(mode)
        if cert:
            context.load_cert_chain(cert, keyfile=key or None, password=password or None)
        elif key:
            raise ValueError("A TLS client certificate is required with a client key.")
        return {"ssl": context}

    def connect(self, config: ConnectionConfig) -> Any:
        endpoint = config.tcp_endpoint
        if endpoint is None:
            raise ValueError("Vertica connections require a TCP-style endpoint.")
        driver = self._import_driver_module(
            "vertica_python",
            driver_name=self.name,
            extra_name=self.install_extra,
            package_name=self.install_package,
        )
        args: dict[str, Any] = {
            "host": endpoint.host,
            "port": int(endpoint.port or "5433"),
            "database": endpoint.database,
            "user": endpoint.username,
            "password": endpoint.password or "",
            "autocommit": True,
        }
        args.update(self._tls_args(config))
        args.update(config.extra_options)
        return driver.connect(**args)

    def execute_non_query(self, conn: Any, query: str) -> int:
        cursor = conn.cursor()
        cursor.execute(query)
        # Vertica returns DML affected-row counts as a one-row result set;
        # DB-API cursor.rowcount instead counts rows fetched from that set.
        row = cursor.fetchone()
        if (
            _first_keyword(query) in {"INSERT", "UPDATE", "DELETE", "MERGE", "COPY"}
            and row is not None
            and len(row) == 1
            and isinstance(row[0], int)
        ):
            affected = row[0]
        else:
            affected = int(cursor.rowcount)
        if not conn.autocommit:
            conn.commit()
        return affected

    def get_databases(self, conn: Any) -> list[str]:
        return []

    def get_tables(self, conn: Any, database: str | None = None) -> list[TableInfo]:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT table_schema, table_name FROM v_catalog.tables "
            "ORDER BY table_schema, table_name"
        )
        return [(row[0], row[1]) for row in cursor.fetchall()]

    def get_views(self, conn: Any, database: str | None = None) -> list[TableInfo]:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT table_schema, table_name FROM v_catalog.views "
            "ORDER BY table_schema, table_name"
        )
        return [(row[0], row[1]) for row in cursor.fetchall()]

    def get_columns(
        self, conn: Any, table: str, database: str | None = None, schema: str | None = None
    ) -> list[ColumnInfo]:
        cursor = conn.cursor()
        params = (schema or self.default_schema, table)
        cursor.execute(
            "SELECT column_name, data_type FROM v_catalog.columns "
            "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
            params,
            use_prepared_statements=False,
        )
        rows = cursor.fetchall()
        if rows:
            cursor.execute(
                "SELECT column_name FROM v_catalog.primary_keys "
                "WHERE table_schema = %s AND table_name = %s",
                params,
                use_prepared_statements=False,
            )
            primary_keys = {row[0] for row in cursor.fetchall()}
        else:
            # View columns live in a different catalog from table columns.
            cursor.execute(
                "SELECT column_name, data_type FROM v_catalog.view_columns "
                "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
                params,
                use_prepared_statements=False,
            )
            rows = cursor.fetchall()
            primary_keys = set()
        return [
            ColumnInfo(name=row[0], data_type=row[1], is_primary_key=row[0] in primary_keys)
            for row in rows
        ]

    def get_procedures(self, conn: Any, database: str | None = None) -> list[str]:
        return []

    def get_indexes(self, conn: Any, database: str | None = None) -> list[IndexInfo]:
        return []

    def get_triggers(self, conn: Any, database: str | None = None) -> list[TriggerInfo]:
        return []

    def get_sequences(self, conn: Any, database: str | None = None) -> list[SequenceInfo]:
        return []

    def quote_identifier(self, name: str) -> str:
        return '"' + name.replace('"', '""') + '"'

    def qualified_name(self, database: str | None, schema: str | None, name: str) -> str:
        # Always qualify an explicit schema, including public: search_path can differ.
        return ".".join(self.quote_identifier(part) for part in (schema, name) if part)

    def build_select_query(
        self, table: str, limit: int, database: str | None = None, schema: str | None = None
    ) -> str:
        return f"SELECT * FROM {self.qualified_name(database, schema, table)} LIMIT {limit}"
