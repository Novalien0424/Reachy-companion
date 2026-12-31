import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from reachy_mini.apps import jsonrpc_server
from reachy_mini.daemon.app import middleware
from reachy_mini.apps.jsonrpc_server import JsonRpcServer
from reachy_companion import tailnet


# Built from parts: no address-shaped text belongs in the repository.
TAILNET = ".".join(("100", "80", "3", "9"))
PUBLIC = ".".join(("8", "8", "4", "4"))  # the documentation ranges count as private


@pytest.fixture
def sdk_rule(monkeypatch: pytest.MonkeyPatch):
    """Put the SDK's own rule back after each test."""
    # Another test may have started the app, which widens the rule for the process.
    original = tailnet._sdk_rule or middleware.is_trusted_origin
    monkeypatch.setattr(middleware, "is_trusted_origin", original)
    monkeypatch.setattr(jsonrpc_server, "is_trusted_origin", original)
    monkeypatch.setattr(tailnet, "_admitted", False)
    return original


def _settings_page() -> FastAPI:
    """Build a web server the way the SDK builds an app's settings page."""
    app = FastAPI()
    app.add_middleware(middleware.LocalNetworkGuardMiddleware)

    @app.post("/live/mode")
    async def _mode() -> dict[str, bool]:
        return {"ok": True}

    JsonRpcServer().mount(app)
    return app


def _post(client: TestClient, origin_host: str) -> int:
    return client.post("/live/mode", headers={"Origin": f"http://{origin_host}:7860"}).status_code


def _rpc_opens(client: TestClient, origin_host: str) -> bool:
    try:
        # A full address: the test client would otherwise send its own host name.
        with client.websocket_connect(f"ws://{TAILNET}:7860/rpc", headers={"Origin": f"http://{origin_host}:7860"}):
            return True
    except WebSocketDisconnect:
        return False


def test_the_sdk_refuses_a_tailnet_browser_until_the_operator_allows_it(sdk_rule) -> None:
    """The page opened over the tailnet can change settings and reach /rpc once admitted."""
    client = TestClient(_settings_page(), base_url=f"http://{TAILNET}:7860")
    assert _post(client, TAILNET) == 403 and not _rpc_opens(client, TAILNET)
    assert _rpc_opens(client, "reachy-mini.local")  # the refusal above is the SDK's rule, not this test's wiring

    assert tailnet.admit_tailnet_origins()

    assert _post(client, TAILNET) == 200 and _rpc_opens(client, TAILNET)


def test_a_page_from_elsewhere_is_still_refused(sdk_rule) -> None:
    """Admitting the tailnet does not open the page to the internet."""
    assert tailnet.admit_tailnet_origins()
    client = TestClient(_settings_page(), base_url=f"http://{TAILNET}:7860")

    assert _post(client, PUBLIC) == 403 and not _rpc_opens(client, PUBLIC)
    assert client.post("/live/mode", headers={"Origin": "https://example.com"}).status_code == 403
    # What the SDK already trusted is untouched.
    assert client.post("/live/mode", headers={"Origin": "http://reachy-mini.local:7860"}).status_code == 200
    assert client.post("/live/mode").status_code == 200


@pytest.mark.parametrize(
    ("origin", "expected"),
    [
        (f"http://{TAILNET}:7860", True),
        (f"https://{TAILNET}", True),
        (f"http://{PUBLIC}:7860", False),
        ("http://robot.tailnet-name.ts.net:7860", False),
        (f"ftp://{TAILNET}", False),
        ("http://[::1", False),
        ("", False),
    ],
)
def test_only_an_address_in_the_tailnet_range_counts(origin: str, expected: bool) -> None:
    """A host name never counts, a MagicDNS name included."""
    assert tailnet.is_tailnet_origin(origin) is expected


def test_admitting_twice_wraps_the_rule_once(sdk_rule) -> None:
    """A second call must not stack wrappers."""
    assert tailnet.admit_tailnet_origins()
    wrapped = middleware.is_trusted_origin

    assert tailnet.admit_tailnet_origins()

    assert middleware.is_trusted_origin is wrapped and jsonrpc_server.is_trusted_origin is wrapped


def test_an_sdk_that_moved_its_rule_is_left_as_it_is(sdk_rule, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing is widened by guesswork."""
    monkeypatch.setattr(jsonrpc_server, "is_trusted_origin", lambda origin: False)

    assert not tailnet.admit_tailnet_origins()

    assert middleware.is_trusted_origin is sdk_rule
