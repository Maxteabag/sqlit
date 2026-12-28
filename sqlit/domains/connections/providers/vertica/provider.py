"""Provider registration for Vertica."""

from sqlit.domains.connections.providers.adapter_provider import build_adapter_provider
from sqlit.domains.connections.providers.catalog import register_provider
from sqlit.domains.connections.providers.model import DatabaseProvider, ProviderSpec
from sqlit.domains.connections.providers.vertica.schema import SCHEMA


def _provider_factory(spec: ProviderSpec) -> DatabaseProvider:
    from sqlit.domains.connections.providers.vertica.adapter import VerticaAdapter

    return build_adapter_provider(spec, SCHEMA, VerticaAdapter())


SPEC = ProviderSpec(
    db_type="vertica",
    display_name="Vertica",
    schema_path=("sqlit.domains.connections.providers.vertica.schema", "SCHEMA"),
    supports_ssh=True,
    is_file_based=False,
    has_advanced_auth=False,
    default_port="5433",
    requires_auth=True,
    badge_label="Vertica",
    url_schemes=("vertica",),
    provider_factory=_provider_factory,
)

register_provider(SPEC)
