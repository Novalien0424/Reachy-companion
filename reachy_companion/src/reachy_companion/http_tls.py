"""One TLS context for the HTTP clients this process builds."""

import ssl
import functools

import httpx


@functools.lru_cache(maxsize=1)
def tls_context() -> ssl.SSLContext:
    """Return the default TLS context, built once.

    httpx builds a context for every client it creates: about 2 ms on a
    desktop and several times that on the robot, on the event loop that
    carries speech. Sharing one keeps the same certificate checks.
    """
    return httpx.create_ssl_context()
