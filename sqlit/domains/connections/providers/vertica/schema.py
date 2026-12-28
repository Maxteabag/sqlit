"""Connection schema for Vertica."""

from sqlit.domains.connections.providers.schema_helpers import (
    SSH_FIELDS,
    TLS_FIELDS,
    ConnectionSchema,
    _database_field,
    _password_field,
    _port_field,
    _server_field,
    _username_field,
)

SCHEMA = ConnectionSchema(
    db_type="vertica",
    display_name="Vertica",
    fields=(
        _server_field(),
        _port_field("5433"),
        _database_field(placeholder="Database name", required=True),
        _username_field(),
        _password_field(),
    )
    + SSH_FIELDS
    + TLS_FIELDS,
    default_port="5433",
)
