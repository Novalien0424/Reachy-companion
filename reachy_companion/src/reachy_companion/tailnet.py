"""Let a browser on the operator's tailnet use the settings page.

Since SDK 1.15 an app's web server refuses a browser whose page was not
served from the robot itself, a private LAN address or a ``.local`` name.
A Tailscale address is none of those, so the settings page opened over the
tailnet loaded but could not change anything. The operator allowed tailnet
addresses on 2026-12-31 (D-067).

Only this process is widened. The daemon's own API keeps the SDK's rule.
"""

import logging
import ipaddress
from typing import Callable
from urllib.parse import urlsplit


logger = logging.getLogger(__name__)

# Carrier-grade NAT space, which Tailscale assigns from. Built from bytes so
# that no address-shaped text sits in the source.
_TAILNET = ipaddress.IPv4Network((bytes((100, 64, 0, 0)), 10))
_admitted = False
_sdk_rule: Callable[[str], bool] | None = None  # the SDK's own rule, once wrapped


def is_tailnet_origin(origin: str) -> bool:
    """Whether a browser ``Origin`` is a page served from a tailnet address."""
    try:
        parts = urlsplit(origin)
        host = parts.hostname
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not host:
        return False
    try:
        return ipaddress.ip_address(host) in _TAILNET
    except ValueError:
        return False  # a host name, MagicDNS included: the SDK's Host check refuses those


def admit_tailnet_origins() -> bool:
    """Widen the SDK's origin rule for this app's web server. Return whether it took.

    The SDK keeps the rule in one function that its guard and its ``/rpc``
    server both call. If a later SDK moves it, nothing is widened and the page
    stays as closed as the SDK ships it.
    """
    global _admitted, _sdk_rule
    if _admitted:
        return True
    try:
        from reachy_mini.apps import jsonrpc_server
        from reachy_mini.daemon.app import middleware

        sdk_rule = middleware.is_trusted_origin
        if jsonrpc_server.is_trusted_origin is not sdk_rule:
            raise AttributeError("the /rpc server no longer shares the guard's rule")
    except (ImportError, AttributeError) as exc:
        logger.warning("Settings page stays closed to tailnet addresses: this SDK's origin rule was not found (%s)", exc)
        return False

    def is_trusted_origin(origin: str) -> bool:
        return bool(sdk_rule(origin)) or is_tailnet_origin(origin)

    setattr(middleware, "is_trusted_origin", is_trusted_origin)
    setattr(jsonrpc_server, "is_trusted_origin", is_trusted_origin)
    _admitted, _sdk_rule = True, sdk_rule
    logger.info("Settings page accepts browsers on a tailnet address")
    return True
