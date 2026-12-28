"""Regression tests for local-only forwarding and SSH server authentication."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from sqlit.domains.connections.app.tunnel import _known_host_key, create_ssh_tunnel


class TunnelSecurityTests(unittest.TestCase):
    def test_local_bind_and_host_key(self):
        key = object()
        tunnel = Mock(local_bind_port=47123)
        forwarder = Mock(return_value=tunnel)
        config = SimpleNamespace(
            tcp_endpoint=SimpleNamespace(host="db.example.invalid", port="5432"),
            tunnel=SimpleNamespace(
                enabled=True, host="bastion.example.invalid", port="22", username="reader",
                auth_type="password", password="test-only",
            ),
        )
        with (
            patch("sqlit.domains.connections.app.tunnel.ensure_ssh_tunnel_available"),
            patch("sqlit.domains.connections.app.tunnel._known_host_key", return_value=key),
            patch.dict("sys.modules", {"sshtunnel": SimpleNamespace(SSHTunnelForwarder=forwarder)}),
        ):
            self.assertEqual(create_ssh_tunnel(config), (tunnel, "127.0.0.1", 47123))
        self.assertEqual(forwarder.call_args.kwargs["local_bind_address"], ("127.0.0.1", 0))
        self.assertEqual(forwarder.call_args.kwargs["remote_bind_address"], ("db.example.invalid", 5432))
        self.assertIs(forwarder.call_args.kwargs["ssh_host_key"], key)
        tunnel.start.assert_called_once()

    def test_unknown_host_rejected(self):
        keys = Mock()
        keys.lookup.return_value = None
        with patch.dict("sys.modules", {"paramiko": SimpleNamespace(HostKeys=lambda: keys)}):
            with self.assertRaisesRegex(ValueError, "not trusted"):
                _known_host_key("bastion.example.invalid", 2222)
        keys.lookup.assert_called_once_with("[bastion.example.invalid]:2222")

    def test_prefers_trusted_ed25519_key(self):
        keys = Mock()
        key = object()
        keys.lookup.return_value = {"ssh-rsa": object(), "ssh-ed25519": key}
        with patch.dict("sys.modules", {"paramiko": SimpleNamespace(HostKeys=lambda: keys)}):
            self.assertIs(_known_host_key("bastion.example.invalid", 22), key)
        keys.lookup.assert_called_once_with("bastion.example.invalid")
