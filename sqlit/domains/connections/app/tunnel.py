"""SSH tunnel support for database connections."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlit.domains.connections.domain.config import ConnectionConfig


def ensure_ssh_tunnel_available() -> None:
    """Ensure SSH tunnel dependencies are installed and compatible."""
    try:
        import paramiko
        import sshtunnel  # noqa: F401

        # paramiko 4 removed DSSKey, but sshtunnel still references it at
        # runtime. Surface this as a MissingDriverError so the installer
        # prompt suggests reinstalling with the [ssh] extra (pins paramiko<4).
        if not hasattr(paramiko, "DSSKey"):
            raise RuntimeError(
                f"paramiko {getattr(paramiko, '__version__', '?')} is incompatible "
                "with sshtunnel (DSSKey was removed in paramiko 4); reinstall with "
                "the [ssh] extra to pin paramiko<4."
            )
    except Exception as e:
        from sqlit.domains.connections.providers.exceptions import MissingDriverError

        raise MissingDriverError(
            "SSH tunnel",
            "ssh",
            "sshtunnel",
            module_name="sshtunnel",
            import_error=str(e),
        ) from e


def _known_host_key(host: str, port: int) -> Any:
    """Require an already trusted OpenSSH host key; never accept an unknown key."""
    from paramiko import HostKeys

    lookup = host if port == 22 else f"[{host}]:{port}"
    keys = HostKeys()
    for path in (Path.home() / ".ssh" / "known_hosts", Path("/etc/ssh/ssh_known_hosts")):
        if path.is_file():
            keys.load(str(path))
    matches = keys.lookup(lookup)
    if not matches:
        raise ValueError(
            "SSH host key is not trusted in known_hosts. Verify the server fingerprint "
            "using OpenSSH before connecting with sqlit."
        )
    # Prefer modern host key types when more than one trusted key is available.
    for algorithm in ("ssh-ed25519", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521", "ssh-rsa"):
        if algorithm in matches:
            return matches[algorithm]
    raise ValueError("No supported trusted SSH host key found in known_hosts.")


def create_ssh_tunnel(config: ConnectionConfig) -> tuple[Any, str, int]:
    """Create an SSH tunnel for the connection if SSH is enabled.

    Returns:
        Tuple of (tunnel_object, local_host, local_port) if SSH enabled,
        or (None, original_server, original_port) if SSH not enabled.
    """
    endpoint = config.tcp_endpoint
    if endpoint is None:
        return None, "", 0
    if not config.tunnel or not config.tunnel.enabled:
        port = int(endpoint.port) if endpoint.port else 0
        return None, endpoint.host, port

    ensure_ssh_tunnel_available()

    from sshtunnel import SSHTunnelForwarder

    # Parse remote database host and port
    remote_host = endpoint.host
    remote_port = int(endpoint.port) if endpoint.port else 0

    # SSH connection settings
    ssh_host = config.tunnel.host
    ssh_port = int(config.tunnel.port) if config.tunnel.port else 22
    ssh_username = config.tunnel.username

    # Build SSH auth kwargs
    ssh_kwargs: dict[str, Any] = {
        "ssh_username": ssh_username,
    }

    if config.tunnel.auth_type == "key":
        # Expand ~ in path
        key_path = os.path.expanduser(config.tunnel.key_path)
        if Path(key_path).exists():
            ssh_kwargs["ssh_pkey"] = key_path
        else:
            raise ValueError(f"SSH key file not found: {key_path}")
    else:
        ssh_kwargs["ssh_password"] = config.tunnel.password

    # Create tunnel
    tunnel = SSHTunnelForwarder(
        (ssh_host, ssh_port),
        remote_bind_address=(remote_host, remote_port),
        local_bind_address=("127.0.0.1", 0),
        ssh_host_key=_known_host_key(ssh_host, ssh_port),
        **ssh_kwargs,
    )
    tunnel.start()

    return tunnel, "127.0.0.1", tunnel.local_bind_port


def create_noop_tunnel(config: ConnectionConfig) -> tuple[Any, str, int]:
    """Return the original endpoint without creating a tunnel."""
    endpoint = config.tcp_endpoint
    if endpoint is None:
        return None, "", 0
    port = int(endpoint.port) if endpoint.port else 0
    return None, endpoint.host, port
